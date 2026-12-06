import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from backend import db
from backend.deps import rate_limit_ai, require_current_student
from backend.schemas.models import PracticeQuizGenerateRequest, PracticeQuizSubmitRequest
from backend.services import quiz_service
from backend.services.gemini_service import AIServiceError

router = APIRouter(prefix="/api/quizzes", tags=["quizzes"])


@router.post("/practice/generate")
async def generate_practice_quiz(
    payload: PracticeQuizGenerateRequest,
    student: dict[str, Any] = Depends(rate_limit_ai),
):
    if not payload.topic_tag.strip() and payload.material_id is None:
        raise HTTPException(
            status_code=400,
            detail="Provide either a topic_tag or select a study material from your Study Vault.",
        )

    try:
        with db.get_conn() as conn:
            created = await quiz_service.create_and_store_quiz(
                conn,
                student_id=student["id"],
                topic_tag=payload.topic_tag,
                level=payload.level,
                count=payload.count,
                question_type=payload.question_type,
                mode=payload.mode,
                time_limit_seconds=payload.time_limit_seconds,
                material_id=payload.material_id,
                plan_id=payload.plan_id,
                module_id=payload.module_id,
                language=payload.language,
                allow_offline_fallback=payload.allow_offline_fallback,
            )
    except AIServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.to_detail()) from exc

    # Never expose answer keys before submission
    return quiz_service.sanitize_quiz_for_client(created, include_answer_key=False)


@router.post("/practice/submit")
async def submit_practice_quiz(
    payload: PracticeQuizSubmitRequest,
    student: dict[str, Any] = Depends(require_current_student),
):
    if payload.quiz_id is None:
        raise HTTPException(status_code=400, detail="quiz_id is required for Practice Arena submission.")
    if not payload.answers:
        raise HTTPException(status_code=400, detail="Answers cannot be empty.")

    with db.get_conn() as conn:
        terminated_row = conn.execute(
            """
            SELECT termination_reason FROM proctor_sessions
            WHERE student_id = ? AND quiz_id = ? AND is_terminated = 1
            LIMIT 1
            """,
            (student["id"], payload.quiz_id),
        ).fetchone()
        if terminated_row:
            raise HTTPException(
                status_code=403,
                detail=terminated_row["termination_reason"] or "Examination has been terminated due to proctoring violations.",
            )
        locked_row = conn.execute(
            """
            SELECT id FROM proctor_sessions
            WHERE student_id = ? AND quiz_id = ? AND status = 'in_progress' AND is_locked = 1
            LIMIT 1
            """,
            (student["id"], payload.quiz_id),
        ).fetchone()
        if locked_row:
            raise HTTPException(
                status_code=423,
                detail="Quiz is currently locked due to suspicious activity. Return to normal exam behavior to unlock.",
            )
        result = await quiz_service.grade_stored_quiz(
            conn,
            student_id=student["id"],
            quiz_id=payload.quiz_id,
            answers=[a.model_dump() for a in payload.answers],
            duration_seconds=payload.duration_seconds,
            challenged_friend_id=payload.challenged_friend_id,
            language=student.get("preferred_language", "en") or "en",
        )
    return result


@router.get("/history")
def get_quiz_history(student: dict[str, Any] = Depends(require_current_student)):
    with db.get_conn() as conn:
        rows = conn.execute(
            """
            SELECT id, plan_id, module_id, topic_tag, mode, score, total,
                   points_earned, xp_earned, ai_source, duration_seconds, created_at
            FROM quiz_attempts
            WHERE student_id = ?
            ORDER BY id DESC
            LIMIT 40
            """,
            (student["id"],),
        ).fetchall()
    history = []
    for r in rows:
        item = dict(r)
        total = item["total"] or 1
        item["accuracy"] = round((item["score"] / total) * 100, 1)
        history.append(item)
    return {"history": history}


@router.get("/history/{attempt_id}")
def get_quiz_attempt_detail(
    attempt_id: int,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM quiz_attempts WHERE id = ? AND student_id = ?",
            (attempt_id, student["id"]),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Quiz attempt not found.")
    item = dict(row)
    item["questions"] = json.loads(item.pop("questions_json", "[]") or "[]")
    item["answers"] = json.loads(item.pop("answers_json", "[]") or "[]")
    item["accuracy"] = round((item["score"] / (item["total"] or 1)) * 100, 1)
    return {"attempt": item}
