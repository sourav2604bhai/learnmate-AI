import json
from datetime import datetime, timedelta, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from backend import db
from backend.deps import rate_limit_ai, require_current_student
from backend.schemas.models import RevisionPlanGenerateRequest, RevisionTaskUpdateRequest
from backend.services import planner_service
from backend.services.gemini_service import AIServiceError

router = APIRouter(prefix="/api/planner", tags=["planner"])


@router.get("/revision-plans")
def list_revision_plans(student: dict[str, Any] = Depends(require_current_student)):
    with db.get_conn() as conn:
        plans = [
            dict(r)
            for r in conn.execute(
                "SELECT * FROM revision_plans WHERE student_id = ? ORDER BY id DESC",
                (student["id"],),
            ).fetchall()
        ]
        for p in plans:
            try:
                p["subjects"] = json.loads(p.pop("subjects_json", "[]") or "[]")
            except json.JSONDecodeError:
                p["subjects"] = []
            p["tasks"] = [
                dict(t)
                for t in conn.execute(
                    """
                    SELECT * FROM revision_tasks
                    WHERE revision_plan_id = ? AND student_id = ?
                    ORDER BY scheduled_date ASC, CASE priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END, id ASC
                    """,
                    (p["id"], student["id"]),
                ).fetchall()
            ]
        all_tasks = [
            dict(t)
            for t in conn.execute(
                """
                SELECT * FROM revision_tasks
                WHERE student_id = ?
                ORDER BY completed ASC, scheduled_date ASC, id ASC
                """,
                (student["id"],),
            ).fetchall()
        ]
    return {"revision_plans": plans, "revision_tasks": all_tasks}


