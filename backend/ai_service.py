from typing import Any

from backend.services.gemini_service import (
    AIServiceError,
    answer_tutor_question,
    generate_learning_plan as _generate_learning_plan,
    generate_quiz_questions,
    get_ai_status,
)


async def generate_learning_plan(
    topic: str,
    level: str,
    goal: str,
    allow_offline_fallback: bool = False,
) -> dict[str, Any]:
    return await _generate_learning_plan(
        topic=topic,
        level=level,
        goal=goal,
        allow_offline_fallback=allow_offline_fallback,
    )


async def generate_quiz(
    topic_tag: str,
    level: str = "Beginner",
    count: int = 3,
    allow_offline_fallback: bool = False,
) -> dict[str, Any]:
    return await generate_quiz_questions(
        topic_tag=topic_tag,
        level=level,
        count=count,
        question_type="mcq",
        allow_offline_fallback=allow_offline_fallback,
    )


async def generate_tutor_reply(
    topic: str,
    level: str,
    module_title: str,
    question: str,
    allow_offline_fallback: bool = False,
) -> dict[str, Any]:
    return await answer_tutor_question(
        question=question,
        topic=topic,
        level=level,
        module_title=module_title,
        explanation_mode="simple",
        language="en",
        allow_offline_fallback=allow_offline_fallback,
    )


__all__ = [
    "AIServiceError",
    "get_ai_status",
    "generate_learning_plan",
    "generate_quiz",
    "generate_tutor_reply",
]
