from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query

from backend import db
from backend.deps import rate_limit_ai, require_current_student
from backend.services import gemini_service
from backend.services.gemini_service import AIServiceError

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/overview")
def analytics_overview(student: dict[str, Any] = Depends(require_current_student)):
    with db.get_conn() as conn:
        overview = db.get_analytics_overview(conn, student["id"])
    return overview


@router.post("/recommendations")
async def ai_study_recommendations(
    language: str = Query(default="en", min_length=2, max_length=12),
    student: dict[str, Any] = Depends(rate_limit_ai),
):
    with db.get_conn() as conn:
        overview = db.get_analytics_overview(conn, student["id"])
    snapshot = {
        "lesson_progress_pct": overview["progress"]["lesson_progress_pct"],
        "avg_quiz_score_pct": overview["progress"]["avg_quiz_score_pct"],
        "total_quizzes": overview["progress"]["total_quizzes"],
        "streak_days": overview["progress"]["streak_days"],
        "weak_topics": overview["weak_topics"],
        "strong_topics": overview["strong_topics"],
        "revision_completion_pct": overview["revision_completion_pct"],
        "flashcards_due": overview["flashcard_stats"]["due"],
    }
    try:
        result = await gemini_service.generate_learning_recommendations(snapshot, language=language)
    except AIServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.to_detail()) from exc
    return result
