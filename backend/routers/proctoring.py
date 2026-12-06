import base64
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response

from backend import db
from backend.deps import require_admin_student, require_current_student
from backend.schemas.models import (
    ProctorAdminActionRequest,
    ProctorAutosaveRequest,
    ProctorCompleteRequest,
    ProctorEventCreateRequest,
    ProctorHeartbeatRequest,
    ProctorLockRequest,
    ProctorReviewRequest,
    ProctorSessionStartRequest,
    ProctorUnlockRequest,
)
from backend.services import quiz_service
from backend.services.exam_ws_manager import exam_ws_manager
from backend.services.storage_service import LocalStorageAdapter

router = APIRouter(prefix="/api/proctoring", tags=["proctoring"])
_evidence_storage = LocalStorageAdapter()


def _save_evidence_screenshot(student_id: int, screenshot_base64: str | None) -> str:
    if not screenshot_base64:
        return ""
    raw = screenshot_base64.strip()
    ext = "jpg"
    if raw.startswith("data:image/"):
        header, _, b64_part = raw.partition(",")
        if "png" in header.lower():
            ext = "png"
        elif "webp" in header.lower():
            ext = "webp"
        raw = b64_part
    if not raw:
        return ""
    try:
        data = base64.b64decode(raw, validate=True)
    except Exception:
        return ""
    if not data or len(data) > 512 * 1024:
        return ""
    return _evidence_storage.save_bytes(student_id, ext, data)


async def _notify_exam_room_proctor_update(
    conn,
    session: dict[str, Any],
    event_type: str = "proctor_update",
    event: dict[str, Any] | None = None,
) -> None:
    room_id = session.get("exam_room_id")
    if not room_id:
        return
    room_row = conn.execute("SELECT room_code FROM exam_rooms WHERE id = ?", (room_id,)).fetchone()
    if not room_row:
        return
    room_code = room_row["room_code"]
    payload: dict[str, Any] = {
        "type": event_type,
        "room_code": room_code,
        "student_id": session.get("student_id"),
        "session": session,
    }
    if event is not None:
        payload["event"] = event
    await exam_ws_manager.broadcast_event(
        room_code,
        payload,
        target_student_id=int(session["student_id"]),
    )


@router.post("/sessions")
def start_proctoring_session(
    payload: ProctorSessionStartRequest,
    student: dict[str, Any] = Depends(require_current_student),
):
    if not payload.camera_verified:
        raise HTTPException(
            status_code=400,
            detail="Webcam verification is required before starting a proctored quiz.",
        )
    with db.get_conn() as conn:
        quiz = conn.execute(
            "SELECT id, student_id FROM generated_quizzes WHERE id = ? AND student_id = ?",
            (payload.quiz_id, student["id"]),
        ).fetchone()
        if not quiz:
            raise HTTPException(status_code=404, detail="Quiz not found.")
        session = db.create_proctor_session(
            conn,
            student_id=student["id"],
            quiz_id=payload.quiz_id,
            camera_verified=payload.camera_verified,
        )
    return {"session": session}


