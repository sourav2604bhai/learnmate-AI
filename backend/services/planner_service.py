from datetime import date, datetime, timedelta, timezone
from typing import Any

from fastapi import HTTPException

from backend.services import gemini_service


def _parse_date(d: str) -> date:
    try:
        return datetime.strptime(d.strip(), "%Y-%m-%d").date()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid date format '{d}'. Expected YYYY-MM-DD.") from exc


def normalize_tasks_to_capacity(
    raw_tasks: list[dict[str, Any]],
    start_date: date,
    exam_date: date,
    daily_hours: float,
    preferred_session_minutes: int,
) -> list[dict[str, Any]]:
    """Ensure no day exceeds daily_hours * 60 minutes and all dates fall within [start_date, exam_date]."""
    daily_cap = max(30, int(round(daily_hours * 60)))
    total_days = max(1, (exam_date - start_date).days + 1)
    available_dates = [(start_date + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(total_days)]
    day_load: dict[str, int] = {d: 0 for d in available_dates}

    normalized: list[dict[str, Any]] = []
    for t in raw_tasks:
        dur = max(15, min(daily_cap, int(t.get("duration_minutes", preferred_session_minutes))))
        requested = str(t.get("scheduled_date", "")).strip()
        if requested not in day_load:
            requested = available_dates[0]

        chosen_date = None
        if day_load[requested] + dur <= daily_cap:
            chosen_date = requested
        else:
            # Find earliest date with enough remaining capacity
            for d in available_dates:
                if day_load[d] + dur <= daily_cap:
                    chosen_date = d
                    break
            if chosen_date is None:
                # Try fitting a trimmed session (at least 15 mins) on the least-loaded day
                least_day = min(available_dates, key=lambda d: day_load[d])
                remaining = daily_cap - day_load[least_day]
                if remaining >= 15:
                    dur = remaining
                    chosen_date = least_day

        if chosen_date is None:
            # All days completely full up to daily_cap; stop adding impossible tasks
            continue

        day_load[chosen_date] += dur
        priority = str(t.get("priority", "medium")).lower()
        if priority not in {"high", "medium", "low"}:
            priority = "medium"
        difficulty = str(t.get("difficulty", "medium")).lower()
        if difficulty not in {"easy", "medium", "hard"}:
            difficulty = "medium"

        normalized.append(
            {
                "subject": str(t.get("subject", "General")).strip()[:120],
                "topic": str(t.get("topic", "Revision")).strip()[:160],
                "scheduled_date": chosen_date,
                "duration_minutes": dur,
                "priority": priority,
                "difficulty": difficulty,
                "suggested_activity": str(t.get("suggested_activity", "Review notes and solve practice questions.")).strip()[:400],
            }
        )

    return normalized


def build_offline_schedule(
    topics: list[dict[str, Any]],
    start_date: date,
    exam_date: date,
    daily_hours: float,
    preferred_session_minutes: int,
) -> list[dict[str, Any]]:
    pending_items: list[dict[str, Any]] = []
    for subj_block in topics:
        subject = subj_block["subject"].strip()
        difficulty = subj_block.get("difficulty", "medium")
        completed_set = {c.strip().lower() for c in subj_block.get("completed_chapters", [])}
        prio = "high" if difficulty == "hard" else ("medium" if difficulty == "medium" else "low")
        for ch in subj_block.get("chapters", []):
            ch_clean = ch.strip()
            if not ch_clean or ch_clean.lower() in completed_set:
                continue
            pending_items.append(
                {
                    "subject": subject,
                    "topic": ch_clean,
                    "scheduled_date": start_date.strftime("%Y-%m-%d"),
                    "duration_minutes": preferred_session_minutes,
                    "priority": prio,
                    "difficulty": difficulty,
                    "suggested_activity": f"[Offline Schedule] Review notes and complete practice questions for {ch_clean}.",
                }
            )
    return normalize_tasks_to_capacity(
        pending_items, start_date, exam_date, daily_hours, preferred_session_minutes
    )


async def generate_personalized_revision_plan(
    *,
    exam_date_str: str,
    daily_hours: float,
    preferred_session_minutes: int,
    topics: list[dict[str, Any]],
    language: str = "en",
    allow_offline_fallback: bool = False,
) -> dict[str, Any]:
    today = datetime.now(timezone.utc).date()
    exam_dt = _parse_date(exam_date_str)
    if exam_dt < today:
        raise HTTPException(status_code=400, detail="Examination date cannot be in the past.")

    # Check if there are any uncompleted chapters
    remaining_chapters = 0
    for item in topics:
        completed_set = {c.strip().lower() for c in item.get("completed_chapters", [])}
        remaining_chapters += sum(
            1 for ch in item.get("chapters", []) if ch.strip() and ch.strip().lower() not in completed_set
        )
    if remaining_chapters == 0:
        raise HTTPException(status_code=400, detail="All listed chapters are already marked completed.")

    ai_res = await gemini_service.generate_revision_schedule(
        exam_date=exam_dt.strftime("%Y-%m-%d"),
        today_date=today.strftime("%Y-%m-%d"),
        daily_hours=daily_hours,
        preferred_session_minutes=preferred_session_minutes,
        topics=topics,
        language=language,
        allow_offline_fallback=allow_offline_fallback,
    )

    if ai_res["source"] == "local_offline_fallback":
        tasks = build_offline_schedule(
            topics, today, exam_dt, daily_hours, preferred_session_minutes
        )
    else:
        tasks = normalize_tasks_to_capacity(
            ai_res["tasks"], today, exam_dt, daily_hours, preferred_session_minutes
        )

    if not tasks:
        raise HTTPException(
            status_code=400,
            detail="Could not fit any revision sessions within the selected exam window and daily hours.",
        )

    return {
        "source": ai_res["source"],
        "generation_status": ai_res["generation_status"],
        "is_ai_generated": ai_res["is_ai_generated"],
        "tasks": tasks,
    }
