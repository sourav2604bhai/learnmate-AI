import json
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from backend import ai_service, db
from backend.deps import (
    SESSION_COOKIE_NAME,
    SESSION_TTL_DAYS,
    extract_token,
    extract_ws_token,
    optional_current_student,
    rate_limit_ai,
    require_current_student,
    set_session_cookie,
)
from backend.routers import analytics, code_lab, exam_rooms, files, flashcards, planner, proctoring, quizzes, summaries, tutor
from backend.schemas.models import StudentPreferencesUpdate
from backend.services import quiz_service
from backend.services.exam_ws_manager import exam_ws_manager
from backend.services.gemini_service import AIServiceError

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
USERNAME_REGEX = re.compile(r"^[a-zA-Z0-9_.-]{3,30}$")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db()
    yield


app = FastAPI(title="LearnMate AI 2.0", version="2.0.0", lifespan=lifespan)

cors_origins = [
    o.strip()
    for o in os.getenv("LEARNMATE_CORS_ORIGINS", "http://127.0.0.1:8000,http://localhost:8000").split(",")
    if o.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(files.router)
app.include_router(tutor.router)
app.include_router(summaries.router)
app.include_router(quizzes.router)
app.include_router(planner.router)
app.include_router(flashcards.router)
app.include_router(analytics.router)
app.include_router(code_lab.router)
app.include_router(proctoring.router)
app.include_router(exam_rooms.router)

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")

# Collaborative Code Lab active WebSocket connections per room (history is persisted in SQLite).
code_lab_connections: dict[str, set[WebSocket]] = {}
code_lab_lock = __import__("asyncio").Lock()


# --- Pydantic Schemas ---


class RegisterRequest(BaseModel):
    name: str = Field(..., min_length=2, max_length=50)
    username: str = Field(..., min_length=3, max_length=30)
    email: str = Field(..., min_length=5, max_length=120)
    password: str = Field(..., min_length=6, max_length=128)

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if not USERNAME_REGEX.match(cleaned):
            raise ValueError("Username must be 3-30 characters using letters, numbers, '.', '_' or '-'.")
        return cleaned

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if not EMAIL_REGEX.match(cleaned):
            raise ValueError("Please enter a valid email address.")
        return cleaned


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=120)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        return v.strip().lower()


class FriendRequestCreate(BaseModel):
    receiver_id: int = Field(..., ge=1)


class PlanCreate(BaseModel):
    topic: str = Field(..., min_length=2, max_length=120)
    level: str = Field(default="Beginner")
    goal: str = Field(default="", max_length=300)
    allow_offline_fallback: bool = False


class ModuleToggle(BaseModel):
    completed: bool


class StudentUpdate(BaseModel):
    display_name: str = Field(..., min_length=2, max_length=50)
    username: str | None = Field(default=None, min_length=2, max_length=30)


class TutorChatRequest(BaseModel):
    plan_id: int
    module_id: int | None = None
    message: str = Field(..., min_length=1, max_length=1000)
    allow_offline_fallback: bool = False


class QuizGenerateRequest(BaseModel):
    topic_tag: str = Field(..., min_length=2, max_length=120)
    level: str = Field(default="Beginner")
    count: int = Field(default=3, ge=1, le=5)
    mode: str = Field(default="lesson_quiz")
    allow_offline_fallback: bool = False


class QuizQuestionInput(BaseModel):
    question: str
    options: list[str]
    correct_index: int
    explanation: str = ""


class QuizSubmitRequest(BaseModel):
    quiz_id: int | None = None
    plan_id: int | None = None
    module_id: int | None = None
    topic_tag: str = Field(..., min_length=1, max_length=120)
    mode: str = Field(default="lesson_quiz")
    challenged_friend_id: int | None = None
    questions: list[QuizQuestionInput] = Field(default_factory=list)
    answers: list[int]


class TaskCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=160)
    topic_tag: str = Field(default="", max_length=120)
    deadline: str = Field(default="", max_length=30)
    priority: str = Field(default="medium")


class TaskToggle(BaseModel):
    completed: bool


class ArenaRoomCreate(BaseModel):
    topic_tag: str = Field(..., min_length=2, max_length=120)
    level: str = Field(default="Beginner")
    count: int = Field(default=5, ge=3, le=10)
    timer_seconds: int = Field(default=30, ge=10, le=120)
    invited_friend_ids: list[int] = Field(default_factory=list)
    allow_offline_fallback: bool = False


class ArenaAnswerRequest(BaseModel):
    question_index: int = Field(..., ge=0)
    selected_index: int = Field(..., ge=0, le=3)
    time_remaining: int = Field(default=0, ge=0, le=120)


class ArenaControlRequest(BaseModel):
    action: str = Field(..., pattern="^(next_question|prev_question|jump_question|pause_timer|resume_timer|reset_timer|finish_game)$")
    question_index: int | None = Field(default=None, ge=0)


class ArenaInviteRequest(BaseModel):
    friend_id: int = Field(..., ge=1)


# --- Routes ---


@app.get("/")
def serve_index(request: Request):
    if not optional_current_student(request):
        return RedirectResponse(url="/login", status_code=302)
    index_path = FRONTEND_DIR / "index.html"
    if not index_path.exists():
        return {"message": "LearnMate AI API is running. Frontend not built yet."}
    return FileResponse(index_path)


@app.get("/code-lab")
def serve_code_lab(request: Request):
    if not optional_current_student(request):
        return RedirectResponse(url="/login", status_code=302)
    return RedirectResponse(url="/code-lab/", status_code=307)


@app.get("/code-lab/")
def serve_code_lab_page(request: Request):
    if not optional_current_student(request):
        return RedirectResponse(url="/login", status_code=302)
    page = FRONTEND_DIR / "code-lab" / "index.html"
    if not page.exists():
        raise HTTPException(status_code=404, detail="Code Lab is not installed")
    return FileResponse(page)


@app.get("/login")
def serve_login(request: Request):
    if optional_current_student(request):
        return RedirectResponse(url="/", status_code=302)
    login_path = FRONTEND_DIR / "login.html"
    if not login_path.exists():
        raise HTTPException(status_code=404, detail="Login page not found")
    return FileResponse(login_path)


@app.get("/signup")
def serve_signup(request: Request):
    if optional_current_student(request):
        return RedirectResponse(url="/", status_code=302)
    signup_path = FRONTEND_DIR / "signup.html"
    if not signup_path.exists():
        raise HTTPException(status_code=404, detail="Sign up page not found")
    return FileResponse(signup_path)