@router.post("/revision-plans/generate")
async def generate_revision_plan(
    payload: RevisionPlanGenerateRequest,
    student: dict[str, Any] = Depends(rate_limit_ai),
):
    topics_dicts = [t.model_dump() for t in payload.topics]
    try:
        generated = await planner_service.generate_personalized_revision_plan(
            exam_date_str=payload.exam_date,
            daily_hours=payload.daily_hours,
            preferred_session_minutes=payload.preferred_session_minutes,
            topics=topics_dicts,
            language=payload.language,
            allow_offline_fallback=payload.allow_offline_fallback,
        )
    except AIServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.to_detail()) from exc

    with db.get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO revision_plans (
                student_id, title, exam_date, daily_hours, preferred_session_minutes,
                subjects_json, ai_source, generation_status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                student["id"],
                payload.title.strip(),
                payload.exam_date.strip(),
                payload.daily_hours,
                payload.preferred_session_minutes,
                json.dumps(topics_dicts),
                generated["source"],
                generated["generation_status"],
            ),
        )
        plan_id = cur.lastrowid

        for task in generated["tasks"]:
            conn.execute(
                """
                INSERT INTO revision_tasks (
                    revision_plan_id, student_id, subject, topic, scheduled_date,
                    duration_minutes, priority, difficulty, suggested_activity
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    plan_id,
                    student["id"],
                    task["subject"],
                    task["topic"],
                    task["scheduled_date"],
                    task["duration_minutes"],
                    task["priority"],
                    task["difficulty"],
                    task["suggested_activity"],
                ),
            )

        plan = dict(conn.execute("SELECT * FROM revision_plans WHERE id = ?", (plan_id,)).fetchone())
        plan["subjects"] = json.loads(plan.pop("subjects_json", "[]") or "[]")
        plan["tasks"] = [
            dict(t)
            for t in conn.execute(
                "SELECT * FROM revision_tasks WHERE revision_plan_id = ? ORDER BY scheduled_date ASC, id ASC",
                (plan_id,),
            ).fetchall()
        ]
    return {
        "revision_plan": plan,
        "ai_source": generated["source"],
        "is_ai_generated": generated["is_ai_generated"],
    }


@router.patch("/revision-tasks/{task_id}")
def update_revision_task(
    task_id: int,
    payload: RevisionTaskUpdateRequest,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        row = conn.execute(
            "SELECT * FROM revision_tasks WHERE id = ? AND student_id = ?",
            (task_id, student["id"]),
        ).fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="Revision task not found.")

        new_completed = (1 if payload.completed else 0) if payload.completed is not None else row["completed"]
        new_date = payload.scheduled_date.strip() if payload.scheduled_date else row["scheduled_date"]
        new_dur = payload.duration_minutes if payload.duration_minutes is not None else row["duration_minutes"]
        new_prio = payload.priority if payload.priority else row["priority"]

        conn.execute(
            """
            UPDATE revision_tasks
            SET completed = ?,
                completed_at = CASE
                    WHEN ? = 1 AND completed = 0 THEN datetime('now')
                    WHEN ? = 0 THEN NULL
                    ELSE completed_at
                END,
                scheduled_date = ?,
                duration_minutes = ?,
                priority = ?,
                updated_at = datetime('now')
            WHERE id = ? AND student_id = ?
            """,
            (new_completed, new_completed, new_completed, new_date, new_dur, new_prio, task_id, student["id"]),
        )
        xp_awarded = False
        if payload.completed is True:
            xp_awarded = db.award_xp(
                conn,
                student["id"],
                "planner",
                points=15,
                xp=15,
                reference_key=f"rev-task-{task_id}",
            )
            db.record_learning_activity(
                conn,
                student["id"],
                "revision_task",
                subject=row["subject"],
                topic=row["topic"],
                duration_minutes=new_dur,
            )
        updated = dict(conn.execute("SELECT * FROM revision_tasks WHERE id = ?", (task_id,)).fetchone())
    return {"task": updated, "xp_awarded": xp_awarded}


@router.post("/revision-plans/{plan_id}/reschedule")
def reschedule_incomplete_tasks(
    plan_id: int,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        plan = conn.execute(
            "SELECT * FROM revision_plans WHERE id = ? AND student_id = ?",
            (plan_id, student["id"]),
        ).fetchone()
        if not plan:
            raise HTTPException(status_code=404, detail="Revision plan not found.")

        today = datetime.now(timezone.utc).date()
        exam_dt = datetime.strptime(plan["exam_date"], "%Y-%m-%d").date()
        if exam_dt < today:
            exam_dt = today + timedelta(days=7)

        daily_cap = max(30, int(round(float(plan["daily_hours"]) * 60)))
        total_days = max(1, (exam_dt - today).days + 1)
        avail_dates = [(today + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(total_days)]

        # Count already-scheduled future incomplete load (excluding overdue tasks we're rescheduling)
        today_str = today.strftime("%Y-%m-%d")
        overdue = conn.execute(
            """
            SELECT * FROM revision_tasks
            WHERE revision_plan_id = ? AND student_id = ? AND completed = 0 AND scheduled_date < ?
            ORDER BY scheduled_date ASC, CASE priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END
            """,
            (plan_id, student["id"], today_str),
        ).fetchall()

        if not overdue:
            return {"rescheduled_count": 0, "message": "No overdue incomplete tasks to reschedule."}

        existing_future = conn.execute(
            """
            SELECT scheduled_date, COALESCE(SUM(duration_minutes), 0) AS used
            FROM revision_tasks
            WHERE revision_plan_id = ? AND student_id = ? AND completed = 0 AND scheduled_date >= ?
            GROUP BY scheduled_date
            """,
            (plan_id, student["id"], today_str),
        ).fetchall()
        day_load = {d: 0 for d in avail_dates}
        for r in existing_future:
            if r["scheduled_date"] in day_load:
                day_load[r["scheduled_date"]] = r["used"]

        moved = 0
        for t in overdue:
            dur = int(t["duration_minutes"])
            target_date = next((d for d in avail_dates if day_load[d] + dur <= daily_cap), None)
            if target_date is None:
                target_date = min(avail_dates, key=lambda d: day_load[d])
            day_load[target_date] += dur
            conn.execute(
                "UPDATE revision_tasks SET scheduled_date = ?, updated_at = datetime('now') WHERE id = ?",
                (target_date, t["id"]),
            )
            moved += 1

    return {"rescheduled_count": moved}


@router.delete("/revision-plans/{plan_id}")
def delete_revision_plan(
    plan_id: int,
    student: dict[str, Any] = Depends(require_current_student),
):
    with db.get_conn() as conn:
        cur = conn.execute(
            "DELETE FROM revision_plans WHERE id = ? AND student_id = ?",
            (plan_id, student["id"]),
        )
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="Revision plan not found.")
    return {"deleted": True}
