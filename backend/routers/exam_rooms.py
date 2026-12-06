import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from backend import db
from backend.deps import require_admin_student, require_current_student
from backend.schemas.models import (
    ExamRoomCreateRequest,
    ExamRoomJoinRequest,
    ExamRoomStartAttemptRequest,
    ExamRoomSubmitRequest,
    ProctorAdminActionRequest,
)
from backend.services.exam_ws_manager import exam_ws_manager

router = APIRouter(prefix="/api/exam-rooms", tags=["exam_rooms"])


@router.get("/admin/source-quizzes")
def list_source_quizzes(
    _admin: dict[str, Any] = Depends(require_admin_student),
):
    with db.get_conn() as conn:
        return db.list_source_quizzes_for_admin(conn)


@router.post("")
def create_exam_room(
    payload: ExamRoomCreateRequest,
    admin: dict[str, Any] = Depends(require_admin_student),
):
    questions: list[dict[str, Any]] = []
    topic_tag = payload.topic_tag.strip() or "General"
    difficulty = payload.difficulty.strip() or "Intermediate"

    with db.get_conn() as conn:
        if payload.source_type == "existing_quiz":
            if payload.source_quiz_id:
                q_row = conn.execute(
                    "SELECT * FROM generated_quizzes WHERE id = ?",
                    (payload.source_quiz_id,),
                ).fetchone()
                if not q_row:
                    raise HTTPException(status_code=404, detail="Source quiz not found.")
                topic_tag = payload.topic_tag.strip() or q_row["topic_tag"]
                difficulty = payload.difficulty.strip() or q_row["difficulty"]
                q_rows = conn.execute(
                    "SELECT * FROM generated_questions WHERE quiz_id = ? ORDER BY question_index ASC",
                    (payload.source_quiz_id,),
                ).fetchall()
                for q in q_rows:
                    questions.append(
                        {
                            "question_type": q["question_type"],
                            "question": q["question_text"],
                            "options": json.loads(q["options_json"] or "[]"),
                            "correct_index": q["correct_index"],
                            "expected_answer": q["expected_answer"] or "",
                            "key_points": json.loads(q["key_points_json"] or "[]"),
                            "explanation": q["explanation"] or "",
                        }
                    )
            elif payload.source_arena_room_id:
                ar_row = conn.execute(
                    "SELECT * FROM arena_rooms WHERE id = ?",
                    (payload.source_arena_room_id,),
                ).fetchone()
                if not ar_row:
                    raise HTTPException(status_code=404, detail="Source Arena room not found.")
                topic_tag = payload.topic_tag.strip() or ar_row["topic_tag"]
                difficulty = payload.difficulty.strip() or ar_row["level"]
                for q in json.loads(ar_row["questions_json"] or "[]"):
                    questions.append(
                        {
                            "question_type": q.get("question_type", "mcq"),
                            "question": q.get("question", ""),
                            "options": list(q.get("options") or []),
                            "correct_index": q.get("correct_index"),
                            "expected_answer": q.get("expected_answer", ""),
                            "key_points": list(q.get("key_points") or []),
                            "explanation": q.get("explanation", ""),
                        }
                    )
            else:
                raise HTTPException(
                    status_code=400,
                    detail="Select either a source quiz or an existing Arena room to convert.",
                )
        else:
            questions = [q.model_dump() for q in payload.questions]

        if not questions:
            raise HTTPException(status_code=400, detail="At least one question is required to create an examination room.")

        room = db.create_exam_room(
            conn,
            admin_id=admin["id"],
            title=payload.title,
            description=payload.description,
            instructions=payload.instructions,
            source_type=payload.source_type,
            source_quiz_id=payload.source_quiz_id,
            source_arena_room_id=payload.source_arena_room_id,
            topic_tag=topic_tag,
            difficulty=difficulty,
            questions=questions,
            duration_minutes=payload.duration_minutes,
            scheduled_start_at=payload.scheduled_start_at,
            scheduled_end_at=payload.scheduled_end_at,
            proctoring_enabled=payload.proctoring_enabled,
            require_webcam=payload.require_webcam,
            allow_late_join=payload.allow_late_join,
        )
    return {"room": room}


