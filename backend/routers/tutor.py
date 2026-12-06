import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from backend import db
from backend.deps import rate_limit_ai, require_current_student
from backend.schemas.models import TutorAskRequest
from backend.services import document_service, gemini_service, retrieval_service
from backend.services.gemini_service import AIServiceError

router = APIRouter(prefix="/api/tutor", tags=["tutor"])


def _serialize_message(row: dict[str, Any]) -> dict[str, Any]:
    item = dict(row)
    try:
        item["citations"] = json.loads(item.pop("citations_json", "[]") or "[]")
    except json.JSONDecodeError:
        item["citations"] = []
    try:
        item["follow_ups"] = json.loads(item.pop("follow_ups_json", "[]") or "[]")
    except json.JSONDecodeError:
        item["follow_ups"] = []
    return item


@router.get("/conversations")
def list_conversations(student: dict[str, Any] = Depends(require_current_student)):
    with db.get_conn() as conn:
        rows = conn.execute(
            """
            SELECT c.*, sm.title AS material_title
            FROM ai_conversations c
            LEFT JOIN study_materials sm ON sm.id = c.material_id
            WHERE c.student_id = ?
            ORDER BY c.updated_at DESC, c.id DESC
            LIMIT 40
            """,
            (student["id"],),
        ).fetchall()
    return {"conversations": [dict(r) for r in rows]}


@router.get("/conversations/{conversation_id}")
def get_conversation_detail(
    conversation_id: int,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        conv = conn.execute(
            """
            SELECT c.*, sm.title AS material_title
            FROM ai_conversations c
            LEFT JOIN study_materials sm ON sm.id = c.material_id
            WHERE c.id = ? AND c.student_id = ?
            """,
            (conversation_id, student["id"]),
        ).fetchone()
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        msgs = conn.execute(
            "SELECT * FROM ai_messages WHERE conversation_id = ? ORDER BY id ASC",
            (conversation_id,),
        ).fetchall()
    return {
        "conversation": dict(conv),
        "messages": [_serialize_message(dict(m)) for m in msgs],
    }


@router.delete("/conversations/{conversation_id}")
def delete_conversation(
    conversation_id: int,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        cur = conn.execute(
            "DELETE FROM ai_conversations WHERE id = ? AND student_id = ?",
            (conversation_id, student["id"]),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Conversation not found.")
    return {"deleted": True}


@router.post("/ask")
async def ask_ai_tutor(
    payload: TutorAskRequest,
    student: dict[str, Any] = Depends(rate_limit_ai),
):
    question = payload.message.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Question cannot be empty.")

    with db.get_conn() as conn:
        conv = None
        if payload.conversation_id is not None:
            conv = conn.execute(
                "SELECT * FROM ai_conversations WHERE id = ? AND student_id = ?",
                (payload.conversation_id, student["id"]),
            ).fetchone()
            if not conv:
                raise HTTPException(status_code=404, detail="Conversation not found.")

        material_id = payload.material_id if payload.material_id is not None else (conv["material_id"] if conv else None)
        material = None
        if material_id is not None:
            material = document_service.get_material_detail(conn, student["id"], material_id)
            if not material:
                raise HTTPException(status_code=404, detail="Study material not found.")

        subject = payload.subject.strip() or (material["subject"] if material else (conv["subject"] if conv else "General"))
        topic = payload.topic.strip() or (material["topic"] if material else (conv["topic"] if conv else ""))

        if conv is None:
            title = (question[:60] + "...") if len(question) > 60 else question
            cur = conn.execute(
                """
                INSERT INTO ai_conversations (
                    student_id, material_id, plan_id, title, subject, topic, explanation_mode, language
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    student["id"],
                    material_id,
                    payload.plan_id,
                    title,
                    subject,
                    topic,
                    payload.explanation_mode,
                    payload.language,
                ),
            )
            conv_id = cur.lastrowid
        else:
            conv_id = conv["id"]
            conn.execute(
                """
                UPDATE ai_conversations
                SET explanation_mode = ?, language = ?, updated_at = datetime('now')
                WHERE id = ?
                """,
                (payload.explanation_mode, payload.language, conv_id),
            )

        history_rows = conn.execute(
            "SELECT role, content FROM ai_messages WHERE conversation_id = ? ORDER BY id DESC LIMIT 6",
            (conv_id,),
        ).fetchall()
        history = [{"role": r["role"], "content": r["content"]} for r in reversed(history_rows)]

        retrieved_chunks: list[dict[str, Any]] = []
        if material is not None and material["processing_status"] == "ready":
            retrieved_chunks = retrieval_service.retrieve_relevant_chunks(
                conn, student["id"], question, material_id=material_id, limit=5
            )
        elif material is None and payload.material_id is None and conv is None and topic:
            # Optionally pull matching chunks from student's ready vault only if explicitly matching
            pass

    try:
        ai_resp = await gemini_service.answer_tutor_question(
            question=question,
            topic=topic or subject,
            subject=subject,
            explanation_mode=payload.explanation_mode,
            language=payload.language,
            retrieved_chunks=retrieved_chunks,
            has_selected_material=material is not None,
            history=history,
            allow_offline_fallback=payload.allow_offline_fallback,
        )
    except AIServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.to_detail()) from exc

    with db.get_conn() as conn:
        conn.execute(
            """
            INSERT INTO ai_messages (
                conversation_id, student_id, role, content, explanation_mode, language,
                grounding_type, ai_source, generation_status
            )
            VALUES (?, ?, 'user', ?, ?, ?, 'user_query', 'user', 'completed')
            """,
            (conv_id, student["id"], question, payload.explanation_mode, payload.language),
        )
        conn.execute(
            """
            INSERT INTO ai_messages (
                conversation_id, student_id, role, content, explanation_mode, language,
                grounding_type, citations_json, follow_ups_json, ai_source, generation_status
            )
            VALUES (?, ?, 'assistant', ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                conv_id,
                student["id"],
                ai_resp["reply"],
                payload.explanation_mode,
                payload.language,
                ai_resp["grounding_type"],
                json.dumps(ai_resp["citations"]),
                json.dumps(ai_resp["follow_up_questions"]),
                ai_resp["source"],
                ai_resp["generation_status"],
            ),
        )
        conn.execute(
            "UPDATE ai_conversations SET updated_at = datetime('now') WHERE id = ?",
            (conv_id,),
        )
        db.record_learning_activity(
            conn,
            student["id"],
            "tutor",
            subject=subject,
            topic=topic or subject,
            duration_minutes=2,
        )

        conv_row = dict(
            conn.execute(
                """
                SELECT c.*, sm.title AS material_title
                FROM ai_conversations c
                LEFT JOIN study_materials sm ON sm.id = c.material_id
                WHERE c.id = ?
                """,
                (conv_id,),
            ).fetchone()
        )
        msgs = conn.execute(
            "SELECT * FROM ai_messages WHERE conversation_id = ? ORDER BY id ASC",
            (conv_id,),
        ).fetchall()

    return {
        "conversation": conv_row,
        "reply": ai_resp["reply"],
        "ai_source": ai_resp["source"],
        "is_ai_generated": ai_resp["is_ai_generated"],
        "grounding_type": ai_resp["grounding_type"],
        "citations": ai_resp["citations"],
        "follow_up_questions": ai_resp["follow_up_questions"],
        "messages": [_serialize_message(dict(m)) for m in msgs],
    }
