from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from backend import db
from backend.deps import rate_limit_ai, require_current_student
from backend.schemas.models import FlashcardCreateRequest, FlashcardGenerateRequest, FlashcardReviewRequest
from backend.services import document_service, gemini_service, retrieval_service
from backend.services.gemini_service import AIServiceError

router = APIRouter(prefix="/api/flashcards", tags=["flashcards"])


@router.get("")
def list_flashcards(
    due_only: bool = Query(default=False),
    subject: str = Query(default="", max_length=120),
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        sql = """
            SELECT f.*, sm.title AS material_title
            FROM flashcards f
            LEFT JOIN study_materials sm ON sm.id = f.material_id
            WHERE f.student_id = ?
        """
        params: list[Any] = [student["id"]]
        if due_only:
            sql += " AND datetime(f.next_review_at) <= datetime('now')"
        if subject.strip():
            sql += " AND lower(f.subject) = lower(?)"
            params.append(subject.strip())
        sql += " ORDER BY datetime(f.next_review_at) ASC, f.id DESC"
        cards = [dict(r) for r in conn.execute(sql, params).fetchall()]

        due_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM flashcards WHERE student_id = ? AND datetime(next_review_at) <= datetime('now')",
            (student["id"],),
        ).fetchone()["cnt"]
    return {"flashcards": cards, "due_count": due_count}


@router.post("")
def create_flashcard(
    payload: FlashcardCreateRequest,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        if payload.material_id is not None:
            mat = document_service.get_material_detail(conn, student["id"], payload.material_id)
            if not mat:
                raise HTTPException(status_code=404, detail="Study material not found.")
        cur = conn.execute(
            """
            INSERT INTO flashcards (student_id, material_id, subject, topic, front, back, hint, ai_source)
            VALUES (?, ?, ?, ?, ?, ?, ?, 'manual')
            """,
            (
                student["id"],
                payload.material_id,
                payload.subject.strip(),
                payload.topic.strip(),
                payload.front.strip(),
                payload.back.strip(),
                payload.hint.strip(),
            ),
        )
        card = dict(conn.execute("SELECT * FROM flashcards WHERE id = ?", (cur.lastrowid,)).fetchone())
    return {"flashcard": card}


@router.post("/generate")
async def generate_flashcards_endpoint(
    payload: FlashcardGenerateRequest,
    student: dict[str, Any] = Depends(rate_limit_ai),
):
    if not payload.topic.strip() and payload.material_id is None:
        raise HTTPException(
            status_code=400,
            detail="Provide a topic or select a study material to generate flashcards.",
        )

    chunks: list[dict[str, Any]] = []
    subject = payload.subject.strip() or "General"
    topic = payload.topic.strip()
    with db.get_conn() as conn:
        if payload.material_id is not None:
            mat = document_service.get_material_detail(conn, student["id"], payload.material_id)
            if not mat:
                raise HTTPException(status_code=404, detail="Study material not found.")
            if mat["processing_status"] != "ready":
                raise HTTPException(
                    status_code=400,
                    detail=mat["processing_error"] or "Selected document has no extractable text.",
                )
            subject = subject if payload.subject.strip() != "General" else (mat["subject"] or "General")
            topic = topic or mat["topic"] or mat["title"]
            chunks = retrieval_service.retrieve_relevant_chunks(
                conn, student["id"], topic, material_id=payload.material_id, limit=8
            )
            if not chunks:
                chunks = document_service.get_material_chunks(conn, student["id"], payload.material_id)[:8]

    try:
        generated = await gemini_service.generate_flashcards(
            subject=subject,
            topic=topic or subject,
            count=payload.count,
            language=payload.language,
            chunks=chunks,
            allow_offline_fallback=payload.allow_offline_fallback,
        )
    except AIServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.to_detail()) from exc

    created_cards = []
    with db.get_conn() as conn:
        for card in generated["flashcards"]:
            cur = conn.execute(
                """
                INSERT INTO flashcards (
                    student_id, material_id, subject, topic, front, back, hint, ai_source
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    student["id"],
                    payload.material_id,
                    subject,
                    card.get("topic") or topic or subject,
                    card["front"].strip(),
                    card["back"].strip(),
                    card.get("hint", "").strip(),
                    generated["source"],
                ),
            )
            created_cards.append(
                dict(conn.execute("SELECT * FROM flashcards WHERE id = ?", (cur.lastrowid,)).fetchone())
            )
    return {
        "flashcards": created_cards,
        "ai_source": generated["source"],
        "is_ai_generated": generated["is_ai_generated"],
    }


@router.post("/{card_id}/review")
def review_flashcard(
    card_id: int,
    payload: FlashcardReviewRequest,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        card = conn.execute(
            "SELECT * FROM flashcards WHERE id = ? AND student_id = ?",
            (card_id, student["id"]),
        ).fetchone()
        if not card:
            raise HTTPException(status_code=404, detail="Flashcard not found.")

        prev_interval = int(card["interval_days"])
        ease = float(card["ease_factor"])
        reps = int(card["repetitions"])

        if payload.rating == "hard":
            new_reps = 0
            new_interval = 1
            new_ease = max(1.3, round(ease - 0.2, 2))
        elif payload.rating == "medium":
            new_reps = reps + 1
            new_interval = 1 if reps == 0 else (3 if reps == 1 else max(2, round(prev_interval * ease * 0.85)))
            new_ease = ease
        else:  # easy
            new_reps = reps + 1
            new_interval = 2 if reps == 0 else (6 if reps == 1 else max(4, round(prev_interval * ease * 1.25)))
            new_ease = min(3.0, round(ease + 0.15, 2))

        next_review = (datetime.now(timezone.utc) + timedelta(days=new_interval)).strftime("%Y-%m-%d %H:%M:%S")
        conn.execute(
            """
            UPDATE flashcards
            SET ease_factor = ?, interval_days = ?, repetitions = ?,
                next_review_at = ?, last_reviewed_at = datetime('now'), updated_at = datetime('now')
            WHERE id = ? AND student_id = ?
            """,
            (new_ease, new_interval, new_reps, next_review, card_id, student["id"]),
        )
        conn.execute(
            """
            INSERT INTO flashcard_reviews (flashcard_id, student_id, rating, previous_interval, new_interval)
            VALUES (?, ?, ?, ?, ?)
            """,
            (card_id, student["id"], payload.rating, prev_interval, new_interval),
        )
        db.award_xp(
            conn,
            student["id"],
            "flashcard",
            points=5,
            xp=5,
            reference_key=f"fc-{card_id}-{datetime.now(timezone.utc).strftime('%Y%m%d%H')}",
        )
        db.record_learning_activity(
            conn,
            student["id"],
            "flashcard_review",
            subject=card["subject"],
            topic=card["topic"],
            duration_minutes=1,
        )
        updated = dict(conn.execute("SELECT * FROM flashcards WHERE id = ?", (card_id,)).fetchone())
    return {"flashcard": updated}


@router.delete("/{card_id}")
def delete_flashcard(
    card_id: int,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        cur = conn.execute(
            "DELETE FROM flashcards WHERE id = ? AND student_id = ?",
            (card_id, student["id"]),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Flashcard not found.")
    return {"deleted": True}
