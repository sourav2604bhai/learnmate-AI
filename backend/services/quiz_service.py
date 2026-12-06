import json
import sqlite3
from typing import Any

from fastapi import HTTPException

from backend import db
from backend.services import document_service, gemini_service, retrieval_service


async def create_and_store_quiz(
    conn: sqlite3.Connection,
    *,
    student_id: int,
    topic_tag: str,
    level: str,
    count: int,
    question_type: str = "mcq",
    mode: str = "practice",
    time_limit_seconds: int = 0,
    material_id: int | None = None,
    plan_id: int | None = None,
    module_id: int | None = None,
    language: str = "en",
    allow_offline_fallback: bool = False,
) -> dict[str, Any]:
    chunks: list[dict[str, Any]] = []
    resolved_topic = topic_tag.strip()

    if material_id is not None:
        mat = document_service.get_material_detail(conn, student_id, material_id)
        if not mat:
            raise HTTPException(status_code=404, detail="Study material not found.")
        if mat["processing_status"] != "ready":
            raise HTTPException(
                status_code=400,
                detail=mat["processing_error"] or "Selected document has no extractable text for quiz generation.",
            )
        if not resolved_topic:
            resolved_topic = mat["topic"] or mat["title"]
        chunks = retrieval_service.retrieve_relevant_chunks(
            conn, student_id, resolved_topic, material_id=material_id, limit=8
        )
        if not chunks:
            chunks = document_service.get_material_chunks(conn, student_id, material_id)[:8]

    if not resolved_topic:
        resolved_topic = "General Studies"

    generated = await gemini_service.generate_quiz_questions(
        topic_tag=resolved_topic,
        level=level,
        count=count,
        question_type=question_type,
        language=language,
        chunks=chunks,
        allow_offline_fallback=allow_offline_fallback,
    )

    cur = conn.execute(
        """
        INSERT INTO generated_quizzes (
            student_id, material_id, plan_id, module_id, topic_tag,
            difficulty, question_type, mode, time_limit_seconds, ai_source, generation_status
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            student_id,
            material_id,
            plan_id,
            module_id,
            resolved_topic,
            level,
            question_type,
            mode,
            time_limit_seconds,
            generated["source"],
            generated["generation_status"],
        ),
    )
    quiz_id = cur.lastrowid

    for idx, q in enumerate(generated["questions"]):
        conn.execute(
            """
            INSERT INTO generated_questions (
                quiz_id, question_index, question_type, question_text, options_json,
                correct_index, expected_answer, key_points_json, explanation, source_reference
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                quiz_id,
                idx,
                q["question_type"],
                q["question"],
                json.dumps(q.get("options", [])),
                q.get("correct_index"),
                q.get("expected_answer", ""),
                json.dumps(q.get("key_points", [])),
                q.get("explanation", ""),
                q.get("source_reference", ""),
            ),
        )

    return {
        "quiz_id": quiz_id,
        "topic_tag": resolved_topic,
        "level": level,
        "question_type": question_type,
        "mode": mode,
        "time_limit_seconds": time_limit_seconds,
        "ai_source": generated["source"],
        "is_ai_generated": generated["is_ai_generated"],
        "questions": generated["questions"],
    }


def sanitize_quiz_for_client(quiz_payload: dict[str, Any], include_answer_key: bool = False) -> dict[str, Any]:
    client_questions = []
    for idx, q in enumerate(quiz_payload["questions"]):
        item = {
            "index": idx,
            "question_type": q.get("question_type", "mcq"),
            "question": q["question"],
            "options": q.get("options", []),
            "source_reference": q.get("source_reference", ""),
        }
        if include_answer_key:
            item["correct_index"] = q.get("correct_index")
            item["explanation"] = q.get("explanation", "")
        client_questions.append(item)
    return {**quiz_payload, "questions": client_questions}