@app.get("/api/health")
def health_check():
    return {"status": "ok", "ai": ai_service.get_ai_status()}


# --- Auth Endpoints ---


@app.post("/api/auth/register")
def register_student(payload: RegisterRequest, response: Response):
    with db.get_conn() as conn:
        existing_email = conn.execute(
            "SELECT 1 FROM students WHERE lower(email) = ?",
            (payload.email,),
        ).fetchone()
        if existing_email:
            raise HTTPException(status_code=400, detail="An account with this email already exists.")

        existing_username = conn.execute(
            "SELECT 1 FROM students WHERE lower(username) = ?",
            (payload.username,),
        ).fetchone()
        if existing_username:
            raise HTTPException(status_code=400, detail="This username is already taken.")

        password_hash = db.hash_password(payload.password)
        cur = conn.execute(
            """
            INSERT INTO students (username, display_name, email, password_hash, is_current, is_demo, is_friend, is_registered)
            VALUES (?, ?, ?, ?, 0, 0, 0, 1)
            """,
            (payload.username, payload.name.strip(), payload.email, password_hash),
        )
        student_id = cur.lastrowid
        db.seed_starter_plan_for_student(conn, student_id)
        token = db.create_session(conn, student_id, ttl_days=SESSION_TTL_DAYS)
        student = db.sanitize_student(
            conn.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
        )

    set_session_cookie(response, token)
    return {
        "student": student,
        "authenticated": True,
        "access_token": token,
        "token_type": "bearer",
    }