@router.get("")
def list_exam_rooms(
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        rooms = db.list_exam_rooms_for_user(
            conn,
            student_id=student["id"],
            is_admin=bool(student.get("is_admin")),
        )
    return {"rooms": rooms}


@router.post("/join")
async def join_exam_room_by_code(
    payload: ExamRoomJoinRequest,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        try:
            room, attempt = db.join_exam_room(
                conn,
                room_code=payload.room_code,
                student_id=student["id"],
            )
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    await exam_ws_manager.broadcast_event(
        room["room_code"],
        {
            "type": "student_joined",
            "room_code": room["room_code"],
            "student_id": student["id"],
            "display_name": student["display_name"],
        },
        admins_only=True,
    )
    return {"room": room, "attempt": attempt}


@router.get("/{room_code}")
def get_exam_room(
    room_code: str,
    student: dict[str, Any] = Depends(require_current_student),
):
    is_admin = bool(student.get("is_admin"))
    with db.get_conn() as conn:
        room = db.get_exam_room_by_code(conn, room_code, include_answers=is_admin)
        if not room:
            raise HTTPException(status_code=404, detail="Examination room not found.")
        attempt_row = conn.execute(
            "SELECT * FROM exam_attempts WHERE room_id = ? AND student_id = ?",
            (room["id"], student["id"]),
        ).fetchone()
        attempt = db._serialize_exam_attempt(attempt_row) if attempt_row else None
        proctor_session = None
        if attempt and attempt.get("proctor_session_id"):
            proctor_session = db.get_proctor_session(conn, attempt["proctor_session_id"], student_id=student["id"])
    return {"room": room, "attempt": attempt, "proctor_session": proctor_session}


@router.post("/{room_code}/start")
async def start_exam_room(
    room_code: str,
    _admin: dict[str, Any] = Depends(require_admin_student),
):
    with db.get_conn() as conn:
        try:
            room = db.start_exam_room(conn, room_code)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if not room:
            raise HTTPException(status_code=404, detail="Examination room not found.")
    await exam_ws_manager.broadcast_event(
        room["room_code"],
        {"type": "exam_started", "room_code": room["room_code"], "status": "active"},
    )
    return {"room": room}


@router.post("/{room_code}/end")
async def end_exam_room(
    room_code: str,
    _admin: dict[str, Any] = Depends(require_admin_student),
):
    with db.get_conn() as conn:
        room = db.end_exam_room(conn, room_code)
        if not room:
            raise HTTPException(status_code=404, detail="Examination room not found.")
    await exam_ws_manager.broadcast_event(
        room["room_code"],
        {"type": "exam_ended", "room_code": room["room_code"], "status": "ended"},
    )
    return {"room": room}


@router.post("/{room_code}/start-attempt")
async def start_student_exam_attempt(
    room_code: str,
    payload: ExamRoomStartAttemptRequest,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        try:
            room, attempt, proctor_session = db.start_exam_attempt(
                conn,
                room_code=room_code,
                student_id=student["id"],
                camera_verified=payload.camera_verified,
            )
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    await exam_ws_manager.broadcast_event(
        room["room_code"],
        {
            "type": "attempt_started",
            "room_code": room["room_code"],
            "student_id": student["id"],
            "attempt": attempt,
        },
        admins_only=True,
    )
    return {"room": room, "attempt": attempt, "proctor_session": proctor_session}


@router.post("/{room_code}/submit")
async def submit_student_exam_attempt(
    room_code: str,
    payload: ExamRoomSubmitRequest,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        try:
            attempt = db.submit_exam_attempt(
                conn,
                room_code=room_code,
                student_id=student["id"],
                answers=[a.model_dump() for a in payload.answers],
                duration_seconds=payload.duration_seconds,
            )
        except LookupError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            msg = str(exc)
            if msg.startswith("EXAM_LOCKED:"):
                raise HTTPException(status_code=423, detail=msg.replace("EXAM_LOCKED:", "").strip()) from exc
            raise HTTPException(status_code=403, detail=msg) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    await exam_ws_manager.broadcast_event(
        room_code.strip().upper(),
        {
            "type": "attempt_submitted",
            "room_code": room_code.strip().upper(),
            "student_id": student["id"],
            "attempt": attempt,
        },
        admins_only=True,
    )
    return {"attempt": attempt}


@router.get("/{room_code}/monitor")
def monitor_exam_room(
    room_code: str,
    _admin: dict[str, Any] = Depends(require_admin_student),
):
    with db.get_conn() as conn:
        data = db.get_exam_room_monitor(conn, room_code)
        if not data:
            raise HTTPException(status_code=404, detail="Examination room not found.")
    return data


def _resolve_exam_student_session(conn, room_code: str, student_id: int):
    room_row = conn.execute(
        "SELECT id, room_code FROM exam_rooms WHERE upper(room_code) = upper(?) LIMIT 1",
        (room_code.strip(),),
    ).fetchone()
    if not room_row:
        raise HTTPException(status_code=404, detail="Examination room not found.")
    attempt_row = conn.execute(
        "SELECT * FROM exam_attempts WHERE room_id = ? AND student_id = ?",
        (room_row["id"], student_id),
    ).fetchone()
    if not attempt_row:
        raise HTTPException(status_code=404, detail="Student attempt not found in this examination room.")
    return room_row, attempt_row


@router.post("/{room_code}/students/{student_id}/terminate")
async def admin_terminate_exam_student(
    room_code: str,
    student_id: int,
    payload: ProctorAdminActionRequest,
    admin: dict[str, Any] = Depends(require_admin_student),
):
    reason = payload.reason.strip() or "Terminated by administrator based on AI proctoring."
    with db.get_conn() as conn:
        room_row, attempt_row = _resolve_exam_student_session(conn, room_code, student_id)
        session = None
        if attempt_row["proctor_session_id"]:
            session = db.terminate_proctor_session(
                conn,
                session_id=attempt_row["proctor_session_id"],
                admin_id=admin["id"],
                reason=reason,
                termination_type="admin_manual",
            )
        else:
            conn.execute(
                """
                UPDATE exam_attempts
                SET status = 'terminated',
                    is_terminated = 1,
                    is_locked = 1,
                    lock_reason = ?,
                    termination_type = 'admin_manual',
                    termination_reason = ?,
                    terminated_by = ?,
                    terminated_at = datetime('now'),
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (reason[:400], reason[:400], admin["id"], attempt_row["id"]),
            )
        updated_attempt = conn.execute(
            "SELECT * FROM exam_attempts WHERE id = ?",
            (attempt_row["id"],),
        ).fetchone()
        attempt_dict = db._serialize_exam_attempt(updated_attempt)

    await exam_ws_manager.broadcast_event(
        room_row["room_code"],
        {
            "type": "student_terminated",
            "room_code": room_row["room_code"],
            "student_id": student_id,
            "reason": reason,
            "termination_type": "admin_manual",
            "attempt": attempt_dict,
            "session": session,
        },
        target_student_id=student_id,
    )
    return {"attempt": attempt_dict, "session": session}


@router.post("/{room_code}/students/{student_id}/unlock")
async def admin_unlock_exam_student(
    room_code: str,
    student_id: int,
    payload: ProctorAdminActionRequest,
    admin: dict[str, Any] = Depends(require_admin_student),
):
    reason = payload.reason.strip() or "Unlocked by administrator."
    with db.get_conn() as conn:
        room_row, attempt_row = _resolve_exam_student_session(conn, room_code, student_id)
        if attempt_row["is_terminated"] or attempt_row["status"] == "terminated":
            raise HTTPException(status_code=403, detail="Examination has been terminated and cannot be unlocked.")
        session = None
        if attempt_row["proctor_session_id"]:
            try:
                session = db.admin_unlock_proctor_session(
                    conn,
                    session_id=attempt_row["proctor_session_id"],
                    admin_id=admin["id"],
                    details=reason,
                )
            except PermissionError as exc:
                raise HTTPException(status_code=403, detail=str(exc)) from exc
        else:
            conn.execute(
                """
                UPDATE exam_attempts
                SET status = CASE WHEN status = 'locked' THEN 'in_progress' ELSE status END,
                    is_locked = 0,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (attempt_row["id"],),
            )
        updated_attempt = conn.execute(
            "SELECT * FROM exam_attempts WHERE id = ?",
            (attempt_row["id"],),
        ).fetchone()
        attempt_dict = db._serialize_exam_attempt(updated_attempt)

    await exam_ws_manager.broadcast_event(
        room_row["room_code"],
        {
            "type": "student_unlocked",
            "room_code": room_row["room_code"],
            "student_id": student_id,
            "attempt": attempt_dict,
            "session": session,
        },
        target_student_id=student_id,
    )
    return {"attempt": attempt_dict, "session": session}


@router.post("/{room_code}/students/{student_id}/lock")
async def admin_lock_exam_student(
    room_code: str,
    student_id: int,
    payload: ProctorAdminActionRequest,
    admin: dict[str, Any] = Depends(require_admin_student),
):
    reason = payload.reason.strip() or "Locked by administrator."
    with db.get_conn() as conn:
        room_row, attempt_row = _resolve_exam_student_session(conn, room_code, student_id)
        if attempt_row["is_terminated"] or attempt_row["status"] == "terminated":
            raise HTTPException(status_code=403, detail="Examination has been terminated.")
        session = None
        if attempt_row["proctor_session_id"]:
            try:
                session = db.admin_lock_proctor_session(
                    conn,
                    session_id=attempt_row["proctor_session_id"],
                    admin_id=admin["id"],
                    reason=reason,
                )
            except PermissionError as exc:
                raise HTTPException(status_code=403, detail=str(exc)) from exc
        else:
            new_locks = int(attempt_row["lock_count"] or 0) + 1
            term = new_locks >= db.PROCTOR_MAX_LOCKS
            conn.execute(
                """
                UPDATE exam_attempts
                SET status = ?,
                    is_locked = 1,
                    lock_count = ?,
                    lock_reason = ?,
                    is_terminated = ?,
                    termination_type = ?,
                    termination_reason = ?,
                    terminated_at = CASE WHEN ? THEN datetime('now') ELSE terminated_at END,
                    updated_at = datetime('now')
                WHERE id = ?
                """,
                (
                    "terminated" if term else "locked",
                    new_locks,
                    reason[:400],
                    1 if term else 0,
                    "auto_ai_proctoring" if term else "",
                    f"Automatic AI-proctoring termination: {db.PROCTOR_MAX_LOCKS} examination locks reached." if term else "",
                    1 if term else 0,
                    attempt_row["id"],
                ),
            )
        updated_attempt = conn.execute(
            "SELECT * FROM exam_attempts WHERE id = ?",
            (attempt_row["id"],),
        ).fetchone()
        attempt_dict = db._serialize_exam_attempt(updated_attempt)

    ev_name = "student_terminated" if attempt_dict.get("is_terminated") else "student_locked"
    await exam_ws_manager.broadcast_event(
        room_row["room_code"],
        {
            "type": ev_name,
            "room_code": room_row["room_code"],
            "student_id": student_id,
            "reason": reason,
            "attempt": attempt_dict,
            "session": session,
        },
        target_student_id=student_id,
    )
    return {"attempt": attempt_dict, "session": session}