async def grade_stored_quiz(
    conn: sqlite3.Connection,
    *,
    student_id: int,
    quiz_id: int,
    answers: list[dict[str, Any]],
    duration_seconds: int = 0,
    challenged_friend_id: int | None = None,
    language: str = "en",
) -> dict[str, Any]:
    quiz = conn.execute(
        "SELECT * FROM generated_quizzes WHERE id = ? AND student_id = ?",
        (quiz_id, student_id),
    ).fetchone()
    if not quiz:
        raise HTTPException(status_code=404, detail="Generated quiz not found.")

    q_rows = conn.execute(
        "SELECT * FROM generated_questions WHERE quiz_id = ? ORDER BY question_index ASC",
        (quiz_id,),
    ).fetchall()
    if not q_rows:
        raise HTTPException(status_code=400, detail="Quiz has no questions.")

    ans_by_idx = {int(a["question_index"]): a for a in answers}
    total = len(q_rows)
    earned_fraction = 0.0
    correct_count = 0
    results = []
    stored_questions = []
    stored_answers = []

    for q in q_rows:
        idx = q["question_index"]
        qtype = q["question_type"]
        options = json.loads(q["options_json"] or "[]")
        key_points = json.loads(q["key_points_json"] or "[]")
        ans = ans_by_idx.get(idx, {})

        if qtype == "mcq":
            selected = ans.get("selected_index")
            is_correct = selected is not None and int(selected) == q["correct_index"]
            if is_correct:
                earned_fraction += 1.0
                correct_count += 1
            results.append(
                {
                    "question_index": idx,
                    "question_type": "mcq",
                    "question": q["question_text"],
                    "options": options,
                    "selected_index": selected,
                    "correct_index": q["correct_index"],
                    "is_correct": is_correct,
                    "score_fraction": 1.0 if is_correct else 0.0,
                    "explanation": q["explanation"],
                    "source_reference": q["source_reference"],
                }
            )
            stored_answers.append({"question_index": idx, "selected_index": selected})
        else:
            text_ans = str(ans.get("text_answer", "")).strip()
            graded = await gemini_service.grade_text_answer(
                question=q["question_text"],
                expected_answer=q["expected_answer"],
                key_points=key_points,
                student_answer=text_ans,
                language=language,
            )
            frac = float(graded["score_fraction"])
            is_correct = bool(graded["is_correct"])
            earned_fraction += frac
            if is_correct:
                correct_count += 1
            results.append(
                {
                    "question_index": idx,
                    "question_type": qtype,
                    "question": q["question_text"],
                    "student_answer": text_ans,
                    "expected_answer": q["expected_answer"],
                    "is_correct": is_correct,
                    "score_fraction": frac,
                    "explanation": graded["feedback"],
                    "source_reference": q["source_reference"],
                }
            )
            stored_answers.append({"question_index": idx, "text_answer": text_ans})

        stored_questions.append(
            {
                "question_type": qtype,
                "question": q["question_text"],
                "options": options,
                "correct_index": q["correct_index"],
                "expected_answer": q["expected_answer"],
                "explanation": q["explanation"],
            }
        )

    accuracy = round((earned_fraction / total) * 100, 1) if total else 0.0
    score_int = int(round(earned_fraction))
    is_arena = quiz["mode"] == "arena"

    if is_arena:
        points_earned = score_int * 20 + (15 if accuracy >= 80 else 0)
        xp_earned = score_int * 25 + (25 if accuracy >= 80 else 0)
        source_type = "arena"
    else:
        points_earned = score_int * 10 + (5 if accuracy >= 80 else 0)
        xp_earned = score_int * 15 + (10 if accuracy >= 80 else 0)
        source_type = "quiz"

    challenged_friend = None
    if challenged_friend_id is not None:
        if not db.are_friends(conn, student_id, challenged_friend_id):
            raise HTTPException(status_code=400, detail="You can only challenge accepted friends.")
        friend_row = conn.execute(
            """
            SELECT s.id, s.username, s.display_name,
                   COALESCE((SELECT SUM(xp) FROM xp_events WHERE student_id = s.id), 0) AS total_xp
            FROM students s WHERE s.id = ?
            """,
            (challenged_friend_id,),
        ).fetchone()
        if friend_row:
            challenged_friend = dict(friend_row)

    cur = conn.execute(
        """
        INSERT INTO quiz_attempts (
            student_id, plan_id, module_id, topic_tag, mode,
            questions_json, answers_json, score, total, points_earned, xp_earned,
            ai_source, generated_quiz_id, duration_seconds
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            student_id,
            quiz["plan_id"],
            quiz["module_id"],
            quiz["topic_tag"],
            quiz["mode"],
            json.dumps(stored_questions),
            json.dumps(stored_answers),
            score_int,
            total,
            points_earned,
            xp_earned,
            quiz["ai_source"],
            quiz_id,
            duration_seconds,
        ),
    )
    attempt_id = cur.lastrowid
    conn.execute("UPDATE generated_quizzes SET submitted = 1 WHERE id = ?", (quiz_id,))

    if points_earned > 0 or xp_earned > 0:
        db.award_xp(
            conn,
            student_id,
            source_type,
            points=points_earned,
            xp=xp_earned,
            reference_key=f"{source_type}-{attempt_id}",
        )

    db.record_learning_activity(
        conn,
        student_id,
        "quiz",
        topic=quiz["topic_tag"],
        duration_minutes=max(1, duration_seconds // 60) if duration_seconds else 3,
        score_pct=accuracy,
    )

    practice_task_completed = False
    planner_xp_earned = 0
    if not is_arena and accuracy >= 70:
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
            (student_id, quiz["topic_tag"].strip()),
        ).fetchone()
        if weak_task:
            updated = conn.execute(
                """
                UPDATE study_tasks SET completed = 1, completed_at = datetime('now')
                WHERE id = ? AND student_id = ? AND completed = 0
                """,
                (weak_task["id"], student_id),
            )
            if updated.rowcount == 1:
                practice_task_completed = True
                if db.award_xp(
                    conn,
                    student_id,
                    "planner",
                    points=15,
                    xp=15,
                    reference_key=f"task-{weak_task['id']}",
                ):
                    planner_xp_earned = 15

    analysis = db.get_weak_and_strong_topics(conn, student_id)
    return {
        "attempt_id": attempt_id,
        "quiz_id": quiz_id,
        "score": score_int,
        "correct_count": correct_count,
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
        "ai_source": quiz["ai_source"],
    }