@app.post("/api/auth/login")
def login_student(payload: LoginRequest, response: Response):
    with db.get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM students WHERE lower(email) = ? LIMIT 1",
            (payload.email,),
        ).fetchone()
        if not row or row["is_demo"] or not row["is_registered"]:
            raise HTTPException(status_code=401, detail="Invalid email or password.")
        if not db.verify_password(payload.password, row["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid email or password.")

        token = db.create_session(conn, row["id"], ttl_days=SESSION_TTL_DAYS)
        student = db.sanitize_student(row)

    set_session_cookie(response, token)
    return {
        "student": student,
        "authenticated": True,
        "access_token": token,
        "token_type": "bearer",
    }


@app.post("/api/auth/logout")
def logout_student(request: Request, response: Response):
    token = extract_token(request)
    if token:
        with db.get_conn() as conn:
            db.delete_session(conn, token)
    response.delete_cookie(key=SESSION_COOKIE_NAME, path="/")
    return {"logged_out": True}


@app.get("/api/auth/me")
def get_me(student: dict[str, Any] = Depends(require_current_student)):
    return {"student": student}


@app.get("/api/progress")
def get_progress(student: dict[str, Any] = Depends(require_current_student)):
    with db.get_conn() as conn:
        summary = db.get_progress_summary(conn, student["id"])
        leaderboard = db.get_leaderboard(
            conn, timeframe="all", scope="global", current_student_id=student["id"]
        )
    return {
        "student": student,
        "ai": ai_service.get_ai_status(),
        "progress": summary,
        "rank": leaderboard["current_student"]["rank"] if leaderboard["current_student"] else None,
    }


@app.patch("/api/student")
def update_student(payload: StudentUpdate, student: dict[str, Any] = Depends(require_current_student)):
    with db.get_conn() as conn:
        username = (payload.username or student["username"]).strip().lower().replace(" ", "_")
        if not USERNAME_REGEX.match(username):
            raise HTTPException(
                status_code=400,
                detail="Username must be 3-30 characters using letters, numbers, '.', '_' or '-'.",
            )
        try:
            conn.execute(
                "UPDATE students SET display_name = ?, username = ? WHERE id = ?",
                (payload.display_name.strip(), username, student["id"]),
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Username already taken.") from exc
        updated = db.sanitize_student(
            conn.execute("SELECT * FROM students WHERE id = ?", (student["id"],)).fetchone()
        )
    return {"student": updated}


@app.patch("/api/student/preferences")
def update_student_preferences(
    payload: StudentPreferencesUpdate,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        new_lang = payload.preferred_language or student.get("preferred_language", "en")
        new_goal = (
            payload.daily_study_goal_minutes
            if payload.daily_study_goal_minutes is not None
            else int(student.get("daily_study_goal_minutes", 60))
        )
        conn.execute(
            "UPDATE students SET preferred_language = ?, daily_study_goal_minutes = ? WHERE id = ?",
            (new_lang, new_goal, student["id"]),
        )
        updated = db.sanitize_student(
            conn.execute("SELECT * FROM students WHERE id = ?", (student["id"],)).fetchone()
        )
    return {"student": updated}


@app.get("/api/plans")
def list_plans(student: dict[str, Any] = Depends(require_current_student)):
    with db.get_conn() as conn:
        plans = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM learning_plans WHERE student_id = ? ORDER BY id DESC",
                (student["id"],),
            ).fetchall()
        ]
        for p in plans:
            p["modules"] = [
                dict(m)
                for m in conn.execute(
                    "SELECT * FROM modules WHERE plan_id = ? ORDER BY order_index ASC",
                    (p["id"],),
                ).fetchall()
            ]
    return {"plans": plans}


@app.post("/api/plans")
async def create_plan(payload: PlanCreate, student: dict[str, Any] = Depends(rate_limit_ai)):
    try:
        generated = await ai_service.generate_learning_plan(
            payload.topic.strip(),
            payload.level.strip(),
            payload.goal.strip(),
            allow_offline_fallback=payload.allow_offline_fallback,
        )
    except AIServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.to_detail()) from exc

    with db.get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO learning_plans (student_id, topic, level, goal, ai_source, generation_status)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (
                student["id"],
                payload.topic.strip(),
                payload.level.strip(),
                payload.goal.strip(),
                generated["source"],
                generated.get("generation_status", "completed"),
            ),
        )
        plan_id = cur.lastrowid
        for idx, mod in enumerate(generated["modules"]):
            conn.execute(
                """
                INSERT INTO modules (plan_id, title, summary, content, topic_tag, order_index)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (plan_id, mod["title"], mod["summary"], mod["content"], mod["topic_tag"], idx),
            )
        plan = dict(conn.execute("SELECT * FROM learning_plans WHERE id = ?", (plan_id,)).fetchone())
        plan["modules"] = [
            dict(m)
            for m in conn.execute(
                "SELECT * FROM modules WHERE plan_id = ? ORDER BY order_index ASC",
                (plan_id,),
            ).fetchall()
        ]
    return {
        "plan": plan,
        "ai_source": generated["source"],
        "is_ai_generated": generated.get("is_ai_generated", generated["source"] == "gemini"),
    }


@app.get("/api/plans/{plan_id}")
def get_plan_detail(plan_id: int, student: dict[str, Any] = Depends(require_current_student)):
    with db.get_conn() as conn:
        plan_row = conn.execute(
            "SELECT * FROM learning_plans WHERE id = ? AND student_id = ?",
            (plan_id, student["id"]),
        ).fetchone()
        if not plan_row:
            raise HTTPException(status_code=404, detail="Learning plan not found")
        plan = dict(plan_row)
        plan["modules"] = [
            dict(m)
            for m in conn.execute(
                "SELECT * FROM modules WHERE plan_id = ? ORDER BY order_index ASC",
                (plan_id,),
            ).fetchall()
        ]
        messages = [
            dict(c)
            for c in conn.execute(
                "SELECT * FROM chat_messages WHERE plan_id = ? ORDER BY id ASC",
                (plan_id,),
            ).fetchall()
        ]
    return {"plan": plan, "messages": messages}


@app.patch("/api/modules/{module_id}")
def toggle_module(
    module_id: int,
    payload: ModuleToggle,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        mod = conn.execute(
            """
            SELECT m.*
            FROM modules m
            JOIN learning_plans lp ON m.plan_id = lp.id
            WHERE m.id = ? AND lp.student_id = ?
            """,
            (module_id, student["id"]),
        ).fetchone()
        if not mod:
            raise HTTPException(status_code=404, detail="Module not found")

        completed_int = 1 if payload.completed else 0
        conn.execute(
            """
            UPDATE modules
            SET completed = ?, completed_at = CASE WHEN ? = 1 THEN datetime('now') ELSE NULL END
            WHERE id = ?
            """,
            (completed_int, completed_int, module_id),
        )
        xp_awarded = False
        if payload.completed:
            xp_awarded = db.award_xp(
                conn,
                student["id"],
                "lesson",
                points=25,
                xp=25,
                reference_key=f"lesson-{module_id}",
            )
        updated = dict(conn.execute("SELECT * FROM modules WHERE id = ?", (module_id,)).fetchone())
    return {"module": updated, "xp_awarded": xp_awarded, "points": 25 if xp_awarded else 0}


@app.post("/api/tutor/chat")
async def tutor_chat(payload: TutorChatRequest, student: dict[str, Any] = Depends(rate_limit_ai)):
    with db.get_conn() as conn:
        plan = conn.execute(
            "SELECT * FROM learning_plans WHERE id = ? AND student_id = ?",
            (payload.plan_id, student["id"]),
        ).fetchone()
        if not plan:
            raise HTTPException(status_code=404, detail="Learning plan not found")
        module_title = plan["topic"]
        if payload.module_id:
            mod = conn.execute(
                "SELECT title FROM modules WHERE id = ? AND plan_id = ?",
                (payload.module_id, payload.plan_id),
            ).fetchone()
            if mod:
                module_title = mod["title"]

    try:
        ai_resp = await ai_service.generate_tutor_reply(
            topic=plan["topic"],
            level=plan["level"],
            module_title=module_title,
            question=payload.message.strip(),
            allow_offline_fallback=payload.allow_offline_fallback,
        )
    except AIServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.to_detail()) from exc

    with db.get_conn() as conn:
        conn.execute(
            "INSERT INTO chat_messages (plan_id, role, content, ai_source) VALUES (?, 'user', ?, 'user')",
            (payload.plan_id, payload.message.strip()),
        )
        conn.execute(
            "INSERT INTO chat_messages (plan_id, role, content, ai_source) VALUES (?, 'assistant', ?, ?)",
            (payload.plan_id, ai_resp["reply"], ai_resp["source"]),
        )
        messages = [
            dict(c)
            for c in conn.execute(
                "SELECT * FROM chat_messages WHERE plan_id = ? ORDER BY id ASC",
                (payload.plan_id,),
            ).fetchall()
        ]
    return {
        "reply": ai_resp["reply"],
        "ai_source": ai_resp["source"],
        "is_ai_generated": ai_resp.get("is_ai_generated", ai_resp["source"] == "gemini"),
        "messages": messages,
    }


@app.post("/api/quizzes/generate")
async def generate_quiz_endpoint(
    payload: QuizGenerateRequest,
    student: dict[str, Any] = Depends(rate_limit_ai),
):
    try:
        with db.get_conn() as conn:
            created = await quiz_service.create_and_store_quiz(
                conn,
                student_id=student["id"],
                topic_tag=payload.topic_tag.strip(),
                level=payload.level.strip(),
                count=payload.count,
                question_type="mcq",
                mode=payload.mode,
                allow_offline_fallback=payload.allow_offline_fallback,
            )
    except AIServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.to_detail()) from exc

    return {
        "quiz_id": created["quiz_id"],
        "topic_tag": created["topic_tag"],
        "mode": payload.mode,
        "ai_source": created["ai_source"],
        "is_ai_generated": created["is_ai_generated"],
        "questions": created["questions"],
    }


@app.post("/api/quizzes/submit")
async def submit_quiz_endpoint(
    payload: QuizSubmitRequest,
    student: dict[str, Any] = Depends(require_current_student),
):
    # Preferred secure path: grade against server-stored generated_questions using quiz_id
    if payload.quiz_id is not None:
        ans_items = [
            {"question_index": i, "selected_index": ans}
            for i, ans in enumerate(payload.answers)
        ]
        with db.get_conn() as conn:
            return await quiz_service.grade_stored_quiz(
                conn,
                student_id=student["id"],
                quiz_id=payload.quiz_id,
                answers=ans_items,
                challenged_friend_id=payload.challenged_friend_id,
            )

    if len(payload.questions) == 0 or len(payload.questions) != len(payload.answers):
        raise HTTPException(status_code=400, detail="Answers must match the number of questions.")

    score = 0
    results = []
    for idx, q in enumerate(payload.questions):
        selected = payload.answers[idx]
        is_correct = selected == q.correct_index
        if is_correct:
            score += 1
        results.append(
            {
                "question": q.question,
                "selected_index": selected,
                "correct_index": q.correct_index,
                "is_correct": is_correct,
                "explanation": q.explanation,
            }
        )

    total = len(payload.questions)
    accuracy = round((score / total) * 100, 1)
    is_arena = payload.mode == "arena"

    if is_arena:
        points_earned = score * 20 + (15 if accuracy >= 80 else 0)
        xp_earned = score * 25 + (25 if accuracy >= 80 else 0)
        source_type = "arena"
    else:
        points_earned = score * 10 + (5 if accuracy >= 80 else 0)
        xp_earned = score * 15 + (10 if accuracy >= 80 else 0)
        source_type = "quiz"

    challenged_friend = None
    with db.get_conn() as conn:
        if payload.plan_id is not None:
            owns_plan = conn.execute(
                "SELECT 1 FROM learning_plans WHERE id = ? AND student_id = ?",
                (payload.plan_id, student["id"]),
            ).fetchone()
            if not owns_plan:
                raise HTTPException(status_code=404, detail="Learning plan not found")

        if payload.challenged_friend_id is not None:
            if not db.are_friends(conn, student["id"], payload.challenged_friend_id):
                raise HTTPException(status_code=400, detail="You can only challenge accepted friends.")
            friend_row = conn.execute(
                """
                SELECT
                    s.id, s.username, s.display_name,
                    COALESCE((SELECT SUM(xp) FROM xp_events WHERE student_id = s.id), 0) AS total_xp
                FROM students s
                WHERE s.id = ?
                """,
                (payload.challenged_friend_id,),
            ).fetchone()
            if friend_row:
                challenged_friend = dict(friend_row)

        cur = conn.execute(
            """
            INSERT INTO quiz_attempts (
                student_id, plan_id, module_id, topic_tag, mode,
                questions_json, answers_json, score, total, points_earned, xp_earned
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                student["id"],
                payload.plan_id,
                payload.module_id,
                payload.topic_tag.strip(),
                payload.mode,
                json.dumps([q.model_dump() for q in payload.questions]),
                json.dumps(payload.answers),
                score,
                total,
                points_earned,
                xp_earned,
            ),
        )
        attempt_id = cur.lastrowid
        if points_earned > 0 or xp_earned > 0:
            db.award_xp(
                conn,
                student["id"],
                source_type,
                points=points_earned,
                xp=xp_earned,
                reference_key=f"{source_type}-{attempt_id}",
            )
                # Complete a matching weak-topic practice task after a passing quiz.
        practice_task_completed = False
        planner_xp_earned = 0

        if not is_arena and accuracy >= 70:
            topic = payload.topic_tag.strip()

            weak_task = conn.execute(
                """
                SELECT id FROM study_tasks
                WHERE student_id = ?
                  AND lower(trim(topic_tag)) = lower(?)
                  AND title LIKE 'Practice weak topic:%'
                  AND completed = 0
                ORDER BY id DESC
                LIMIT 1
                """,
                (student["id"], topic),
            ).fetchone()

            if weak_task:
                task_id = weak_task["id"]

                updated = conn.execute(
                    """
                    UPDATE study_tasks
                    SET completed = 1,
                        completed_at = datetime('now')
                    WHERE id = ? AND student_id = ? AND completed = 0
                    """,
                    (task_id, student["id"]),
                )

                if updated.rowcount == 1:
                    practice_task_completed = True

                    awarded = db.award_xp(
                        conn,
                        student["id"],
                        "planner",
                        points=15,
                        xp=15,
                        reference_key=f"task-{task_id}",
                    )

                    if awarded:
                        planner_xp_earned = 15

        analysis = db.get_weak_and_strong_topics(conn, student["id"])

    return {
        "attempt_id": attempt_id,
        "score": score,
        "total": total,
        "accuracy": accuracy,
        "points_earned": points_earned,
        "xp_earned": xp_earned,
        "results": results,
        "weak_topics": analysis["weak_topics"],
        "strong_topics": analysis["strong_topics"],
        "practice_task_completed": practice_task_completed,
        "planner_xp_earned": planner_xp_earned,
        "challenged_friend": challenged_friend,
    }