@router.get("/sessions/active")
def get_active_proctoring_session(
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        session = db.get_active_proctor_session_for_student(conn, student["id"])
        if not session:
            return {"session": None, "quiz": None}
        quiz_data = db.get_generated_quiz_with_questions(conn, session["quiz_id"], student["id"])
        if not quiz_data:
            return {"session": None, "quiz": None}
        sanitized = quiz_service.sanitize_quiz_for_client(quiz_data, include_answer_key=False)
    return {"session": session, "quiz": sanitized}


@router.get("/sessions/{session_id}")
def get_proctoring_session(
    session_id: int,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        session = db.get_proctor_session(conn, session_id, student_id=student["id"])
        if not session:
            raise HTTPException(status_code=404, detail="Proctoring session not found.")
        events = db.get_proctor_events(conn, session_id)
    return {"session": session, "events": events}


@router.post("/sessions/{session_id}/events")
async def log_proctoring_event(
    session_id: int,
    payload: ProctorEventCreateRequest,
    student: dict[str, Any] = Depends(require_current_student),
):
    evidence_path = _save_evidence_screenshot(student["id"], payload.screenshot_base64)
    with db.get_conn() as conn:
        try:
            event, session = db.record_proctor_event(
                conn,
                session_id=session_id,
                student_id=student["id"],
                event_type=payload.event_type,
                duration_seconds=payload.duration_seconds,
                details=payload.details,
                evidence_path=evidence_path,
            )
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if session.get("exam_room_id"):
            ev_name = (
                "student_terminated"
                if session.get("is_terminated")
                else "student_locked"
                if session.get("is_locked")
                else "proctor_alert"
            )
            await _notify_exam_room_proctor_update(conn, session, event_type=ev_name, event=event)
    return {"event": event, "session": session}


@router.post("/sessions/{session_id}/autosave")
def autosave_proctoring_progress(
    session_id: int,
    payload: ProctorAutosaveRequest,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        try:
            session = db.autosave_proctor_session(
                conn,
                session_id=session_id,
                student_id=student["id"],
                answers_draft=[a.model_dump() for a in payload.answers],
                elapsed_seconds=payload.elapsed_seconds,
                remaining_seconds=payload.remaining_seconds,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if not session:
            raise HTTPException(status_code=404, detail="Proctoring session not found.")
    return {"session": session}


@router.post("/sessions/{session_id}/lock")
async def lock_proctoring_session(
    session_id: int,
    payload: ProctorLockRequest,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        try:
            session = db.lock_proctor_session(
                conn,
                session_id=session_id,
                student_id=student["id"],
                reason=payload.reason,
                details=payload.details,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if not session:
            raise HTTPException(status_code=404, detail="Proctoring session not found.")
        if session.get("exam_room_id"):
            ev_name = "student_terminated" if session.get("is_terminated") else "student_locked"
            await _notify_exam_room_proctor_update(conn, session, event_type=ev_name)
    return {"session": session}


@router.post("/sessions/{session_id}/heartbeat")
def heartbeat_proctoring_session(
    session_id: int,
    payload: ProctorHeartbeatRequest,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        result = db.record_proctor_heartbeat(
            conn,
            session_id=session_id,
            student_id=student["id"],
            normal_behavior=payload.normal_behavior,
            camera_connected=payload.camera_connected,
            face_count=payload.face_count,
            face_status=payload.face_status,
            phone_visible=payload.phone_visible,
            tab_visible=payload.tab_visible,
        )
        if not result:
            raise HTTPException(status_code=404, detail="Proctoring session not found.")
    return result


@router.post("/sessions/{session_id}/unlock")
def unlock_proctoring_session(
    session_id: int,
    payload: ProctorUnlockRequest,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        try:
            session = db.unlock_proctor_session(
                conn,
                session_id=session_id,
                student_id=student["id"],
                details=payload.details,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if not session:
            raise HTTPException(status_code=404, detail="Proctoring session not found.")
    return {"session": session}


@router.post("/sessions/{session_id}/complete")
def complete_proctoring_session(
    session_id: int,
    payload: ProctorCompleteRequest,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        try:
            session = db.complete_proctor_session(
                conn,
                session_id=session_id,
                student_id=student["id"],
                attempt_id=payload.attempt_id,
                status=payload.status,
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if not session:
            raise HTTPException(status_code=404, detail="Proctoring session not found.")
    return {"session": session}


@router.get("/evidence/{event_id}")
def get_proctoring_evidence(
    event_id: int,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        ev = db.get_proctor_evidence_row(conn, event_id)
    if not ev or not ev.get("evidence_path"):
        raise HTTPException(status_code=404, detail="Evidence not found.")
    if not student.get("is_admin") and int(ev["student_id"]) != int(student["id"]):
        raise HTTPException(status_code=403, detail="Access denied.")
    try:
        data = _evidence_storage.read_bytes(ev["evidence_path"])
    except Exception as exc:
        raise HTTPException(status_code=404, detail="Evidence file missing.") from exc
    media_type = "image/png" if ev["evidence_path"].endswith(".png") else "image/webp" if ev["evidence_path"].endswith(".webp") else "image/jpeg"
    return Response(content=data, media_type=media_type)


# --- Admin Proctoring Dashboard Endpoints ---


@router.get("/admin/attempts")
def admin_list_proctored_attempts(
    flagged_only: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=200),
    _admin: dict[str, Any] = Depends(require_admin_student),
):
    with db.get_conn() as conn:
        attempts = db.list_admin_proctor_attempts(conn, flagged_only=flagged_only, limit=limit)
    return {"attempts": attempts}


@router.get("/admin/attempts/{session_id}")
def admin_get_proctored_attempt_detail(
    session_id: int,
    _admin: dict[str, Any] = Depends(require_admin_student),
):
    with db.get_conn() as conn:
        detail = db.get_admin_proctor_attempt_detail(conn, session_id)
        if not detail:
            raise HTTPException(status_code=404, detail="Proctored attempt not found.")
    return {"attempt": detail}


@router.patch("/admin/attempts/{session_id}/review")
def admin_review_proctored_attempt(
    session_id: int,
    payload: ProctorReviewRequest,
    admin: dict[str, Any] = Depends(require_admin_student),
):
    with db.get_conn() as conn:
        detail = db.review_admin_proctor_attempt(
            conn,
            session_id=session_id,
            admin_id=admin["id"],
            review_status=payload.review_status,
            review_notes=payload.review_notes,
        )
        if not detail:
            raise HTTPException(status_code=404, detail="Proctored attempt not found.")
    return {"attempt": detail}


@router.post("/admin/attempts/{session_id}/terminate")
async def admin_terminate_proctored_attempt(
    session_id: int,
    payload: ProctorAdminActionRequest,
    admin: dict[str, Any] = Depends(require_admin_student),
):
    with db.get_conn() as conn:
        session = db.terminate_proctor_session(
            conn,
            session_id=session_id,
            admin_id=admin["id"],
            reason=payload.reason or "Terminated by administrator based on AI proctoring.",
            termination_type="admin_manual",
        )
        if not session:
            raise HTTPException(status_code=404, detail="Proctored attempt not found.")
        if session.get("exam_room_id"):
            await _notify_exam_room_proctor_update(conn, session, event_type="student_terminated")
        detail = db.get_admin_proctor_attempt_detail(conn, session_id)
    return {"session": session, "attempt": detail}


@router.post("/admin/attempts/{session_id}/unlock")
async def admin_unlock_proctored_attempt(
    session_id: int,
    payload: ProctorAdminActionRequest,
    admin: dict[str, Any] = Depends(require_admin_student),
):
    with db.get_conn() as conn:
        try:
            session = db.admin_unlock_proctor_session(
                conn,
                session_id=session_id,
                admin_id=admin["id"],
                details=payload.reason or "Unlocked by administrator.",
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if not session:
            raise HTTPException(status_code=404, detail="Proctored attempt not found.")
        if session.get("exam_room_id"):
            await _notify_exam_room_proctor_update(conn, session, event_type="student_unlocked")
        detail = db.get_admin_proctor_attempt_detail(conn, session_id)
    return {"session": session, "attempt": detail}


@router.post("/admin/attempts/{session_id}/lock")
async def admin_lock_proctored_attempt(
    session_id: int,
    payload: ProctorAdminActionRequest,
    admin: dict[str, Any] = Depends(require_admin_student),
):
    with db.get_conn() as conn:
        try:
            session = db.admin_lock_proctor_session(
                conn,
                session_id=session_id,
                admin_id=admin["id"],
                reason=payload.reason or "Locked by administrator.",
            )
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc)) from exc
        if not session:
            raise HTTPException(status_code=404, detail="Proctored attempt not found.")
        if session.get("exam_room_id"):
            ev_name = "student_terminated" if session.get("is_terminated") else "student_locked"
            await _notify_exam_room_proctor_update(conn, session, event_type=ev_name)
        detail = db.get_admin_proctor_attempt_detail(conn, session_id)
    return {"session": session, "attempt": detail}