@app.get("/api/weak-topics")
def weak_topics_endpoint(student: dict[str, Any] = Depends(require_current_student)):
    with db.get_conn() as conn:
        analysis = db.get_weak_and_strong_topics(conn, student["id"])
    return analysis


@app.get("/api/planner/tasks")
def list_planner_tasks(student: dict[str, Any] = Depends(require_current_student)):
    with db.get_conn() as conn:
        tasks = [
            dict(r)
            for r in conn.execute(
                """
                SELECT * FROM study_tasks
                WHERE student_id = ?
                ORDER BY completed ASC, deadline ASC, id DESC
                """,
                (student["id"],),
            ).fetchall()
        ]
        analysis = db.get_weak_and_strong_topics(conn, student["id"])
        existing_topics = {t["topic_tag"].lower() for t in tasks if not t["completed"]}
        recommended_tasks = [
            {
                "title": f"Practice weak topic: {wt['topic_tag']}",
                "topic_tag": wt["topic_tag"],
                "priority": "high",
                "reason": f"Quiz accuracy is {wt['avg_accuracy']}% — recommended for review.",
            }
            for wt in analysis["weak_topics"]
            if wt["topic_tag"].lower() not in existing_topics
        ]
    return {"tasks": tasks, "recommended_tasks": recommended_tasks}


@app.post("/api/planner/tasks")
def create_planner_task(
    payload: TaskCreate,
    student: dict[str, Any] = Depends(require_current_student),
):
    priority = payload.priority.lower()
    if priority not in {"high", "medium", "low"}:
        priority = "medium"
    with db.get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO study_tasks (student_id, title, topic_tag, deadline, priority)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                student["id"],
                payload.title.strip(),
                payload.topic_tag.strip(),
                payload.deadline.strip(),
                priority,
            ),
        )
        task = dict(conn.execute("SELECT * FROM study_tasks WHERE id = ?", (cur.lastrowid,)).fetchone())
    return {"task": task}


@app.patch("/api/planner/tasks/{task_id}")
def toggle_planner_task(
    task_id: int,
    payload: TaskToggle,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM study_tasks WHERE id = ? AND student_id = ?",
            (task_id, student["id"]),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Task not found")
        completed_int = 1 if payload.completed else 0
        conn.execute(
            """
            UPDATE study_tasks
            SET completed = ?, completed_at = CASE WHEN ? = 1 THEN datetime('now') ELSE NULL END
            WHERE id = ?
            """,
            (completed_int, completed_int, task_id),
        )
        xp_awarded = False
        if payload.completed:
            xp_awarded = db.award_xp(
                conn,
                student["id"],
                "planner",
                points=15,
                xp=15,
                reference_key=f"task-{task_id}",
            )
        task = dict(conn.execute("SELECT * FROM study_tasks WHERE id = ?", (task_id,)).fetchone())
    return {"task": task, "xp_awarded": xp_awarded}


@app.delete("/api/planner/tasks/{task_id}")
def delete_planner_task(
    task_id: int,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        cur = conn.execute(
            "DELETE FROM study_tasks WHERE id = ? AND student_id = ?",
            (task_id, student["id"]),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Task not found")
    return {"deleted": True}


@app.get("/api/leaderboard")
def leaderboard_endpoint(
    timeframe: str = Query(default="all", pattern="^(weekly|all)$"),
    scope: str = Query(default="global", pattern="^(global|friends)$"),
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        board = db.get_leaderboard(
            conn, timeframe=timeframe, scope=scope, current_student_id=student["id"]
        )
    return board


# --- Friends Endpoints ---


@app.get("/api/friends/search")
def search_friends_endpoint(
    q: str = Query(default="", max_length=60),
    student: dict[str, Any] = Depends(require_current_student),
):
    cleaned = q.strip()
    if not cleaned:
        return {"students": []}
    with db.get_conn() as conn:
        results = db.search_students(conn, student["id"], cleaned)
    return {"students": results}


@app.get("/api/friends")
def list_friends_endpoint(student: dict[str, Any] = Depends(require_current_student)):
    with db.get_conn() as conn:
        friends = db.get_friends_with_stats(conn, student["id"])
    return {"friends": friends}


@app.get("/api/friends/requests")
def list_friend_requests_endpoint(student: dict[str, Any] = Depends(require_current_student)):
    with db.get_conn() as conn:
        requests_data = db.get_friend_requests(conn, student["id"])
    return requests_data


@app.post("/api/friends/requests")
def send_friend_request_endpoint(
    payload: FriendRequestCreate,
    student: dict[str, Any] = Depends(require_current_student),
):
    receiver_id = payload.receiver_id
    if receiver_id == student["id"]:
        raise HTTPException(status_code=400, detail="You cannot send a friend request to yourself.")

    with db.get_conn() as conn:
        target = conn.execute(
            "SELECT id, username, display_name, is_demo, is_registered FROM students WHERE id = ?",
            (receiver_id,),
        ).fetchone()
        if not target:
            raise HTTPException(status_code=404, detail="Student not found.")
        if target["is_demo"] or not target["is_registered"]:
            raise HTTPException(status_code=400, detail="Demo accounts cannot receive friend requests.")

        if db.are_friends(conn, student["id"], receiver_id):
            raise HTTPException(status_code=400, detail="You are already friends with this student.")

        existing = conn.execute(
            """
            SELECT id, sender_id, receiver_id
            FROM friend_requests
            WHERE status = 'pending'
              AND ((sender_id = ? AND receiver_id = ?) OR (sender_id = ? AND receiver_id = ?))
            LIMIT 1
            """,
            (student["id"], receiver_id, receiver_id, student["id"]),
        ).fetchone()
        if existing:
            if existing["sender_id"] == student["id"]:
                raise HTTPException(status_code=409, detail="Friend request already sent.")
            raise HTTPException(
                status_code=409,
                detail="This student has already sent you a friend request. Accept it from incoming requests.",
            )

        cur = conn.execute(
            """
            INSERT INTO friend_requests (sender_id, receiver_id, status)
            VALUES (?, ?, 'pending')
            """,
            (student["id"], receiver_id),
        )
        req_row = dict(
            conn.execute("SELECT * FROM friend_requests WHERE id = ?", (cur.lastrowid,)).fetchone()
        )
    return {"request": req_row}


@app.post("/api/friends/requests/{request_id}/accept")
def accept_friend_request_endpoint(
    request_id: int,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        req = conn.execute(
            "SELECT * FROM friend_requests WHERE id = ?",
            (request_id,),
        ).fetchone()
        if not req:
            raise HTTPException(status_code=404, detail="Friend request not found.")
        if req["receiver_id"] != student["id"]:
            raise HTTPException(status_code=403, detail="Not authorized to accept this request.")
        if req["status"] != "pending":
            raise HTTPException(status_code=400, detail="Friend request is no longer pending.")

        conn.execute(
            "UPDATE friend_requests SET status = 'accepted', responded_at = datetime('now') WHERE id = ?",
            (request_id,),
        )
        u1, u2 = db.canonical_pair(req["sender_id"], req["receiver_id"])
        conn.execute(
            "INSERT OR IGNORE INTO friendships (user_one_id, user_two_id) VALUES (?, ?)",
            (u1, u2),
        )
    return {"accepted": True, "request_id": request_id}


@app.post("/api/friends/requests/{request_id}/reject")
def reject_friend_request_endpoint(
    request_id: int,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        req = conn.execute(
            "SELECT * FROM friend_requests WHERE id = ?",
            (request_id,),
        ).fetchone()
        if not req:
            raise HTTPException(status_code=404, detail="Friend request not found.")
        if req["receiver_id"] != student["id"]:
            raise HTTPException(status_code=403, detail="Not authorized to reject this request.")
        if req["status"] != "pending":
            raise HTTPException(status_code=400, detail="Friend request is no longer pending.")

        conn.execute(
            "UPDATE friend_requests SET status = 'rejected', responded_at = datetime('now') WHERE id = ?",
            (request_id,),
        )
    return {"rejected": True, "request_id": request_id}


@app.post("/api/friends/requests/{request_id}/cancel")
@app.delete("/api/friends/requests/{request_id}")
def cancel_friend_request_endpoint(
    request_id: int,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        req = conn.execute(
            "SELECT * FROM friend_requests WHERE id = ?",
            (request_id,),
        ).fetchone()
        if not req:
            raise HTTPException(status_code=404, detail="Friend request not found.")
        if req["sender_id"] != student["id"]:
            raise HTTPException(status_code=403, detail="Not authorized to cancel this request.")
        if req["status"] != "pending":
            raise HTTPException(status_code=400, detail="Friend request is no longer pending.")

        conn.execute(
            "UPDATE friend_requests SET status = 'cancelled', responded_at = datetime('now') WHERE id = ?",
            (request_id,),
        )
    return {"cancelled": True, "request_id": request_id}


@app.delete("/api/friends/{friend_id}")
def remove_friend_endpoint(
    friend_id: int,
    student: dict[str, Any] = Depends(require_current_student),
):
    if friend_id == student["id"]:
        raise HTTPException(status_code=400, detail="Invalid friend ID.")
    u1, u2 = db.canonical_pair(student["id"], friend_id)
    with db.get_conn() as conn:
        cur = conn.execute(
            "DELETE FROM friendships WHERE user_one_id = ? AND user_two_id = ?",
            (u1, u2),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Friendship not found.")
    return {"removed": True, "friend_id": friend_id}


@app.get("/api/friends/leaderboard")
def friends_leaderboard_endpoint(
    timeframe: str = Query(default="all", pattern="^(weekly|all)$"),
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        board = db.get_leaderboard(
            conn, timeframe=timeframe, scope="friends", current_student_id=student["id"]
        )
    return board


# --- Study Arena Multiplayer Endpoints ---


class ArenaConnectionManager:
    def __init__(self) -> None:
        self.rooms: dict[str, list[tuple[WebSocket, int]]] = {}

    async def connect(self, room_code: str, websocket: WebSocket, student_id: int) -> None:
        await websocket.accept()
        code = room_code.upper()
        self.rooms.setdefault(code, []).append((websocket, student_id))

    def disconnect(self, room_code: str, websocket: WebSocket) -> None:
        code = room_code.upper()
        if code not in self.rooms:
            return
        self.rooms[code] = [(ws, sid) for ws, sid in self.rooms[code] if ws is not websocket]
        if not self.rooms[code]:
            self.rooms.pop(code, None)

    async def broadcast_room_state(self, room_code: str) -> None:
        code = room_code.upper()
        conns = list(self.rooms.get(code, []))
        if not conns:
            return
        dead: list[WebSocket] = []
        with db.get_conn() as conn:
            for ws, sid in conns:
                state = db.get_arena_room_state(conn, code, current_student_id=sid)
                if not state:
                    continue
                try:
                    await ws.send_json({"type": "room_state", "room": state})
                except Exception:
                    dead.append(ws)
        for ws in dead:
            self.disconnect(code, ws)

    async def broadcast_event(self, room_code: str, payload: dict[str, Any]) -> None:
        code = room_code.upper()
        conns = list(self.rooms.get(code, []))
        dead: list[WebSocket] = []
        for ws, _sid in conns:
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(code, ws)


arena_manager = ArenaConnectionManager()


@app.post("/api/arena/rooms")
async def create_arena_room(
    payload: ArenaRoomCreate,
    student: dict[str, Any] = Depends(rate_limit_ai),
):
    try:
        generated = await ai_service.generate_quiz(
            topic_tag=payload.topic_tag.strip(),
            level=payload.level.strip(),
            count=payload.count,
            allow_offline_fallback=payload.allow_offline_fallback,
        )
    except AIServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.to_detail()) from exc
    with db.get_conn() as conn:
        room_code = db.generate_room_code(conn)
        cur = conn.execute(
            """
            INSERT INTO arena_rooms (
                room_code, host_student_id, topic_tag, level, ai_source,
                questions_json, timer_seconds
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                room_code,
                student["id"],
                payload.topic_tag.strip(),
                payload.level.strip(),
                generated["source"],
                json.dumps(generated["questions"]),
                payload.timer_seconds,
            ),
        )
        room_id = cur.lastrowid
        conn.execute(
            "INSERT INTO arena_room_players (room_id, student_id) VALUES (?, ?)",
            (room_id, student["id"]),
        )
        for fid in payload.invited_friend_ids:
            if fid != student["id"] and db.are_friends(conn, student["id"], fid):
                conn.execute(
                    """
                    INSERT OR IGNORE INTO arena_invites (room_id, sender_id, receiver_id, status)
                    VALUES (?, ?, ?, 'pending')
                    """,
                    (room_id, student["id"], fid),
                )
        room_state = db.get_arena_room_state(conn, room_code, current_student_id=student["id"])
    return {"room": room_state}


@app.get("/api/arena/rooms")
def list_arena_rooms(student: dict[str, Any] = Depends(require_current_student)):
    with db.get_conn() as conn:
        rooms = [
            dict(r)
            for r in conn.execute(
                """
                SELECT
                    ar.id, ar.room_code, ar.topic_tag, ar.level, ar.status,
                    ar.current_question_index, ar.created_at,
                    (SELECT COUNT(*) FROM arena_room_players arp2 WHERE arp2.room_id = ar.id) AS player_count,
                    s.display_name AS host_name
                FROM arena_room_players arp
                JOIN arena_rooms ar ON ar.id = arp.room_id
                JOIN students s ON s.id = ar.host_student_id
                WHERE arp.student_id = ?
                ORDER BY CASE WHEN ar.status = 'active' THEN 0 ELSE 1 END, ar.id DESC
                LIMIT 10
                """,
                (student["id"],),
            ).fetchall()
        ]
        invites = [
            dict(r)
            for r in conn.execute(
                """
                SELECT
                    ai.id AS invite_id, ai.created_at,
                    ar.room_code, ar.topic_tag, ar.level, ar.status,
                    s.display_name AS sender_name, s.username AS sender_username
                FROM arena_invites ai
                JOIN arena_rooms ar ON ar.id = ai.room_id
                JOIN students s ON s.id = ai.sender_id
                WHERE ai.receiver_id = ? AND ai.status = 'pending' AND ar.status = 'active'
                ORDER BY ai.id DESC
                """,
                (student["id"],),
            ).fetchall()
        ]
    return {"rooms": rooms, "invites": invites}


@app.get("/api/arena/rooms/{room_code}")
def get_arena_room(room_code: str, student: dict[str, Any] = Depends(require_current_student)):
    with db.get_conn() as conn:
        room_state = db.get_arena_room_state(conn, room_code, current_student_id=student["id"])
        if not room_state:
            raise HTTPException(status_code=404, detail="Arena room not found.")
    return {"room": room_state}


@app.post("/api/arena/rooms/{room_code}/join")
async def join_arena_room(room_code: str, student: dict[str, Any] = Depends(require_current_student)):
    with db.get_conn() as conn:
        room = conn.execute(
            "SELECT * FROM arena_rooms WHERE upper(room_code) = upper(?) LIMIT 1",
            (room_code.strip(),),
        ).fetchone()
        if not room:
            raise HTTPException(status_code=404, detail="Arena room not found.")
        if room["status"] == "finished":
            raise HTTPException(status_code=400, detail="This Study Arena session has already finished.")
        conn.execute(
            "INSERT OR IGNORE INTO arena_room_players (room_id, student_id) VALUES (?, ?)",
            (room["id"], student["id"]),
        )
        conn.execute(
            "UPDATE arena_invites SET status = 'accepted' WHERE room_id = ? AND receiver_id = ?",
            (room["id"], student["id"]),
        )
        room_state = db.get_arena_room_state(conn, room["room_code"], current_student_id=student["id"])
    await arena_manager.broadcast_room_state(room["room_code"])
    return {"room": room_state}


@app.post("/api/arena/rooms/{room_code}/invite")
def invite_to_arena_room(
    room_code: str,
    payload: ArenaInviteRequest,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        room = conn.execute(
            "SELECT * FROM arena_rooms WHERE upper(room_code) = upper(?) LIMIT 1",
            (room_code.strip(),),
        ).fetchone()
        if not room:
            raise HTTPException(status_code=404, detail="Arena room not found.")
        if room["status"] != "active":
            raise HTTPException(status_code=400, detail="Cannot invite players to a finished room.")
        if not db.are_friends(conn, student["id"], payload.friend_id):
            raise HTTPException(status_code=400, detail="You can only invite accepted friends.")
        conn.execute(
            """
            INSERT INTO arena_invites (room_id, sender_id, receiver_id, status)
            VALUES (?, ?, ?, 'pending')
            ON CONFLICT(room_id, receiver_id) DO UPDATE SET status = 'pending', sender_id = excluded.sender_id
            """,
            (room["id"], student["id"], payload.friend_id),
        )
    return {"invited": True, "room_code": room["room_code"], "friend_id": payload.friend_id}


@app.post("/api/arena/rooms/{room_code}/answer")
async def submit_arena_answer(
    room_code: str,
    payload: ArenaAnswerRequest,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        room = conn.execute(
            "SELECT * FROM arena_rooms WHERE upper(room_code) = upper(?) LIMIT 1",
            (room_code.strip(),),
        ).fetchone()
        if not room:
            raise HTTPException(status_code=404, detail="Arena room not found.")
        if room["status"] != "active":
            raise HTTPException(status_code=400, detail="This Study Arena session has already finished.")

        player = conn.execute(
            "SELECT * FROM arena_room_players WHERE room_id = ? AND student_id = ?",
            (room["id"], student["id"]),
        ).fetchone()
        if not player:
            raise HTTPException(status_code=403, detail="Join the room before submitting answers.")

        questions = json.loads(room["questions_json"])
        if payload.question_index < 0 or payload.question_index >= len(questions):
            raise HTTPException(status_code=400, detail="Invalid question index.")

        existing = conn.execute(
            "SELECT 1 FROM arena_room_answers WHERE room_id = ? AND student_id = ? AND question_index = ?",
            (room["id"], student["id"], payload.question_index),
        ).fetchone()
        if existing:
            raise HTTPException(status_code=409, detail="You have already answered this question.")

        q = questions[payload.question_index]
        is_correct = 1 if payload.selected_index == q["correct_index"] else 0
        speed_bonus = min(10, payload.time_remaining // 3) if is_correct else 0
        points_earned = (20 + speed_bonus) if is_correct else 0

        conn.execute(
            """
            INSERT INTO arena_room_answers (room_id, student_id, question_index, selected_index, is_correct, points_earned)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (room["id"], student["id"], payload.question_index, payload.selected_index, is_correct, points_earned),
        )
        conn.execute(
            """
            UPDATE arena_room_players
            SET score = score + ?,
                correct_count = correct_count + ?,
                answered_count = answered_count + 1
            WHERE room_id = ? AND student_id = ?
            """,
            (points_earned, is_correct, room["id"], student["id"]),
        )
        room_state = db.get_arena_room_state(conn, room["room_code"], current_student_id=student["id"])

    await arena_manager.broadcast_room_state(room["room_code"])
    return {
        "room": room_state,
        "is_correct": bool(is_correct),
        "points_earned": points_earned,
    }


@app.post("/api/arena/rooms/{room_code}/control")
async def control_arena_room(
    room_code: str,
    payload: ArenaControlRequest,
    student: dict[str, Any] = Depends(require_current_student),
):
    awards: dict[int, dict[str, Any]] = {}
    navigation_actions = {"next_question", "prev_question", "jump_question"}
    host_actions = {"pause_timer", "resume_timer", "reset_timer", "finish_game"}

    with db.get_conn() as conn:
        room = conn.execute(
            "SELECT * FROM arena_rooms WHERE upper(room_code) = upper(?) LIMIT 1",
            (room_code.strip(),),
        ).fetchone()
        if not room:
            raise HTTPException(status_code=404, detail="Arena room not found.")
        if room["status"] != "active":
            raise HTTPException(status_code=400, detail="This Study Arena session has already finished.")

        player = conn.execute(
            "SELECT * FROM arena_room_players WHERE room_id = ? AND student_id = ?",
            (room["id"], student["id"]),
        ).fetchone()
        if not player:
            raise HTTPException(status_code=403, detail="Join the room before controlling your session.")

        if payload.action in host_actions and room["host_student_id"] != student["id"]:
            raise HTTPException(status_code=403, detail="Only the room host can control the shared timer or finish the room.")
        if payload.action not in navigation_actions | host_actions:
            raise HTTPException(status_code=400, detail="Unknown Study Arena control action.")

        questions = json.loads(room["questions_json"])
        total_q = len(questions)
        idx = int(player["current_question_index"])

        if payload.action == "next_question":
            if idx + 1 < total_q:
                conn.execute(
                    "UPDATE arena_room_players SET current_question_index = ? WHERE room_id = ? AND student_id = ?",
                    (idx + 1, room["id"], student["id"]),
                )
        elif payload.action == "prev_question":
            if idx > 0:
                conn.execute(
                    "UPDATE arena_room_players SET current_question_index = ? WHERE room_id = ? AND student_id = ?",
                    (idx - 1, room["id"], student["id"]),
                )
        elif payload.action == "jump_question":
            if payload.question_index is not None and 0 <= payload.question_index < total_q:
                conn.execute(
                    "UPDATE arena_room_players SET current_question_index = ? WHERE room_id = ? AND student_id = ?",
                    (payload.question_index, room["id"], student["id"]),
                )
        elif payload.action == "pause_timer":
            conn.execute("UPDATE arena_rooms SET timer_paused = 1 WHERE id = ?", (room["id"],))
        elif payload.action == "resume_timer":
            conn.execute(
                "UPDATE arena_rooms SET timer_paused = 0, question_started_at = datetime('now') WHERE id = ?",
                (room["id"],),
            )
        elif payload.action == "reset_timer":
            conn.execute(
                "UPDATE arena_rooms SET timer_paused = 0, question_started_at = datetime('now') WHERE id = ?",
                (room["id"],),
            )
        elif payload.action == "finish_game":
            res = db.finalize_arena_room(conn, room["id"])
            awards = res["awards"]

        room_state = db.get_arena_room_state(conn, room["room_code"], current_student_id=student["id"])

    await arena_manager.broadcast_room_state(room["room_code"])
    return {"room": room_state, "my_award": awards.get(student["id"])}


@app.websocket("/ws/arena/{room_code}")
async def arena_websocket(websocket: WebSocket, room_code: str):
    token = extract_ws_token(websocket)
    if not token:
        await websocket.close(code=4401)
        return
    with db.get_conn() as conn:
        student = db.get_student_by_session_token(conn, token)
        if not student:
            await websocket.close(code=4401)
            return
        room_state = db.get_arena_room_state(conn, room_code, current_student_id=student["id"])
        if not room_state:
            await websocket.close(code=4404)
            return

    await arena_manager.connect(room_code, websocket, student["id"])
    try:
        await websocket.send_json({"type": "room_state", "room": room_state})
        while True:
            msg = await websocket.receive_json()
            if isinstance(msg, dict) and msg.get("type") == "reaction":
                emoji = str(msg.get("emoji", ""))[:8]
                if emoji:
                    await arena_manager.broadcast_event(
                        room_code,
                        {
                            "type": "reaction",
                            "student_id": student["id"],
                            "display_name": student["display_name"],
                            "emoji": emoji,
                        },
                    )
    except WebSocketDisconnect:
        arena_manager.disconnect(room_code, websocket)
    except Exception:
        arena_manager.disconnect(room_code, websocket)


@app.websocket("/ws/exam-rooms/{room_code}")
async def exam_room_websocket(websocket: WebSocket, room_code: str):
    token = extract_ws_token(websocket)
    if not token:
        await websocket.close(code=4401)
        return
    with db.get_conn() as conn:
        student = db.get_student_by_session_token(conn, token)
        if not student:
            await websocket.close(code=4401)
            return
        room = db.get_exam_room_by_code(conn, room_code, include_answers=bool(student.get("is_admin")))
        if not room:
            await websocket.close(code=4404)
            return

    await exam_ws_manager.connect(room_code, websocket, int(student["id"]), is_admin=bool(student.get("is_admin")))
    try:
        await websocket.send_json({"type": "connected", "room_code": room["room_code"], "status": room["status"]})
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        exam_ws_manager.disconnect(room_code, websocket)
    except Exception:
        exam_ws_manager.disconnect(room_code, websocket)


@app.websocket("/ws/code-lab/{room_code}")
async def code_lab_chat_websocket(websocket: WebSocket, room_code: str):
    """Authenticated room channel for chat, presence and WebRTC signaling (with SQLite chat persistence)."""
    token = extract_ws_token(websocket)
    if not token:
        await websocket.close(code=4401)
        return
    with db.get_conn() as conn:
        student = db.get_student_by_session_token(conn, token)
    if not student:
        await websocket.close(code=4401)
        return

    room = re.sub(r"[^a-zA-Z0-9_-]", "", room_code)[:48] or "learnmate-room"
    await websocket.accept()
    websocket.state.student_id = int(student["id"])
    websocket.state.student_name = str(student["display_name"])
    websocket.state.media = {"camera": False, "mic": False}

    with db.get_conn() as conn:
        history = db.get_code_lab_messages(conn, room, limit=100)
        joined_text = f"{student['display_name']} joined the room"
        saved_join = db.save_code_lab_message(
            conn, room, int(student["id"]), student["display_name"], "system", joined_text
        )

    async with code_lab_lock:
        peers = code_lab_connections.setdefault(room, set())
        existing = [peer for peer in peers if getattr(peer.state, "student_id", None) != int(student["id"])]
        peers.add(websocket)
        await websocket.send_json({"type": "history", "messages": history})
        members = [
            {
                "student_id": getattr(peer.state, "student_id", None),
                "name": getattr(peer.state, "student_name", "Collaborator"),
                "media": getattr(peer.state, "media", {"camera": False, "mic": False}),
            }
            for peer in existing
        ]
        await websocket.send_json({"type": "room-members", "members": members})
        joined = {
            "type": "presence",
            "event": "joined",
            "text": joined_text,
            "student_id": int(student["id"]),
            "name": student["display_name"],
            "created_at": saved_join["created_at"],
        }
        for peer in existing:
            try:
                await peer.send_json(joined)
            except Exception:
                peers.discard(peer)

    try:
        while True:
            payload = await websocket.receive_json()
            if not isinstance(payload, dict):
                continue
            kind = payload.get("type")
            if kind == "chat":
                text = str(payload.get("text", "")).strip()[:2000]
                if not text:
                    continue
                with db.get_conn() as conn:
                    saved_msg = db.save_code_lab_message(
                        conn, room, int(student["id"]), student["display_name"], "chat", text
                    )
                message = {
                    "type": "chat",
                    "text": text,
                    "name": student["display_name"],
                    "student_id": int(student["id"]),
                    "created_at": saved_msg["created_at"],
                }
                async with code_lab_lock:
                    targets = list(code_lab_connections.get(room, set()))
                for peer in targets:
                    try:
                        await peer.send_json(message)
                    except Exception:
                        async with code_lab_lock:
                            code_lab_connections.get(room, set()).discard(peer)
            elif kind == "media-state":
                websocket.state.media = {
                    "camera": bool((payload.get("payload") or {}).get("camera")),
                    "mic": bool((payload.get("payload") or {}).get("mic")),
                }
                outgoing = {
                    "type": kind, "from": str(student["id"]),
                    "name": student["display_name"],
                    "payload": websocket.state.media, "to": "",
                }
                async with code_lab_lock:
                    targets = list(code_lab_connections.get(room, set()))
                for peer in targets:
                    if peer is websocket:
                        continue
                    try:
                        await peer.send_json(outgoing)
                    except Exception:
                        pass
            elif kind in {"webrtc-offer", "webrtc-answer", "webrtc-ice", "media-request"}:
                outgoing = {
                    "type": kind, "from": str(student["id"]),
                    "name": student["display_name"],
                    "payload": payload.get("payload", {}),
                    "to": str(payload.get("to", "")),
                }
                async with code_lab_lock:
                    targets = list(code_lab_connections.get(room, set()))
                for peer in targets:
                    if peer is websocket:
                        continue
                    try:
                        await peer.send_json(outgoing)
                    except Exception:
                        pass
    except WebSocketDisconnect:
        pass
    finally:
        async with code_lab_lock:
            peers = code_lab_connections.get(room, set())
            peers.discard(websocket)
            remaining = list(peers)
        left_event = {
            "type": "presence", "event": "left",
            "student_id": int(student["id"]), "name": student["display_name"],
            "text": f"{student['display_name']} left the room",
        }
        for peer in remaining:
            try:
                await peer.send_json(left_event)
            except Exception:
                pass
