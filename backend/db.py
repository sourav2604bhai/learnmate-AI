import hashlib
import json
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import bcrypt

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "learnmate.db"


def get_db_path() -> Path:
    env_path = os.getenv("LEARNMATE_DB_PATH")
    return Path(env_path) if env_path else DEFAULT_DB_PATH


@contextmanager
def get_conn():
    conn = sqlite3.connect(get_db_path(), timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 10000")
    try:
        yield conn
        conn.commit()
    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise
    finally:
        conn.close()


def _utc_iso(days_ago: int = 0) -> str:
    dt = datetime.now(timezone.utc) - timedelta(days=days_ago)
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(password: str, password_hash: str | None) -> bool:
    if not password_hash:
        return False
    try:
        return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))
    except ValueError:
        return False


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def sanitize_student(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    data = dict(row)
    data.pop("password_hash", None)
    admin_env = {
        item.strip().lower()
        for item in os.getenv("LEARNMATE_ADMIN_USERS", "").split(",")
        if item.strip()
    }
    uname = str(data.get("username") or "").lower()
    email = str(data.get("email") or "").lower()
    data["is_admin"] = bool(data.get("is_admin")) or uname in admin_env or (bool(email) and email in admin_env)
    return data


def _migrate_students_table(conn: sqlite3.Connection) -> None:
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(students)").fetchall()}
    if "email" not in cols:
        conn.execute("ALTER TABLE students ADD COLUMN email TEXT")
    if "password_hash" not in cols:
        conn.execute("ALTER TABLE students ADD COLUMN password_hash TEXT")
    if "is_registered" not in cols:
        conn.execute("ALTER TABLE students ADD COLUMN is_registered INTEGER NOT NULL DEFAULT 0")
    if "preferred_language" not in cols:
        conn.execute("ALTER TABLE students ADD COLUMN preferred_language TEXT NOT NULL DEFAULT 'en'")
    if "daily_study_goal_minutes" not in cols:
        conn.execute("ALTER TABLE students ADD COLUMN daily_study_goal_minutes INTEGER NOT NULL DEFAULT 60")
    if "is_admin" not in cols:
        conn.execute("ALTER TABLE students ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0")
        conn.execute("UPDATE students SET is_admin = 1 WHERE lower(username) = 'alex_learner'")

    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_students_username_lower ON students(lower(username))"
    )
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_students_email_lower ON students(lower(email)) WHERE email IS NOT NULL"
    )


def _migrate_v2_columns(conn: sqlite3.Connection) -> None:
    plan_cols = {r["name"] for r in conn.execute("PRAGMA table_info(learning_plans)").fetchall()}
    if "ai_source" not in plan_cols:
        conn.execute("ALTER TABLE learning_plans ADD COLUMN ai_source TEXT NOT NULL DEFAULT 'legacy'")
    if "generation_status" not in plan_cols:
        conn.execute("ALTER TABLE learning_plans ADD COLUMN generation_status TEXT NOT NULL DEFAULT 'completed'")

    qa_cols = {r["name"] for r in conn.execute("PRAGMA table_info(quiz_attempts)").fetchall()}
    if "ai_source" not in qa_cols:
        conn.execute("ALTER TABLE quiz_attempts ADD COLUMN ai_source TEXT NOT NULL DEFAULT 'legacy'")
    if "generated_quiz_id" not in qa_cols:
        conn.execute("ALTER TABLE quiz_attempts ADD COLUMN generated_quiz_id INTEGER")
    if "duration_seconds" not in qa_cols:
        conn.execute("ALTER TABLE quiz_attempts ADD COLUMN duration_seconds INTEGER NOT NULL DEFAULT 0")

    chat_cols = {r["name"] for r in conn.execute("PRAGMA table_info(chat_messages)").fetchall()}
    if "ai_source" not in chat_cols:
        conn.execute("ALTER TABLE chat_messages ADD COLUMN ai_source TEXT NOT NULL DEFAULT 'legacy'")


def _migrate_proctor_columns(conn: sqlite3.Connection) -> None:
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(proctor_sessions)").fetchall()}
    if "is_locked" not in cols:
        conn.execute("ALTER TABLE proctor_sessions ADD COLUMN is_locked INTEGER NOT NULL DEFAULT 0")
    if "lock_reason" not in cols:
        conn.execute("ALTER TABLE proctor_sessions ADD COLUMN lock_reason TEXT NOT NULL DEFAULT ''")
    if "locked_at" not in cols:
        conn.execute("ALTER TABLE proctor_sessions ADD COLUMN locked_at TEXT")
    if "unlocked_at" not in cols:
        conn.execute("ALTER TABLE proctor_sessions ADD COLUMN unlocked_at TEXT")
    if "lock_count" not in cols:
        conn.execute("ALTER TABLE proctor_sessions ADD COLUMN lock_count INTEGER NOT NULL DEFAULT 0")
    if "next_lock_threshold" not in cols:
        conn.execute("ALTER TABLE proctor_sessions ADD COLUMN next_lock_threshold INTEGER NOT NULL DEFAULT 15")
    if "remaining_seconds" not in cols:
        conn.execute("ALTER TABLE proctor_sessions ADD COLUMN remaining_seconds INTEGER NOT NULL DEFAULT 0")
    if "recovery_started_at" not in cols:
        conn.execute("ALTER TABLE proctor_sessions ADD COLUMN recovery_started_at TEXT")
    if "is_terminated" not in cols:
        conn.execute("ALTER TABLE proctor_sessions ADD COLUMN is_terminated INTEGER NOT NULL DEFAULT 0")
    if "terminated_at" not in cols:
        conn.execute("ALTER TABLE proctor_sessions ADD COLUMN terminated_at TEXT")
    if "terminated_by" not in cols:
        conn.execute("ALTER TABLE proctor_sessions ADD COLUMN terminated_by INTEGER")
    if "termination_reason" not in cols:
        conn.execute("ALTER TABLE proctor_sessions ADD COLUMN termination_reason TEXT NOT NULL DEFAULT ''")
    if "termination_type" not in cols:
        conn.execute("ALTER TABLE proctor_sessions ADD COLUMN termination_type TEXT NOT NULL DEFAULT ''")
    if "exam_room_id" not in cols:
        conn.execute("ALTER TABLE proctor_sessions ADD COLUMN exam_room_id INTEGER")
    if "exam_attempt_id" not in cols:
        conn.execute("ALTER TABLE proctor_sessions ADD COLUMN exam_attempt_id INTEGER")

    ev_cols = {r["name"] for r in conn.execute("PRAGMA table_info(proctor_events)").fetchall()}
    if "exam_room_id" not in ev_cols:
        conn.execute("ALTER TABLE proctor_events ADD COLUMN exam_room_id INTEGER")
    if "exam_attempt_id" not in ev_cols:
        conn.execute("ALTER TABLE proctor_events ADD COLUMN exam_attempt_id INTEGER")
    if "evidence_path" not in ev_cols:
        conn.execute("ALTER TABLE proctor_events ADD COLUMN evidence_path TEXT NOT NULL DEFAULT ''")


def _migrate_existing_accounts(conn: sqlite3.Connection) -> None:
    # Ensure demo peers are strictly marked non-registered and cannot be logged into
    conn.execute(
        """
        UPDATE students
        SET is_registered = 0, email = NULL, password_hash = NULL
        WHERE is_demo = 1
        """
    )
    # Preserve existing non-demo seeded learner account safely
    legacy_learner = conn.execute(
        """
        SELECT id, username, email, password_hash
        FROM students
        WHERE is_demo = 0 AND is_registered = 0 AND password_hash IS NULL
        ORDER BY id ASC
        LIMIT 1
        """
    ).fetchone()
    if legacy_learner:
        default_email = legacy_learner["email"] or f"{legacy_learner['username']}@learnmate.ai"
        conn.execute(
            """
            UPDATE students
            SET email = ?, password_hash = ?, is_registered = 1
            WHERE id = ?
            """,
            (default_email.lower(), hash_password("learnmate123"), legacy_learner["id"]),
        )


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS students (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                display_name TEXT NOT NULL,
                email TEXT,
                password_hash TEXT,
                is_current INTEGER NOT NULL DEFAULT 0,
                is_demo INTEGER NOT NULL DEFAULT 0,
                is_friend INTEGER NOT NULL DEFAULT 0,
                is_registered INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                token_hash TEXT UNIQUE NOT NULL,
                expires_at TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_sessions_student_id ON sessions(student_id);
            CREATE INDEX IF NOT EXISTS idx_sessions_expires_at ON sessions(expires_at);

            CREATE TABLE IF NOT EXISTS friend_requests (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                sender_id INTEGER NOT NULL,
                receiver_id INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'rejected', 'cancelled')),
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                responded_at TEXT,
                FOREIGN KEY (sender_id) REFERENCES students(id) ON DELETE CASCADE,
                FOREIGN KEY (receiver_id) REFERENCES students(id) ON DELETE CASCADE,
                CHECK (sender_id != receiver_id)
            );
            CREATE UNIQUE INDEX IF NOT EXISTS idx_friend_requests_pending_pair
                ON friend_requests(MIN(sender_id, receiver_id), MAX(sender_id, receiver_id))
                WHERE status = 'pending';
            CREATE INDEX IF NOT EXISTS idx_friend_requests_receiver_status ON friend_requests(receiver_id, status);
            CREATE INDEX IF NOT EXISTS idx_friend_requests_sender_status ON friend_requests(sender_id, status);

            CREATE TABLE IF NOT EXISTS friendships (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_one_id INTEGER NOT NULL,
                user_two_id INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (user_one_id) REFERENCES students(id) ON DELETE CASCADE,
                FOREIGN KEY (user_two_id) REFERENCES students(id) ON DELETE CASCADE,
                CHECK (user_one_id < user_two_id),
                UNIQUE (user_one_id, user_two_id)
            );
            CREATE INDEX IF NOT EXISTS idx_friendships_user_one ON friendships(user_one_id);
            CREATE INDEX IF NOT EXISTS idx_friendships_user_two ON friendships(user_two_id);

            CREATE TABLE IF NOT EXISTS learning_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                topic TEXT NOT NULL,
                level TEXT NOT NULL,
                goal TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS modules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plan_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                summary TEXT NOT NULL,
                content TEXT NOT NULL,
                topic_tag TEXT NOT NULL,
                order_index INTEGER NOT NULL,
                completed INTEGER NOT NULL DEFAULT 0,
                completed_at TEXT,
                FOREIGN KEY (plan_id) REFERENCES learning_plans(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS chat_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plan_id INTEGER NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (plan_id) REFERENCES learning_plans(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS quiz_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                plan_id INTEGER,
                module_id INTEGER,
                topic_tag TEXT NOT NULL,
                mode TEXT NOT NULL DEFAULT 'lesson_quiz',
                questions_json TEXT NOT NULL,
                answers_json TEXT NOT NULL,
                score INTEGER NOT NULL,
                total INTEGER NOT NULL,
                points_earned INTEGER NOT NULL DEFAULT 0,
                xp_earned INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS study_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                topic_tag TEXT NOT NULL DEFAULT '',
                deadline TEXT NOT NULL DEFAULT '',
                priority TEXT NOT NULL DEFAULT 'medium',
                completed INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                completed_at TEXT,
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS xp_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                source_type TEXT NOT NULL,
                points INTEGER NOT NULL,
                xp INTEGER NOT NULL,
                reference_key TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS arena_rooms (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room_code TEXT UNIQUE NOT NULL,
                host_student_id INTEGER NOT NULL,
                topic_tag TEXT NOT NULL,
                level TEXT NOT NULL DEFAULT 'Beginner',
                ai_source TEXT NOT NULL DEFAULT 'demo_fallback',
                questions_json TEXT NOT NULL,
                current_question_index INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'finished')),
                timer_seconds INTEGER NOT NULL DEFAULT 30,
                timer_paused INTEGER NOT NULL DEFAULT 0,
                question_started_at TEXT NOT NULL DEFAULT (datetime('now')),
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                finished_at TEXT,
                FOREIGN KEY (host_student_id) REFERENCES students(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_arena_rooms_code ON arena_rooms(room_code);

            CREATE TABLE IF NOT EXISTS arena_room_players (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room_id INTEGER NOT NULL,
                student_id INTEGER NOT NULL,
                score INTEGER NOT NULL DEFAULT 0,
                correct_count INTEGER NOT NULL DEFAULT 0,
                answered_count INTEGER NOT NULL DEFAULT 0,
                joined_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (room_id) REFERENCES arena_rooms(id) ON DELETE CASCADE,
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
                UNIQUE (room_id, student_id)
            );
            CREATE INDEX IF NOT EXISTS idx_arena_players_room ON arena_room_players(room_id);

            CREATE TABLE IF NOT EXISTS arena_room_answers (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room_id INTEGER NOT NULL,
                student_id INTEGER NOT NULL,
                question_index INTEGER NOT NULL,
                selected_index INTEGER NOT NULL,
                is_correct INTEGER NOT NULL,
                points_earned INTEGER NOT NULL DEFAULT 0,
                answered_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (room_id) REFERENCES arena_rooms(id) ON DELETE CASCADE,
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
                UNIQUE (room_id, student_id, question_index)
            );
            CREATE INDEX IF NOT EXISTS idx_arena_answers_room_q ON arena_room_answers(room_id, question_index);

            CREATE TABLE IF NOT EXISTS arena_invites (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room_id INTEGER NOT NULL,
                sender_id INTEGER NOT NULL,
                receiver_id INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'accepted', 'declined')),
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (room_id) REFERENCES arena_rooms(id) ON DELETE CASCADE,
                FOREIGN KEY (sender_id) REFERENCES students(id) ON DELETE CASCADE,
                FOREIGN KEY (receiver_id) REFERENCES students(id) ON DELETE CASCADE,
                UNIQUE (room_id, receiver_id)
            );
            CREATE INDEX IF NOT EXISTS idx_arena_invites_receiver ON arena_invites(receiver_id, status);

            CREATE TABLE IF NOT EXISTS study_materials (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                original_filename TEXT NOT NULL,
                storage_key TEXT NOT NULL UNIQUE,
                file_type TEXT NOT NULL CHECK (file_type IN ('pdf', 'txt')),
                mime_type TEXT NOT NULL DEFAULT '',
                file_size_bytes INTEGER NOT NULL,
                sha256_hash TEXT NOT NULL DEFAULT '',
                subject TEXT NOT NULL DEFAULT 'General',
                topic TEXT NOT NULL DEFAULT '',
                title TEXT NOT NULL,
                page_count INTEGER NOT NULL DEFAULT 1,
                word_count INTEGER NOT NULL DEFAULT 0,
                char_count INTEGER NOT NULL DEFAULT 0,
                processing_status TEXT NOT NULL DEFAULT 'ready'
                    CHECK (processing_status IN ('processing', 'ready', 'scanned_no_ocr', 'empty', 'failed')),
                processing_error TEXT NOT NULL DEFAULT '',
                extracted_text TEXT NOT NULL DEFAULT '',
                metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_study_materials_student ON study_materials(student_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_study_materials_subject ON study_materials(student_id, subject);

            CREATE TABLE IF NOT EXISTS document_chunks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                material_id INTEGER NOT NULL,
                student_id INTEGER NOT NULL,
                chunk_index INTEGER NOT NULL,
                page_number INTEGER NOT NULL DEFAULT 1,
                section_title TEXT NOT NULL DEFAULT '',
                content TEXT NOT NULL,
                token_estimate INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (material_id) REFERENCES study_materials(id) ON DELETE CASCADE,
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_document_chunks_material ON document_chunks(material_id, chunk_index);
            CREATE INDEX IF NOT EXISTS idx_document_chunks_student ON document_chunks(student_id, material_id);

            CREATE TABLE IF NOT EXISTS summaries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                material_id INTEGER,
                title TEXT NOT NULL,
                summary_type TEXT NOT NULL DEFAULT 'detailed'
                    CHECK (summary_type IN ('short', 'detailed', 'chapter_wise', 'exam_notes', 'full')),
                language TEXT NOT NULL DEFAULT 'en',
                short_summary TEXT NOT NULL DEFAULT '',
                detailed_summary TEXT NOT NULL DEFAULT '',
                chapter_summaries_json TEXT NOT NULL DEFAULT '[]',
                definitions_json TEXT NOT NULL DEFAULT '[]',
                key_points_json TEXT NOT NULL DEFAULT '[]',
                formulas_json TEXT NOT NULL DEFAULT '[]',
                exam_notes_json TEXT NOT NULL DEFAULT '[]',
                ai_source TEXT NOT NULL DEFAULT 'gemini',
                generation_status TEXT NOT NULL DEFAULT 'completed',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
                FOREIGN KEY (material_id) REFERENCES study_materials(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_summaries_student ON summaries(student_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_summaries_material ON summaries(material_id);

            CREATE TABLE IF NOT EXISTS ai_conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                material_id INTEGER,
                plan_id INTEGER,
                title TEXT NOT NULL,
                subject TEXT NOT NULL DEFAULT '',
                topic TEXT NOT NULL DEFAULT '',
                explanation_mode TEXT NOT NULL DEFAULT 'simple',
                language TEXT NOT NULL DEFAULT 'en',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
                FOREIGN KEY (material_id) REFERENCES study_materials(id) ON DELETE SET NULL,
                FOREIGN KEY (plan_id) REFERENCES learning_plans(id) ON DELETE SET NULL
            );
            CREATE INDEX IF NOT EXISTS idx_ai_conversations_student ON ai_conversations(student_id, updated_at DESC);

            CREATE TABLE IF NOT EXISTS ai_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id INTEGER NOT NULL,
                student_id INTEGER NOT NULL,
                role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
                content TEXT NOT NULL,
                explanation_mode TEXT NOT NULL DEFAULT 'simple',
                language TEXT NOT NULL DEFAULT 'en',
                grounding_type TEXT NOT NULL DEFAULT 'general',
                citations_json TEXT NOT NULL DEFAULT '[]',
                follow_ups_json TEXT NOT NULL DEFAULT '[]',
                ai_source TEXT NOT NULL DEFAULT 'gemini',
                generation_status TEXT NOT NULL DEFAULT 'completed',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (conversation_id) REFERENCES ai_conversations(id) ON DELETE CASCADE,
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_ai_messages_conv ON ai_messages(conversation_id, id ASC);

            CREATE TABLE IF NOT EXISTS generated_quizzes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                material_id INTEGER,
                plan_id INTEGER,
                module_id INTEGER,
                topic_tag TEXT NOT NULL,
                difficulty TEXT NOT NULL DEFAULT 'Beginner',
                question_type TEXT NOT NULL DEFAULT 'mcq',
                mode TEXT NOT NULL DEFAULT 'practice',
                time_limit_seconds INTEGER NOT NULL DEFAULT 0,
                ai_source TEXT NOT NULL DEFAULT 'gemini',
                generation_status TEXT NOT NULL DEFAULT 'completed',
                submitted INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
                FOREIGN KEY (material_id) REFERENCES study_materials(id) ON DELETE SET NULL,
                FOREIGN KEY (plan_id) REFERENCES learning_plans(id) ON DELETE SET NULL,
                FOREIGN KEY (module_id) REFERENCES modules(id) ON DELETE SET NULL
            );
            CREATE INDEX IF NOT EXISTS idx_generated_quizzes_student ON generated_quizzes(student_id, created_at DESC);

            CREATE TABLE IF NOT EXISTS generated_questions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                quiz_id INTEGER NOT NULL,
                question_index INTEGER NOT NULL,
                question_type TEXT NOT NULL DEFAULT 'mcq',
                question_text TEXT NOT NULL,
                options_json TEXT NOT NULL DEFAULT '[]',
                correct_index INTEGER,
                expected_answer TEXT NOT NULL DEFAULT '',
                key_points_json TEXT NOT NULL DEFAULT '[]',
                explanation TEXT NOT NULL DEFAULT '',
                source_reference TEXT NOT NULL DEFAULT '',
                FOREIGN KEY (quiz_id) REFERENCES generated_quizzes(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_generated_questions_quiz ON generated_questions(quiz_id, question_index ASC);

            CREATE TABLE IF NOT EXISTS revision_plans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                exam_date TEXT NOT NULL,
                daily_hours REAL NOT NULL DEFAULT 2.0,
                preferred_session_minutes INTEGER NOT NULL DEFAULT 45,
                subjects_json TEXT NOT NULL DEFAULT '[]',
                ai_source TEXT NOT NULL DEFAULT 'gemini',
                generation_status TEXT NOT NULL DEFAULT 'completed',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_revision_plans_student ON revision_plans(student_id, created_at DESC);

            CREATE TABLE IF NOT EXISTS revision_tasks (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                revision_plan_id INTEGER NOT NULL,
                student_id INTEGER NOT NULL,
                subject TEXT NOT NULL,
                topic TEXT NOT NULL,
                scheduled_date TEXT NOT NULL,
                duration_minutes INTEGER NOT NULL DEFAULT 45,
                priority TEXT NOT NULL DEFAULT 'medium' CHECK (priority IN ('high', 'medium', 'low')),
                difficulty TEXT NOT NULL DEFAULT 'medium',
                suggested_activity TEXT NOT NULL DEFAULT '',
                completed INTEGER NOT NULL DEFAULT 0,
                completed_at TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (revision_plan_id) REFERENCES revision_plans(id) ON DELETE CASCADE,
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_revision_tasks_student_date ON revision_tasks(student_id, scheduled_date ASC);
            CREATE INDEX IF NOT EXISTS idx_revision_tasks_plan ON revision_tasks(revision_plan_id, scheduled_date ASC);

            CREATE TABLE IF NOT EXISTS flashcards (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                material_id INTEGER,
                subject TEXT NOT NULL DEFAULT 'General',
                topic TEXT NOT NULL,
                front TEXT NOT NULL,
                back TEXT NOT NULL,
                hint TEXT NOT NULL DEFAULT '',
                ease_factor REAL NOT NULL DEFAULT 2.5,
                interval_days INTEGER NOT NULL DEFAULT 0,
                repetitions INTEGER NOT NULL DEFAULT 0,
                next_review_at TEXT NOT NULL DEFAULT (datetime('now')),
                last_reviewed_at TEXT,
                ai_source TEXT NOT NULL DEFAULT 'gemini',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
                FOREIGN KEY (material_id) REFERENCES study_materials(id) ON DELETE SET NULL
            );
            CREATE INDEX IF NOT EXISTS idx_flashcards_student_due ON flashcards(student_id, next_review_at ASC);

            CREATE TABLE IF NOT EXISTS flashcard_reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                flashcard_id INTEGER NOT NULL,
                student_id INTEGER NOT NULL,
                rating TEXT NOT NULL CHECK (rating IN ('hard', 'medium', 'easy')),
                previous_interval INTEGER NOT NULL DEFAULT 0,
                new_interval INTEGER NOT NULL DEFAULT 1,
                reviewed_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (flashcard_id) REFERENCES flashcards(id) ON DELETE CASCADE,
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_flashcard_reviews_student ON flashcard_reviews(student_id, reviewed_at DESC);

            CREATE TABLE IF NOT EXISTS learning_progress (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                activity_date TEXT NOT NULL DEFAULT (date('now')),
                activity_type TEXT NOT NULL,
                subject TEXT NOT NULL DEFAULT '',
                topic TEXT NOT NULL DEFAULT '',
                duration_minutes INTEGER NOT NULL DEFAULT 0,
                score_pct REAL,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_learning_progress_student_date ON learning_progress(student_id, activity_date DESC);

            CREATE TABLE IF NOT EXISTS code_lab_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room_code TEXT NOT NULL,
                student_id INTEGER,
                sender_name TEXT NOT NULL,
                message_type TEXT NOT NULL DEFAULT 'chat',
                content TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE SET NULL
            );
            CREATE INDEX IF NOT EXISTS idx_code_lab_messages_room ON code_lab_messages(room_code, id DESC);

            CREATE TABLE IF NOT EXISTS proctor_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                quiz_id INTEGER NOT NULL,
                attempt_id INTEGER,
                status TEXT NOT NULL DEFAULT 'in_progress' CHECK (status IN ('in_progress', 'completed', 'abandoned')),
                camera_verified INTEGER NOT NULL DEFAULT 0,
                warning_count INTEGER NOT NULL DEFAULT 0,
                suspicious_count INTEGER NOT NULL DEFAULT 0,
                violation_score REAL NOT NULL DEFAULT 0.0,
                warning_level TEXT NOT NULL DEFAULT 'green' CHECK (warning_level IN ('green', 'yellow', 'red')),
                tab_switch_count INTEGER NOT NULL DEFAULT 0,
                fullscreen_exit_count INTEGER NOT NULL DEFAULT 0,
                flagged INTEGER NOT NULL DEFAULT 0,
                review_status TEXT NOT NULL DEFAULT 'pending' CHECK (review_status IN ('pending', 'cleared', 'flagged_confirmed')),
                review_notes TEXT NOT NULL DEFAULT '',
                reviewed_by INTEGER,
                reviewed_at TEXT,
                answers_draft_json TEXT NOT NULL DEFAULT '[]',
                elapsed_seconds INTEGER NOT NULL DEFAULT 0,
                remaining_seconds INTEGER NOT NULL DEFAULT 0,
                is_locked INTEGER NOT NULL DEFAULT 0,
                lock_reason TEXT NOT NULL DEFAULT '',
                locked_at TEXT,
                unlocked_at TEXT,
                lock_count INTEGER NOT NULL DEFAULT 0,
                next_lock_threshold INTEGER NOT NULL DEFAULT 15,
                recovery_started_at TEXT,
                started_at TEXT NOT NULL DEFAULT (datetime('now')),
                ended_at TEXT,
                updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
                FOREIGN KEY (quiz_id) REFERENCES generated_quizzes(id) ON DELETE CASCADE,
                FOREIGN KEY (attempt_id) REFERENCES quiz_attempts(id) ON DELETE SET NULL,
                FOREIGN KEY (reviewed_by) REFERENCES students(id) ON DELETE SET NULL
            );
            CREATE INDEX IF NOT EXISTS idx_proctor_sessions_student ON proctor_sessions(student_id, started_at DESC);
            CREATE INDEX IF NOT EXISTS idx_proctor_sessions_quiz ON proctor_sessions(quiz_id);
            CREATE INDEX IF NOT EXISTS idx_proctor_sessions_flagged ON proctor_sessions(flagged, review_status);

            CREATE TABLE IF NOT EXISTS proctor_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id INTEGER NOT NULL,
                student_id INTEGER NOT NULL,
                quiz_id INTEGER NOT NULL,
                event_type TEXT NOT NULL,
                severity TEXT NOT NULL DEFAULT 'medium' CHECK (severity IN ('low', 'medium', 'high')),
                warning_delta INTEGER NOT NULL DEFAULT 1,
                score_delta REAL NOT NULL DEFAULT 10.0,
                duration_seconds REAL NOT NULL DEFAULT 0.0,
                details TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (session_id) REFERENCES proctor_sessions(id) ON DELETE CASCADE,
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
                FOREIGN KEY (quiz_id) REFERENCES generated_quizzes(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_proctor_events_session ON proctor_events(session_id, id ASC);

            CREATE TABLE IF NOT EXISTS exam_rooms (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room_code TEXT UNIQUE NOT NULL,
                admin_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                instructions TEXT NOT NULL DEFAULT '',
                source_type TEXT NOT NULL DEFAULT 'independent' CHECK (source_type IN ('independent', 'existing_quiz')),
                source_quiz_id INTEGER,
                source_arena_room_id INTEGER,
                topic_tag TEXT NOT NULL DEFAULT 'General',
                difficulty TEXT NOT NULL DEFAULT 'Intermediate',
                questions_json TEXT NOT NULL,
                duration_minutes INTEGER NOT NULL DEFAULT 30,
                scheduled_start_at TEXT,
                scheduled_end_at TEXT,
                proctoring_enabled INTEGER NOT NULL DEFAULT 1,
                require_webcam INTEGER NOT NULL DEFAULT 1,
                allow_late_join INTEGER NOT NULL DEFAULT 1,
                max_locks INTEGER NOT NULL DEFAULT 3,
                lock_threshold INTEGER NOT NULL DEFAULT 15,
                status TEXT NOT NULL DEFAULT 'lobby' CHECK (status IN ('lobby', 'active', 'ended')),
                started_at TEXT,
                ended_at TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (admin_id) REFERENCES students(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_exam_rooms_code ON exam_rooms(room_code);
            CREATE INDEX IF NOT EXISTS idx_exam_rooms_admin ON exam_rooms(admin_id, id DESC);

            CREATE TABLE IF NOT EXISTS exam_attempts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                room_id INTEGER NOT NULL,
                student_id INTEGER NOT NULL,
                quiz_id INTEGER,
                proctor_session_id INTEGER,
                status TEXT NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'in_progress', 'locked', 'terminated', 'submitted')),
                answers_json TEXT NOT NULL DEFAULT '[]',
                score INTEGER NOT NULL DEFAULT 0,
                total INTEGER NOT NULL DEFAULT 0,
                accuracy REAL NOT NULL DEFAULT 0.0,
                duration_seconds INTEGER NOT NULL DEFAULT 0,
                is_locked INTEGER NOT NULL DEFAULT 0,
                lock_count INTEGER NOT NULL DEFAULT 0,
                lock_reason TEXT NOT NULL DEFAULT '',
                is_terminated INTEGER NOT NULL DEFAULT 0,
                termination_type TEXT NOT NULL DEFAULT '',
                termination_reason TEXT NOT NULL DEFAULT '',
                terminated_by INTEGER,
                terminated_at TEXT,
                joined_at TEXT NOT NULL DEFAULT (datetime('now')),
                started_at TEXT,
                submitted_at TEXT,
                updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (room_id) REFERENCES exam_rooms(id) ON DELETE CASCADE,
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
                FOREIGN KEY (quiz_id) REFERENCES generated_quizzes(id) ON DELETE SET NULL,
                FOREIGN KEY (proctor_session_id) REFERENCES proctor_sessions(id) ON DELETE SET NULL,
                FOREIGN KEY (terminated_by) REFERENCES students(id) ON DELETE SET NULL,
                UNIQUE (room_id, student_id)
            );
            CREATE INDEX IF NOT EXISTS idx_exam_attempts_room ON exam_attempts(room_id, id ASC);
            CREATE INDEX IF NOT EXISTS idx_exam_attempts_student ON exam_attempts(student_id, id DESC);
            """
        )
        player_cols = {r["name"] for r in conn.execute("PRAGMA table_info(arena_room_players)").fetchall()}
        if "current_question_index" not in player_cols:
            conn.execute("ALTER TABLE arena_room_players ADD COLUMN current_question_index INTEGER NOT NULL DEFAULT 0")
            # Preserve the existing shared position for the host when upgrading active rooms.
            conn.execute("""
                UPDATE arena_room_players
                SET current_question_index = COALESCE(
                    (SELECT current_question_index FROM arena_rooms WHERE arena_rooms.id = arena_room_players.room_id), 0
                )
                WHERE student_id = (
                    SELECT host_student_id FROM arena_rooms WHERE arena_rooms.id = arena_room_players.room_id
                )
            """)
        _migrate_students_table(conn)
        _migrate_v2_columns(conn)
        _migrate_proctor_columns(conn)
        _seed_initial_data(conn)
        _migrate_existing_accounts(conn)


def _seed_initial_data(conn: sqlite3.Connection) -> None:
    existing = conn.execute("SELECT COUNT(*) AS cnt FROM students").fetchone()["cnt"]
    if existing > 0:
        return

    # Seeded starter learner (real registered account, preserved across migrations)
    cur = conn.execute(
        """
        INSERT INTO students (username, display_name, email, password_hash, is_current, is_demo, is_friend, is_registered, is_admin)
        VALUES ('alex_learner', 'Alex (You)', 'alex@learnmate.ai', ?, 1, 0, 1, 1, 1)
        """,
        (hash_password("learnmate123"),),
    )
    current_id = cur.lastrowid

    # Clearly labelled demo peers for Leaderboard comparison
    demo_peers = [
        ("maya_demo", "Maya Patel (Demo)", 1, 1, [
            ("quiz", 180, 220, 1), ("lesson", 125, 125, 2), ("arena", 160, 200, 3), ("quiz", 120, 150, 12)
        ]),
        ("liam_demo", "Liam Chen (Demo)", 1, 1, [
            ("arena", 140, 180, 1), ("lesson", 100, 100, 4), ("quiz", 110, 130, 5), ("arena", 150, 190, 15)
        ]),
        ("sofia_demo", "Sofia Kim (Demo)", 1, 1, [
            ("quiz", 110, 140, 2), ("lesson", 75, 75, 3), ("arena", 90, 110, 6), ("quiz", 90, 110, 18)
        ]),
        ("noah_demo", "Noah Brooks (Demo)", 1, 0, [
            ("lesson", 75, 75, 2), ("quiz", 60, 80, 4), ("arena", 60, 75, 10)
        ]),
        ("zara_demo", "Zara Ali (Demo)", 1, 0, [
            ("quiz", 50, 65, 3), ("lesson", 50, 50, 5), ("arena", 40, 55, 20)
        ]),
    ]
    for username, display_name, is_demo, is_friend, events in demo_peers:
        p_cur = conn.execute(
            """
            INSERT INTO students (username, display_name, is_current, is_demo, is_friend)
            VALUES (?, ?, 0, ?, ?)
            """,
            (username, display_name, is_demo, is_friend),
        )
        peer_id = p_cur.lastrowid
        for source_type, pts, xp, days_ago in events:
            conn.execute(
                """
                INSERT INTO xp_events (student_id, source_type, points, xp, reference_key, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (peer_id, source_type, pts, xp, f"seed-{peer_id}-{source_type}-{days_ago}", _utc_iso(days_ago)),
            )

    # Starter learning plan for the current student so the app is immediately usable
    plan_cur = conn.execute(
        """
        INSERT INTO learning_plans (student_id, topic, level, goal)
        VALUES (?, 'Python Fundamentals', 'Beginner', 'Build confidence with core Python syntax and problem solving')
        """,
        (current_id,),
    )
    plan_id = plan_cur.lastrowid

    starter_modules = [
        (
            "Variables & Data Types",
            "Learn how Python stores text, numbers, booleans, and lists.",
            "In Python, variables are created when you assign a value using `=`. Core types include `int` (whole numbers), `float` (decimals), `str` (text), `bool` (`True`/`False`), and `list` (ordered collections). Use `type(x)` to inspect any value.",
            "Variables & Data Types",
            0,
        ),
        (
            "Control Flow & Loops",
            "Use if/elif/else conditions and for/while loops to control execution.",
            "Conditional statements (`if`, `elif`, `else`) let your code branch based on boolean expressions. `for` loops iterate over sequences like `range(5)` or a list, while `while` loops repeat until a condition becomes `False`.",
            "Control Flow & Loops",
            1,
        ),
        (
            "Functions & Scope",
            "Write reusable functions with parameters and return values.",
            "Define a function with `def name(param):` and return results using `return`. Keeping functions small and single-purpose makes code easier to test and reuse. Variables defined inside a function stay in local scope.",
            "Functions & Scope",
            2,
        ),
    ]
    for title, summary, content, tag, idx in starter_modules:
        conn.execute(
            """
            INSERT INTO modules (plan_id, title, summary, content, topic_tag, order_index)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (plan_id, title, summary, content, tag, idx),
        )

    conn.execute(
        """
        INSERT INTO study_tasks (student_id, title, topic_tag, deadline, priority, completed)
        VALUES (?, 'Review Python Variables & Data Types', 'Variables & Data Types', ?, 'medium', 0)
        """,
        (current_id, (datetime.now(timezone.utc) + timedelta(days=2)).strftime("%Y-%m-%d")),
    )


def seed_starter_plan_for_student(conn: sqlite3.Connection, student_id: int) -> None:
    """Create a starter Python Fundamentals learning plan and task for a newly registered student."""
    plan_cur = conn.execute(
        """
        INSERT INTO learning_plans (student_id, topic, level, goal)
        VALUES (?, 'Python Fundamentals', 'Beginner', 'Build confidence with core Python syntax and problem solving')
        """,
        (student_id,),
    )
    plan_id = plan_cur.lastrowid

    starter_modules = [
        (
            "Variables & Data Types",
            "Learn how Python stores text, numbers, booleans, and lists.",
            "In Python, variables are created when you assign a value using `=`. Core types include `int` (whole numbers), `float` (decimals), `str` (text), `bool` (`True`/`False`), and `list` (ordered collections). Use `type(x)` to inspect any value.",
            "Variables & Data Types",
            0,
        ),
        (
            "Control Flow & Loops",
            "Use if/elif/else conditions and for/while loops to control execution.",
            "Conditional statements (`if`, `elif`, `else`) let your code branch based on boolean expressions. `for` loops iterate over sequences like `range(5)` or a list, while `while` loops repeat until a condition becomes `False`.",
            "Control Flow & Loops",
            1,
        ),
        (
            "Functions & Scope",
            "Write reusable functions with parameters and return values.",
            "Define a function with `def name(param):` and return results using `return`. Keeping functions small and single-purpose makes code easier to test and reuse. Variables defined inside a function stay in local scope.",
            "Functions & Scope",
            2,
        ),
    ]
    for title, summary, content, tag, idx in starter_modules:
        conn.execute(
            """
            INSERT INTO modules (plan_id, title, summary, content, topic_tag, order_index)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (plan_id, title, summary, content, tag, idx),
        )

    conn.execute(
        """
        INSERT INTO study_tasks (student_id, title, topic_tag, deadline, priority, completed)
        VALUES (?, 'Review Python Variables & Data Types', 'Variables & Data Types', ?, 'medium', 0)
        """,
        (student_id, (datetime.now(timezone.utc) + timedelta(days=2)).strftime("%Y-%m-%d")),
    )


def create_session(conn: sqlite3.Connection, student_id: int, ttl_days: int = 7) -> str:
    raw_token = secrets.token_urlsafe(32)
    token_hash = _hash_token(raw_token)
    expires_at = (datetime.now(timezone.utc) + timedelta(days=ttl_days)).strftime("%Y-%m-%d %H:%M:%S")
    conn.execute(
        """
        INSERT INTO sessions (student_id, token_hash, expires_at)
        VALUES (?, ?, ?)
        """,
        (student_id, token_hash, expires_at),
    )
    return raw_token


def get_student_by_session_token(conn: sqlite3.Connection, raw_token: str) -> dict[str, Any] | None:
    if not raw_token:
        return None
    token_hash = _hash_token(raw_token)
    row = conn.execute(
        """
        SELECT s.*
        FROM sessions sess
        JOIN students s ON s.id = sess.student_id
        WHERE sess.token_hash = ?
          AND sess.expires_at > datetime('now')
          AND s.is_demo = 0
          AND s.is_registered = 1
        LIMIT 1
        """,
        (token_hash,),
    ).fetchone()
    return sanitize_student(row) if row else None


def delete_session(conn: sqlite3.Connection, raw_token: str | None) -> None:
    if not raw_token:
        return
    conn.execute("DELETE FROM sessions WHERE token_hash = ?", (_hash_token(raw_token),))


def canonical_pair(student_a: int, student_b: int) -> tuple[int, int]:
    return (student_a, student_b) if student_a < student_b else (student_b, student_a)


def are_friends(conn: sqlite3.Connection, student_a: int, student_b: int) -> bool:
    if student_a == student_b:
        return False
    u1, u2 = canonical_pair(student_a, student_b)
    row = conn.execute(
        "SELECT 1 FROM friendships WHERE user_one_id = ? AND user_two_id = ?",
        (u1, u2),
    ).fetchone()
    return row is not None


def get_current_student(conn: sqlite3.Connection) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM students WHERE is_current = 1 LIMIT 1").fetchone()
    return sanitize_student(row)


def award_xp(
    conn: sqlite3.Connection,
    student_id: int,
    source_type: str,
    points: int,
    xp: int,
    reference_key: str | None = None,
) -> bool:
    if reference_key:
        exists = conn.execute(
            "SELECT 1 FROM xp_events WHERE student_id = ? AND reference_key = ?",
            (student_id, reference_key),
        ).fetchone()
        if exists:
            return False
    conn.execute(
        """
        INSERT INTO xp_events (student_id, source_type, points, xp, reference_key)
        VALUES (?, ?, ?, ?, ?)
        """,
        (student_id, source_type, points, xp, reference_key),
    )
    return True


def get_weak_and_strong_topics(conn: sqlite3.Connection, student_id: int) -> dict[str, Any]:
    rows = conn.execute(
        """
        SELECT
            topic_tag,
            COUNT(*) AS attempts,
            SUM(score) AS total_correct,
            SUM(total) AS total_questions,
            ROUND(100.0 * SUM(score) / NULLIF(SUM(total), 0), 1) AS avg_accuracy,
            MAX(created_at) AS last_attempt
        FROM quiz_attempts
        WHERE student_id = ?
        GROUP BY topic_tag
        ORDER BY avg_accuracy ASC, attempts DESC
        """,
        (student_id,),
    ).fetchall()

    topics = [dict(r) for r in rows]
    weak_topics = [t for t in topics if (t["avg_accuracy"] or 0) < 70.0]
    strong_topics = [t for t in topics if (t["avg_accuracy"] or 0) >= 70.0]

    recommendations = []
    for wt in weak_topics:
        acc = wt["avg_accuracy"] or 0
        recommendations.append(
            {
                "topic_tag": wt["topic_tag"],
                "avg_accuracy": acc,
                "attempts": wt["attempts"],
                "suggestion": (
                    f"Practice '{wt['topic_tag']}' in Study Arena or retake a focused quiz "
                    f"(current accuracy: {acc}%)."
                ),
            }
        )

    return {
        "all_topics": topics,
        "weak_topics": weak_topics,
        "strong_topics": strong_topics,
        "recommendations": recommendations,
    }


def get_progress_summary(conn: sqlite3.Connection, student_id: int) -> dict[str, Any]:
    module_stats = conn.execute(
        """
        SELECT
            COUNT(*) AS total_lessons,
            SUM(CASE WHEN m.completed = 1 THEN 1 ELSE 0 END) AS completed_lessons
        FROM modules m
        JOIN learning_plans lp ON m.plan_id = lp.id
        WHERE lp.student_id = ?
        """,
        (student_id,),
    ).fetchone()

    quiz_stats = conn.execute(
        """
        SELECT
            COUNT(*) AS total_quizzes,
            COALESCE(SUM(score), 0) AS total_correct,
            COALESCE(SUM(total), 0) AS total_questions
        FROM quiz_attempts
        WHERE student_id = ?
        """,
        (student_id,),
    ).fetchone()

    task_stats = conn.execute(
        """
        SELECT
            COUNT(*) AS total_tasks,
            SUM(CASE WHEN completed = 1 THEN 1 ELSE 0 END) AS completed_tasks
        FROM study_tasks
        WHERE student_id = ?
        """,
        (student_id,),
    ).fetchone()

    xp_stats = conn.execute(
        """
        SELECT
            COALESCE(SUM(points), 0) AS total_points,
            COALESCE(SUM(xp), 0) AS total_xp
        FROM xp_events
        WHERE student_id = ?
        """,
        (student_id,),
    ).fetchone()

    total_lessons = module_stats["total_lessons"] or 0
    completed_lessons = module_stats["completed_lessons"] or 0
    lesson_pct = round((completed_lessons / total_lessons) * 100, 1) if total_lessons else 0.0

    total_q = quiz_stats["total_questions"] or 0
    total_c = quiz_stats["total_correct"] or 0
    avg_quiz_pct = round((total_c / total_q) * 100, 1) if total_q else 0.0

    topic_analysis = get_weak_and_strong_topics(conn, student_id)

    materials_count = conn.execute(
        "SELECT COUNT(*) AS cnt FROM study_materials WHERE student_id = ?",
        (student_id,),
    ).fetchone()["cnt"]
    summaries_count = conn.execute(
        "SELECT COUNT(*) AS cnt FROM summaries WHERE student_id = ?",
        (student_id,),
    ).fetchone()["cnt"]
    due_flashcards = conn.execute(
        "SELECT COUNT(*) AS cnt FROM flashcards WHERE student_id = ? AND datetime(next_review_at) <= datetime('now')",
        (student_id,),
    ).fetchone()["cnt"]
    rev_stats = conn.execute(
        """
        SELECT
            COUNT(*) AS total_rev,
            SUM(CASE WHEN completed = 1 THEN 1 ELSE 0 END) AS done_rev
        FROM revision_tasks
        WHERE student_id = ?
        """,
        (student_id,),
    ).fetchone()
    total_rev = rev_stats["total_rev"] or 0
    done_rev = rev_stats["done_rev"] or 0
    streak = get_learning_streak(conn, student_id)

    return {
        "total_lessons": total_lessons,
        "completed_lessons": completed_lessons,
        "lesson_progress_pct": lesson_pct,
        "total_quizzes": quiz_stats["total_quizzes"] or 0,
        "avg_quiz_score_pct": avg_quiz_pct,
        "total_tasks": task_stats["total_tasks"] or 0,
        "completed_tasks": task_stats["completed_tasks"] or 0,
        "total_points": xp_stats["total_points"] or 0,
        "total_xp": xp_stats["total_xp"] or 0,
        "total_materials": materials_count,
        "total_summaries": summaries_count,
        "due_flashcards": due_flashcards,
        "revision_tasks_total": total_rev,
        "revision_tasks_completed": done_rev,
        "streak_days": streak["current_streak"],
        "longest_streak": streak["longest_streak"],
        "weak_topics": topic_analysis["weak_topics"],
        "strong_topics": topic_analysis["strong_topics"],
        "recommendations": topic_analysis["recommendations"],
    }


def get_leaderboard(
    conn: sqlite3.Connection,
    timeframe: str = "all",
    scope: str = "global",
    current_student_id: int | None = None,
) -> dict[str, Any]:
    if current_student_id is None:
        current = get_current_student(conn)
        current_student_id = current["id"]

    time_filter = ""
    if timeframe == "weekly":
        time_filter = "AND xe.created_at >= datetime('now', '-7 days')"

    scope_filter = ""
    if scope == "friends":
        scope_filter = """
        WHERE (
            s.id = ?
            OR EXISTS (
                SELECT 1 FROM friendships f
                WHERE (f.user_one_id = ? AND f.user_two_id = s.id)
                   OR (f.user_two_id = ? AND f.user_one_id = s.id)
            )
        )
        """

    query = f"""
        SELECT
            s.id,
            s.username,
            s.display_name,
            CASE WHEN s.id = ? THEN 1 ELSE 0 END AS is_current,
            s.is_demo,
            s.is_registered,
            CASE WHEN EXISTS (
                SELECT 1 FROM friendships f
                WHERE (f.user_one_id = ? AND f.user_two_id = s.id)
                   OR (f.user_two_id = ? AND f.user_one_id = s.id)
            ) THEN 1 ELSE 0 END AS is_friend,
            COALESCE(SUM(xe.points), 0) AS total_points,
            COALESCE(SUM(xe.xp), 0) AS total_xp,
            COALESCE(SUM(CASE WHEN xe.source_type = 'quiz' THEN xe.points ELSE 0 END), 0) AS quiz_points,
            COALESCE(SUM(CASE WHEN xe.source_type = 'lesson' THEN xe.points ELSE 0 END), 0) AS lesson_points,
            COALESCE(SUM(CASE WHEN xe.source_type = 'arena' THEN xe.points ELSE 0 END), 0) AS arena_points,
            COALESCE(SUM(CASE WHEN xe.source_type = 'planner' THEN xe.points ELSE 0 END), 0) AS planner_points
        FROM students s
        LEFT JOIN xp_events xe
            ON s.id = xe.student_id {time_filter}
        {scope_filter}
        GROUP BY s.id
        ORDER BY total_xp DESC, total_points DESC, is_current DESC, s.id ASC
    """
    params: list[Any] = [current_student_id, current_student_id, current_student_id]
    if scope == "friends":
        params.extend([current_student_id, current_student_id, current_student_id])

    rows = [dict(r) for r in conn.execute(query, params).fetchall()]

    entries = []
    current_entry = None
    for idx, row in enumerate(rows, start=1):
        entry = {
            **row,
            "rank": idx,
            "is_current": bool(row["is_current"]),
            "is_demo": bool(row["is_demo"]),
            "is_registered": bool(row["is_registered"]),
            "is_friend": bool(row["is_friend"]),
        }
        entries.append(entry)
        if entry["is_current"]:
            current_entry = entry

    return {
        "timeframe": timeframe,
        "scope": scope,
        "top_three": entries[:3],
        "entries": entries,
        "current_student": current_entry,
    }


def search_students(
    conn: sqlite3.Connection,
    current_student_id: int,
    query: str,
    limit: int = 20,
) -> list[dict[str, Any]]:
    q = f"%{query.strip().lower()}%"
    rows = conn.execute(
        """
        SELECT
            s.id,
            s.username,
            s.display_name,
            s.is_demo,
            s.is_registered,
            COALESCE((SELECT SUM(xp) FROM xp_events WHERE student_id = s.id), 0) AS total_xp,
            COALESCE((SELECT SUM(points) FROM xp_events WHERE student_id = s.id), 0) AS total_points
        FROM students s
        WHERE s.id != ?
          AND s.is_demo = 0
          AND s.is_registered = 1
          AND (lower(s.username) LIKE ? OR lower(s.display_name) LIKE ?)
        ORDER BY
            CASE WHEN lower(s.username) = ? THEN 0 ELSE 1 END,
            lower(s.username) ASC
        LIMIT ?
        """,
        (current_student_id, q, q, query.strip().lower(), limit),
    ).fetchall()

    results = []
    for row in rows:
        item = dict(row)
        target_id = item["id"]
        if are_friends(conn, current_student_id, target_id):
            rel_status = "friends"
            req_id = None
        else:
            pending = conn.execute(
                """
                SELECT id, sender_id, receiver_id
                FROM friend_requests
                WHERE status = 'pending'
                  AND ((sender_id = ? AND receiver_id = ?) OR (sender_id = ? AND receiver_id = ?))
                LIMIT 1
                """,
                (current_student_id, target_id, target_id, current_student_id),
            ).fetchone()
            if pending:
                req_id = pending["id"]
                rel_status = "outgoing_pending" if pending["sender_id"] == current_student_id else "incoming_pending"
            else:
                req_id = None
                rel_status = "none"

        results.append(
            {
                "id": item["id"],
                "username": item["username"],
                "display_name": item["display_name"],
                "is_demo": bool(item["is_demo"]),
                "is_registered": bool(item["is_registered"]),
                "total_xp": item["total_xp"],
                "total_points": item["total_points"],
                "relationship": rel_status,
                "request_id": req_id,
            }
        )
    return results


def get_friends_with_stats(conn: sqlite3.Connection, current_student_id: int) -> list[dict[str, Any]]:
    global_board = get_leaderboard(conn, timeframe="all", scope="global", current_student_id=current_student_id)
    friends_board = get_leaderboard(conn, timeframe="all", scope="friends", current_student_id=current_student_id)

    global_rank_map = {e["id"]: e["rank"] for e in global_board["entries"]}
    friends_rank_map = {e["id"]: e["rank"] for e in friends_board["entries"]}

    rows = conn.execute(
        """
        SELECT
            s.id,
            s.username,
            s.display_name,
            s.is_demo,
            s.is_registered,
            f.created_at AS friends_since,
            COALESCE((SELECT SUM(xp) FROM xp_events WHERE student_id = s.id), 0) AS total_xp,
            COALESCE((SELECT SUM(points) FROM xp_events WHERE student_id = s.id), 0) AS total_points
        FROM friendships f
        JOIN students s
          ON s.id = CASE WHEN f.user_one_id = ? THEN f.user_two_id ELSE f.user_one_id END
        WHERE f.user_one_id = ? OR f.user_two_id = ?
        ORDER BY total_xp DESC, total_points DESC, lower(s.username) ASC
        """,
        (current_student_id, current_student_id, current_student_id),
    ).fetchall()

    friends = []
    for row in rows:
        item = dict(row)
        friends.append(
            {
                "id": item["id"],
                "username": item["username"],
                "display_name": item["display_name"],
                "is_demo": bool(item["is_demo"]),
                "is_registered": bool(item["is_registered"]),
                "friends_since": item["friends_since"],
                "total_xp": item["total_xp"],
                "total_points": item["total_points"],
                "global_rank": global_rank_map.get(item["id"]),
                "friends_rank": friends_rank_map.get(item["id"]),
            }
        )
    return friends


def get_friend_requests(conn: sqlite3.Connection, current_student_id: int) -> dict[str, list[dict[str, Any]]]:
    incoming_rows = conn.execute(
        """
        SELECT
            fr.id AS request_id,
            fr.created_at,
            s.id AS student_id,
            s.username,
            s.display_name,
            s.is_demo,
            COALESCE((SELECT SUM(xp) FROM xp_events WHERE student_id = s.id), 0) AS total_xp
        FROM friend_requests fr
        JOIN students s ON s.id = fr.sender_id
        WHERE fr.receiver_id = ? AND fr.status = 'pending'
        ORDER BY fr.id DESC
        """,
        (current_student_id,),
    ).fetchall()

    outgoing_rows = conn.execute(
        """
        SELECT
            fr.id AS request_id,
            fr.created_at,
            s.id AS student_id,
            s.username,
            s.display_name,
            s.is_demo,
            COALESCE((SELECT SUM(xp) FROM xp_events WHERE student_id = s.id), 0) AS total_xp
        FROM friend_requests fr
        JOIN students s ON s.id = fr.receiver_id
        WHERE fr.sender_id = ? AND fr.status = 'pending'
        ORDER BY fr.id DESC
        """,
        (current_student_id,),
    ).fetchall()

    return {
        "incoming": [
            {
                "request_id": r["request_id"],
                "created_at": r["created_at"],
                "student": {
                    "id": r["student_id"],
                    "username": r["username"],
                    "display_name": r["display_name"],
                    "is_demo": bool(r["is_demo"]),
                    "total_xp": r["total_xp"],
                },
            }
            for r in incoming_rows
        ],
        "outgoing": [
            {
                "request_id": r["request_id"],
                "created_at": r["created_at"],
                "student": {
                    "id": r["student_id"],
                    "username": r["username"],
                    "display_name": r["display_name"],
                    "is_demo": bool(r["is_demo"]),
                    "total_xp": r["total_xp"],
                },
            }
            for r in outgoing_rows
        ],
    }


def generate_room_code(conn: sqlite3.Connection) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    for _ in range(12):
        code = "".join(secrets.choice(alphabet) for _ in range(6))
        exists = conn.execute("SELECT 1 FROM arena_rooms WHERE room_code = ?", (code,)).fetchone()
        if not exists:
            return code
    return secrets.token_hex(3).upper()


def _parse_sqlite_utc(ts: str | None) -> datetime:
    if not ts:
        return datetime.now(timezone.utc)
    try:
        return datetime.strptime(ts, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return datetime.now(timezone.utc)


def get_arena_room_state(
    conn: sqlite3.Connection,
    room_code: str,
    current_student_id: int | None = None,
) -> dict[str, Any] | None:
    room_row = conn.execute(
        "SELECT * FROM arena_rooms WHERE upper(room_code) = upper(?) LIMIT 1",
        (room_code.strip(),),
    ).fetchone()
    if not room_row:
        return None

    room = dict(room_row)
    questions_raw = json.loads(room["questions_json"])
    total_questions = len(questions_raw)
    current_idx = max(0, min(room["current_question_index"], max(0, total_questions - 1)))

    player_rows = conn.execute(
        """
        SELECT
            arp.student_id,
            arp.score,
            arp.correct_count,
            arp.answered_count,
            arp.current_question_index,
            arp.joined_at,
            s.username,
            s.display_name
        FROM arena_room_players arp
        JOIN students s ON s.id = arp.student_id
        WHERE arp.room_id = ?
        ORDER BY arp.score DESC, arp.correct_count DESC, arp.joined_at ASC
        """,
        (room["id"],),
    ).fetchall()
    if current_student_id is not None:
        my_player_row = next((p for p in player_rows if p["student_id"] == current_student_id), None)
        if my_player_row is not None:
            current_idx = max(0, min(my_player_row["current_question_index"], max(0, total_questions - 1)))

    answer_rows = conn.execute(
        """
        SELECT student_id, question_index, selected_index, is_correct, points_earned
        FROM arena_room_answers
        WHERE room_id = ?
        """,
        (room["id"],),
    ).fetchall()

    answers_by_q: dict[int, list[dict[str, Any]]] = {}
    my_answers: dict[int, dict[str, Any]] = {}
    current_q_player_map: dict[int, dict[str, Any]] = {}
    for row in answer_rows:
        item = dict(row)
        q_idx = item["question_index"]
        answers_by_q.setdefault(q_idx, []).append(item)
        if q_idx == current_idx:
            current_q_player_map[item["student_id"]] = item
        if current_student_id is not None and item["student_id"] == current_student_id:
            my_answers[q_idx] = item

    my_current_answered = current_idx in my_answers
    is_finished = room["status"] == "finished"

    players = []
    for rank, p in enumerate(player_rows, start=1):
        player_idx = max(0, min(p["current_question_index"], max(0, total_questions - 1)))
        cur_ans = next((a for a in answers_by_q.get(player_idx, []) if a["student_id"] == p["student_id"]), None)
        reveal_status = is_finished or (player_idx in my_answers if p["student_id"] == current_student_id else cur_ans is not None)
        players.append(
            {
                "student_id": p["student_id"],
                "username": p["username"],
                "display_name": p["display_name"],
                "rank": rank,
                "score": p["score"],
                "correct_count": p["correct_count"],
                "answered_count": p["answered_count"],
                "is_host": p["student_id"] == room["host_student_id"],
                "is_current_user": p["student_id"] == current_student_id,
                "current_answered": cur_ans is not None,
                "current_is_correct": bool(cur_ans["is_correct"]) if (cur_ans and reveal_status) else None,
            }
        )

    questions = []
    for idx, q in enumerate(questions_raw):
        q_answers = answers_by_q.get(idx, [])
        ans_count = len(q_answers)
        correct_ans_count = sum(1 for a in q_answers if a["is_correct"])
        my_ans = my_answers.get(idx)
        revealed = is_finished or (my_ans is not None)

        option_percentages = None
        accuracy_pct = None
        if ans_count > 0:
            accuracy_pct = round((correct_ans_count / ans_count) * 100)
            option_percentages = [
                round((sum(1 for a in q_answers if a["selected_index"] == opt_idx) / ans_count) * 100)
                for opt_idx in range(len(q["options"]))
            ]

        if is_finished:
            q_state = "answered" if my_ans is not None else "completed"
        elif idx == current_idx:
            q_state = "current"
        elif my_ans is not None or idx < current_idx:
            q_state = "answered"
        else:
            q_state = "upcoming"

        questions.append(
            {
                "index": idx,
                "question": q["question"],
                "options": q["options"],
                "correct_index": q["correct_index"] if revealed else None,
                "explanation": q.get("explanation", "") if revealed else "",
                "my_selected_index": my_ans["selected_index"] if my_ans else None,
                "my_is_correct": bool(my_ans["is_correct"]) if my_ans else None,
                "answer_count": ans_count,
                "accuracy_pct": accuracy_pct,
                "option_percentages": option_percentages,
                "state": q_state,
            }
        )

    timer_seconds = int(room["timer_seconds"] or 30)
    if is_finished:
        timer_remaining = 0
    elif room["timer_paused"]:
        timer_remaining = timer_seconds
    else:
        elapsed = (datetime.now(timezone.utc) - _parse_sqlite_utc(room["question_started_at"])).total_seconds()
        timer_remaining = max(0, int(round(timer_seconds - elapsed)))

    return {
        "room_id": room["id"],
        "room_code": room["room_code"],
        "host_student_id": room["host_student_id"],
        "is_host": current_student_id == room["host_student_id"],
        "topic_tag": room["topic_tag"],
        "level": room["level"],
        "ai_source": room["ai_source"],
        "status": room["status"],
        "current_question_index": current_idx,
        "total_questions": total_questions,
        "timer_seconds": timer_seconds,
        "timer_paused": bool(room["timer_paused"]),
        "timer_remaining": timer_remaining,
        "players": players,
        "questions": questions,
    }


def finalize_arena_room(conn: sqlite3.Connection, room_id: int) -> dict[str, Any]:
    room = conn.execute("SELECT * FROM arena_rooms WHERE id = ?", (room_id,)).fetchone()
    if not room:
        return {"awards": {}}

    questions = json.loads(room["questions_json"])
    total_q = len(questions)
    if room["status"] != "finished":
        conn.execute(
            "UPDATE arena_rooms SET status = 'finished', finished_at = datetime('now') WHERE id = ?",
            (room_id,),
        )

    players = conn.execute(
        "SELECT * FROM arena_room_players WHERE room_id = ?",
        (room_id,),
    ).fetchall()

    awards: dict[int, dict[str, Any]] = {}
    for p in players:
        sid = p["student_id"]
        if p["answered_count"] <= 0 or total_q <= 0:
            awards[sid] = {"points_earned": 0, "xp_earned": 0, "awarded": False}
            continue

        correct_count = p["correct_count"]
        accuracy = round((correct_count / total_q) * 100, 1)
        points_earned = correct_count * 20 + (15 if accuracy >= 80 else 0)
        xp_earned = correct_count * 25 + (25 if accuracy >= 80 else 0)
        awarded = award_xp(
            conn,
            sid,
            "arena",
            points=points_earned,
            xp=xp_earned,
            reference_key=f"arena-room-{room_id}-{sid}",
        )
        if awarded:
            ans_rows = conn.execute(
                "SELECT question_index, selected_index FROM arena_room_answers WHERE room_id = ? AND student_id = ?",
                (room_id, sid),
            ).fetchall()
            ans_map = {r["question_index"]: r["selected_index"] for r in ans_rows}
            answers_list = [ans_map.get(i, -1) for i in range(total_q)]
            conn.execute(
                """
                INSERT INTO quiz_attempts (
                    student_id, plan_id, module_id, topic_tag, mode,
                    questions_json, answers_json, score, total, points_earned, xp_earned
                )
                VALUES (?, NULL, NULL, ?, 'arena', ?, ?, ?, ?, ?, ?)
                """,
                (
                    sid,
                    room["topic_tag"],
                    room["questions_json"],
                    json.dumps(answers_list),
                    correct_count,
                    total_q,
                    points_earned,
                    xp_earned,
                ),
            )
        awards[sid] = {"points_earned": points_earned, "xp_earned": xp_earned, "awarded": awarded}

    return {"awards": awards}


def record_learning_activity(
    conn: sqlite3.Connection,
    student_id: int,
    activity_type: str,
    subject: str = "",
    topic: str = "",
    duration_minutes: int = 0,
    score_pct: float | None = None,
) -> None:
    conn.execute(
        """
        INSERT INTO learning_progress (
            student_id, activity_date, activity_type, subject, topic, duration_minutes, score_pct
        )
        VALUES (?, date('now'), ?, ?, ?, ?, ?)
        """,
        (student_id, activity_type, subject.strip(), topic.strip(), max(0, int(duration_minutes)), score_pct),
    )


def get_learning_streak(conn: sqlite3.Connection, student_id: int) -> dict[str, int]:
    rows = conn.execute(
        """
        SELECT DISTINCT d FROM (
            SELECT date(activity_date) AS d FROM learning_progress WHERE student_id = ?
            UNION
            SELECT date(created_at) AS d FROM quiz_attempts WHERE student_id = ?
            UNION
            SELECT date(created_at) AS d FROM xp_events WHERE student_id = ?
            UNION
            SELECT date(completed_at) AS d FROM study_tasks WHERE student_id = ? AND completed = 1 AND completed_at IS NOT NULL
            UNION
            SELECT date(completed_at) AS d FROM revision_tasks WHERE student_id = ? AND completed = 1 AND completed_at IS NOT NULL
            UNION
            SELECT date(reviewed_at) AS d FROM flashcard_reviews WHERE student_id = ?
        )
        WHERE d IS NOT NULL
        ORDER BY d DESC
        """,
        (student_id, student_id, student_id, student_id, student_id, student_id),
    ).fetchall()

    dates = []
    for r in rows:
        try:
            dates.append(datetime.strptime(r["d"], "%Y-%m-%d").date())
        except (TypeError, ValueError):
            continue

    if not dates:
        return {"current_streak": 0, "longest_streak": 0}

    date_set = set(dates)
    today = datetime.now(timezone.utc).date()
    current = 0
    cursor = today if today in date_set else (today - timedelta(days=1) if (today - timedelta(days=1)) in date_set else None)
    while cursor and cursor in date_set:
        current += 1
        cursor = cursor - timedelta(days=1)

    sorted_asc = sorted(date_set)
    longest = 1
    run = 1
    for i in range(1, len(sorted_asc)):
        if (sorted_asc[i] - sorted_asc[i - 1]).days == 1:
            run += 1
            longest = max(longest, run)
        else:
            run = 1

    return {"current_streak": current, "longest_streak": longest}


def get_analytics_overview(conn: sqlite3.Connection, student_id: int) -> dict[str, Any]:
    progress = get_progress_summary(conn, student_id)
    topic_analysis = get_weak_and_strong_topics(conn, student_id)

    # Subject-wise performance combining materials, revision tasks, flashcards, and quizzes
    subject_rows = conn.execute(
        """
        SELECT
            COALESCE(NULLIF(trim(sm.subject), ''), 'General') AS subject,
            COUNT(DISTINCT sm.id) AS materials_count
        FROM study_materials sm
        WHERE sm.student_id = ?
        GROUP BY COALESCE(NULLIF(trim(sm.subject), ''), 'General')
        """,
        (student_id,),
    ).fetchall()
    subjects_map: dict[str, dict[str, Any]] = {}
    for r in subject_rows:
        subj = r["subject"]
        subjects_map[subj] = {
            "subject": subj,
            "materials_count": r["materials_count"],
            "revision_total": 0,
            "revision_completed": 0,
            "flashcards_count": 0,
        }

    rev_subj_rows = conn.execute(
        """
        SELECT
            COALESCE(NULLIF(trim(subject), ''), 'General') AS subject,
            COUNT(*) AS total,
            SUM(CASE WHEN completed = 1 THEN 1 ELSE 0 END) AS done
        FROM revision_tasks
        WHERE student_id = ?
        GROUP BY COALESCE(NULLIF(trim(subject), ''), 'General')
        """,
        (student_id,),
    ).fetchall()
    for r in rev_subj_rows:
        subj = r["subject"]
        entry = subjects_map.setdefault(
            subj,
            {"subject": subj, "materials_count": 0, "revision_total": 0, "revision_completed": 0, "flashcards_count": 0},
        )
        entry["revision_total"] = r["total"]
        entry["revision_completed"] = r["done"] or 0

    fc_subj_rows = conn.execute(
        """
        SELECT
            COALESCE(NULLIF(trim(subject), ''), 'General') AS subject,
            COUNT(*) AS cnt
        FROM flashcards
        WHERE student_id = ?
        GROUP BY COALESCE(NULLIF(trim(subject), ''), 'General')
        """,
        (student_id,),
    ).fetchall()
    for r in fc_subj_rows:
        subj = r["subject"]
        entry = subjects_map.setdefault(
            subj,
            {"subject": subj, "materials_count": 0, "revision_total": 0, "revision_completed": 0, "flashcards_count": 0},
        )
        entry["flashcards_count"] = r["cnt"]

    # Weekly activity (last 7 days)
    today = datetime.now(timezone.utc).date()
    days = [(today - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(6, -1, -1)]
    act_rows = conn.execute(
        """
        SELECT
            activity_date,
            COUNT(*) AS events_count,
            COALESCE(SUM(duration_minutes), 0) AS minutes
        FROM learning_progress
        WHERE student_id = ? AND activity_date >= date('now', '-6 days')
        GROUP BY activity_date
        """,
        (student_id,),
    ).fetchall()
    act_map = {r["activity_date"]: {"events": r["events_count"], "minutes": r["minutes"]} for r in act_rows}

    quiz_day_rows = conn.execute(
        """
        SELECT date(created_at) AS d, COUNT(*) AS cnt
        FROM quiz_attempts
        WHERE student_id = ? AND created_at >= datetime('now', '-7 days')
        GROUP BY date(created_at)
        """,
        (student_id,),
    ).fetchall()
    quiz_day_map = {r["d"]: r["cnt"] for r in quiz_day_rows}

    weekly_activity = [
        {
            "date": d,
            "events": act_map.get(d, {}).get("events", 0) + quiz_day_map.get(d, 0),
            "minutes": act_map.get(d, {}).get("minutes", 0),
            "quizzes": quiz_day_map.get(d, 0),
        }
        for d in days
    ]

    recent_materials = [
        dict(r)
        for r in conn.execute(
            """
            SELECT id, title, original_filename, file_type, subject, topic, page_count,
                   word_count, processing_status, created_at
            FROM study_materials
            WHERE student_id = ?
            ORDER BY id DESC
            LIMIT 5
            """,
            (student_id,),
        ).fetchall()
    ]
    recent_summaries = [
        dict(r)
        for r in conn.execute(
            """
            SELECT id, material_id, title, summary_type, language, ai_source, created_at
            FROM summaries
            WHERE student_id = ?
            ORDER BY id DESC
            LIMIT 5
            """,
            (student_id,),
        ).fetchall()
    ]
    upcoming_revision = [
        dict(r)
        for r in conn.execute(
            """
            SELECT id, revision_plan_id, subject, topic, scheduled_date, duration_minutes, priority, completed, suggested_activity
            FROM revision_tasks
            WHERE student_id = ? AND completed = 0
            ORDER BY scheduled_date ASC, CASE priority WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END
            LIMIT 6
            """,
            (student_id,),
        ).fetchall()
    ]

    fc_stats = conn.execute(
        """
        SELECT
            COUNT(*) AS total_cards,
            SUM(CASE WHEN datetime(next_review_at) <= datetime('now') THEN 1 ELSE 0 END) AS due_cards,
            SUM(CASE WHEN repetitions >= 2 THEN 1 ELSE 0 END) AS mastered_cards
        FROM flashcards
        WHERE student_id = ?
        """,
        (student_id,),
    ).fetchone()

    rev_total = progress["revision_tasks_total"]
    rev_done = progress["revision_tasks_completed"]
    rev_pct = round((rev_done / rev_total) * 100, 1) if rev_total else 0.0

    return {
        "progress": progress,
        "subjects": list(subjects_map.values()),
        "topics": topic_analysis["all_topics"],
        "weak_topics": topic_analysis["weak_topics"],
        "strong_topics": topic_analysis["strong_topics"],
        "recommendations": topic_analysis["recommendations"],
        "weekly_activity": weekly_activity,
        "revision_completion_pct": rev_pct,
        "flashcard_stats": {
            "total": fc_stats["total_cards"] or 0,
            "due": fc_stats["due_cards"] or 0,
            "mastered": fc_stats["mastered_cards"] or 0,
        },
        "recent_materials": recent_materials,
        "recent_summaries": recent_summaries,
        "upcoming_revision": upcoming_revision,
    }


def save_code_lab_message(
    conn: sqlite3.Connection,
    room_code: str,
    student_id: int | None,
    sender_name: str,
    message_type: str,
    content: str,
) -> dict[str, Any]:
    cur = conn.execute(
        """
        INSERT INTO code_lab_messages (room_code, student_id, sender_name, message_type, content)
        VALUES (?, ?, ?, ?, ?)
        """,
        (room_code, student_id, sender_name, message_type, content),
    )
    row = conn.execute("SELECT * FROM code_lab_messages WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


def get_code_lab_messages(conn: sqlite3.Connection, room_code: str, limit: int = 100) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT id, room_code, student_id, sender_name AS name, message_type AS type,
               content AS text, created_at
        FROM code_lab_messages
        WHERE room_code = ?
        ORDER BY id DESC
        LIMIT ?
        """,
        (room_code, limit),
    ).fetchall()
    return [dict(r) for r in reversed(rows)]


# --- Live Quiz Proctoring Helpers ---

PROCTOR_LOCK_THRESHOLD = int(os.getenv("LEARNMATE_PROCTOR_LOCK_THRESHOLD", "15") or 15)
PROCTOR_MAX_LOCKS = int(os.getenv("LEARNMATE_PROCTOR_MAX_LOCKS", "3") or 3)
PROCTOR_RECOVERY_SECONDS = float(os.getenv("LEARNMATE_PROCTOR_RECOVERY_SECONDS", "10") or 10.0)


def _utc_now_precise() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")


def _parse_utc_precise(val: str | None) -> datetime | None:
    if not val:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(val, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _begin_immediate(conn: sqlite3.Connection) -> None:
    if not conn.in_transaction:
        conn.execute("BEGIN IMMEDIATE")

PROCTOR_EVENT_RULES: dict[str, tuple[str, int, float]] = {
    "no_face": ("medium", 1, 12.0),
    "multiple_faces": ("high", 1, 22.0),
    "looking_away": ("low", 1, 8.0),
    "phone_detected": ("high", 1, 25.0),
    "suspicious_movement": ("low", 1, 7.0),
    "camera_interrupted": ("low", 0, 0.0),
    "tab_switch": ("medium", 1, 15.0),
    "window_blur": ("low", 1, 8.0),
    "fullscreen_exit": ("medium", 1, 10.0),
    "quiz_locked": ("high", 0, 0.0),
    "quiz_unlocked": ("low", 0, 0.0),
    "quiz_terminated": ("high", 0, 0.0),
    "admin_terminated": ("high", 0, 0.0),
    "admin_unlocked": ("low", 0, 0.0),
    "admin_locked": ("high", 0, 0.0),
}


def _compute_warning_level(warning_count: int, violation_score: float) -> str:
    if warning_count >= 4 or violation_score >= 45.0:
        return "red"
    if warning_count >= 1 or violation_score >= 10.0:
        return "yellow"
    return "green"


def create_proctor_session(
    conn: sqlite3.Connection,
    student_id: int,
    quiz_id: int,
    camera_verified: bool = False,
) -> dict[str, Any]:
    existing = conn.execute(
        """
        SELECT * FROM proctor_sessions
        WHERE student_id = ? AND quiz_id = ? AND status = 'in_progress'
        ORDER BY id DESC LIMIT 1
        """,
        (student_id, quiz_id),
    ).fetchone()
    if existing:
        if camera_verified and not existing["camera_verified"]:
            conn.execute(
                "UPDATE proctor_sessions SET camera_verified = 1, updated_at = datetime('now') WHERE id = ?",
                (existing["id"],),
            )
            existing = conn.execute("SELECT * FROM proctor_sessions WHERE id = ?", (existing["id"],)).fetchone()
        return _serialize_proctor_session(existing)

    quiz_row = conn.execute(
        "SELECT time_limit_seconds FROM generated_quizzes WHERE id = ?",
        (quiz_id,),
    ).fetchone()
    rem_sec = int(quiz_row["time_limit_seconds"] or 0) if quiz_row else 0

    cur = conn.execute(
        """
        INSERT INTO proctor_sessions (student_id, quiz_id, camera_verified, next_lock_threshold, remaining_seconds)
        VALUES (?, ?, ?, ?, ?)
        """,
        (student_id, quiz_id, 1 if camera_verified else 0, PROCTOR_LOCK_THRESHOLD, rem_sec),
    )
    row = conn.execute("SELECT * FROM proctor_sessions WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _serialize_proctor_session(row)


def _serialize_proctor_session(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["camera_verified"] = bool(data.get("camera_verified"))
    data["flagged"] = bool(data.get("flagged"))
    data["is_locked"] = bool(data.get("is_locked"))
    data["is_terminated"] = bool(data.get("is_terminated"))
    data["violation_score"] = round(float(data.get("violation_score") or 0.0), 1)
    try:
        data["answers_draft"] = json.loads(data.pop("answers_draft_json", "[]") or "[]")
    except Exception:
        data["answers_draft"] = []
    return data


def get_proctor_session(
    conn: sqlite3.Connection,
    session_id: int,
    student_id: int | None = None,
) -> dict[str, Any] | None:
    if student_id is not None:
        row = conn.execute(
            "SELECT * FROM proctor_sessions WHERE id = ? AND student_id = ?",
            (session_id, student_id),
        ).fetchone()
    else:
        row = conn.execute("SELECT * FROM proctor_sessions WHERE id = ?", (session_id,)).fetchone()
    return _serialize_proctor_session(row) if row else None


def get_proctor_events(conn: sqlite3.Connection, session_id: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT id, session_id, student_id, quiz_id, exam_room_id, exam_attempt_id,
               event_type, severity, warning_delta, score_delta, duration_seconds,
               details, evidence_path, created_at
        FROM proctor_events
        WHERE session_id = ?
        ORDER BY id ASC
        """,
        (session_id,),
    ).fetchall()
    events = []
    for r in rows:
        item = dict(r)
        ev_path = item.pop("evidence_path", "") or ""
        item["has_evidence"] = bool(ev_path)
        item["evidence_url"] = f"/api/proctoring/evidence/{item['id']}" if ev_path else None
        events.append(item)
    return events


def _sync_exam_attempt_from_proctor(
    conn: sqlite3.Connection,
    session_row: sqlite3.Row,
) -> None:
    attempt_id = session_row["exam_attempt_id"]
    if not attempt_id:
        return
    if session_row["is_terminated"]:
        new_status = "terminated"
    elif session_row["is_locked"]:
        new_status = "locked"
    elif session_row["status"] == "completed":
        new_status = "submitted"
    else:
        new_status = "in_progress"
    conn.execute(
        """
        UPDATE exam_attempts
        SET status = CASE WHEN status = 'submitted' THEN 'submitted' ELSE ? END,
            is_locked = ?,
            lock_count = ?,
            lock_reason = ?,
            is_terminated = ?,
            termination_type = ?,
            termination_reason = ?,
            terminated_by = ?,
            terminated_at = ?,
            updated_at = datetime('now')
        WHERE id = ?
        """,
        (
            new_status,
            int(session_row["is_locked"] or 0),
            int(session_row["lock_count"] or 0),
            session_row["lock_reason"] or "",
            int(session_row["is_terminated"] or 0),
            session_row["termination_type"] or "",
            session_row["termination_reason"] or "",
            session_row["terminated_by"],
            session_row["terminated_at"],
            attempt_id,
        ),
    )


def record_proctor_event(
    conn: sqlite3.Connection,
    session_id: int,
    student_id: int,
    event_type: str,
    duration_seconds: float = 0.0,
    details: str = "",
    evidence_path: str = "",
) -> tuple[dict[str, Any], dict[str, Any]]:
    _begin_immediate(conn)
    session_row = conn.execute(
        "SELECT * FROM proctor_sessions WHERE id = ? AND student_id = ?",
        (session_id, student_id),
    ).fetchone()
    if not session_row:
        raise ValueError("Proctoring session not found.")
    if session_row["is_terminated"]:
        raise PermissionError("Examination has been terminated.")

    severity, warning_delta, base_score = PROCTOR_EVENT_RULES.get(
        event_type, ("medium", 1, 10.0)
    )
    dur = max(0.0, float(duration_seconds or 0.0))
    duration_bonus = min(10.0, round(dur * 0.5, 1)) if dur > 2.0 else 0.0
    score_delta = round(base_score + duration_bonus, 1)

    cur = conn.execute(
        """
        INSERT INTO proctor_events (
            session_id, student_id, quiz_id, exam_room_id, exam_attempt_id,
            event_type, severity, warning_delta, score_delta, duration_seconds,
            details, evidence_path
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            session_id,
            student_id,
            session_row["quiz_id"],
            session_row["exam_room_id"],
            session_row["exam_attempt_id"],
            event_type,
            severity,
            warning_delta,
            score_delta,
            round(dur, 1),
            details[:400],
            evidence_path[:500],
        ),
    )

    is_cheating_event = event_type not in (
        "camera_interrupted",
        "quiz_locked",
        "quiz_unlocked",
        "quiz_terminated",
        "admin_terminated",
        "admin_unlocked",
        "admin_locked",
    )
    new_warning_count = int(session_row["warning_count"]) + warning_delta
    new_suspicious_count = int(session_row["suspicious_count"]) + (1 if is_cheating_event else 0)
    new_score = min(100.0, round(float(session_row["violation_score"]) + score_delta, 1))
    new_level = _compute_warning_level(new_warning_count, new_score)
    tab_inc = 1 if event_type in ("tab_switch", "window_blur") else 0
    fs_inc = 1 if event_type == "fullscreen_exit" else 0
    flagged = 1 if (new_warning_count >= 3 or new_score >= 35.0) else int(session_row["flagged"])

    threshold = int(session_row["next_lock_threshold"] or PROCTOR_LOCK_THRESHOLD)
    was_locked = bool(session_row["is_locked"])
    should_lock_now = is_cheating_event and not was_locked and new_suspicious_count >= threshold

    if should_lock_now:
        lock_reason = details[:400] or f"Suspicious activity threshold reached ({new_suspicious_count} detections)."
        now_precise = _utc_now_precise()
        new_lock_count = int(session_row["lock_count"] or 0) + 1
        should_terminate_now = new_lock_count >= PROCTOR_MAX_LOCKS
        term_type = "auto_ai_proctoring" if should_terminate_now else ""
        term_reason = (
            f"Automatic AI-proctoring termination: {PROCTOR_MAX_LOCKS} examination locks reached."
            if should_terminate_now
            else ""
        )
        conn.execute(
            """
            UPDATE proctor_sessions
            SET warning_count = ?,
                suspicious_count = ?,
                violation_score = ?,
                warning_level = ?,
                tab_switch_count = tab_switch_count + ?,
                fullscreen_exit_count = fullscreen_exit_count + ?,
                flagged = 1,
                is_locked = 1,
                lock_reason = ?,
                locked_at = ?,
                lock_count = ?,
                recovery_started_at = NULL,
                is_terminated = CASE WHEN ? THEN 1 ELSE is_terminated END,
                terminated_at = CASE WHEN ? THEN ? ELSE terminated_at END,
                termination_type = CASE WHEN ? THEN ? ELSE termination_type END,
                termination_reason = CASE WHEN ? THEN ? ELSE termination_reason END,
                status = CASE WHEN ? THEN 'abandoned' ELSE status END,
                ended_at = CASE WHEN ? THEN COALESCE(ended_at, datetime('now')) ELSE ended_at END,
                updated_at = datetime('now')
            WHERE id = ?
            """,
            (
                new_warning_count,
                new_suspicious_count,
                new_score,
                new_level,
                tab_inc,
                fs_inc,
                lock_reason,
                now_precise,
                new_lock_count,
                1 if should_terminate_now else 0,
                1 if should_terminate_now else 0,
                now_precise,
                1 if should_terminate_now else 0,
                term_type,
                1 if should_terminate_now else 0,
                term_reason,
                1 if should_terminate_now else 0,
                1 if should_terminate_now else 0,
                session_id,
            ),
        )
        conn.execute(
            """
            INSERT INTO proctor_events (
                session_id, student_id, quiz_id, exam_room_id, exam_attempt_id,
                event_type, severity, warning_delta, score_delta, duration_seconds, details
            )
            VALUES (?, ?, ?, ?, ?, 'quiz_locked', 'high', 0, 0.0, 0.0, ?)
            """,
            (
                session_id,
                student_id,
                session_row["quiz_id"],
                session_row["exam_room_id"],
                session_row["exam_attempt_id"],
                lock_reason,
            ),
        )
        if should_terminate_now:
            conn.execute(
                """
                INSERT INTO proctor_events (
                    session_id, student_id, quiz_id, exam_room_id, exam_attempt_id,
                    event_type, severity, warning_delta, score_delta, duration_seconds, details
                )
                VALUES (?, ?, ?, ?, ?, 'quiz_terminated', 'high', 0, 0.0, 0.0, ?)
                """,
                (
                    session_id,
                    student_id,
                    session_row["quiz_id"],
                    session_row["exam_room_id"],
                    session_row["exam_attempt_id"],
                    term_reason,
                ),
            )
    else:
        reset_recovery = is_cheating_event or event_type == "camera_interrupted"
        conn.execute(
            """
            UPDATE proctor_sessions
            SET warning_count = ?,
                suspicious_count = ?,
                violation_score = ?,
                warning_level = ?,
                tab_switch_count = tab_switch_count + ?,
                fullscreen_exit_count = fullscreen_exit_count + ?,
                flagged = ?,
                recovery_started_at = CASE WHEN ? THEN NULL ELSE recovery_started_at END,
                updated_at = datetime('now')
            WHERE id = ?
            """,
            (
                new_warning_count,
                new_suspicious_count,
                new_score,
                new_level,
                tab_inc,
                fs_inc,
                flagged,
                1 if reset_recovery else 0,
                session_id,
            ),
        )

    ev_row = conn.execute("SELECT * FROM proctor_events WHERE id = ?", (cur.lastrowid,)).fetchone()
    updated_session = conn.execute("SELECT * FROM proctor_sessions WHERE id = ?", (session_id,)).fetchone()
    _sync_exam_attempt_from_proctor(conn, updated_session)
    ev_dict = dict(ev_row)
    ev_path = ev_dict.pop("evidence_path", "") or ""
    ev_dict["has_evidence"] = bool(ev_path)
    ev_dict["evidence_url"] = f"/api/proctoring/evidence/{ev_dict['id']}" if ev_path else None
    return ev_dict, _serialize_proctor_session(updated_session)


def lock_proctor_session(
    conn: sqlite3.Connection,
    session_id: int,
    student_id: int,
    reason: str = "",
    details: str = "",
) -> dict[str, Any] | None:
    _begin_immediate(conn)
    row = conn.execute(
        "SELECT * FROM proctor_sessions WHERE id = ? AND student_id = ?",
        (session_id, student_id),
    ).fetchone()
    if not row:
        return None
    if row["is_terminated"]:
        raise PermissionError("Examination has been terminated.")
    if row["is_locked"]:
        return _serialize_proctor_session(row)

    lock_reason = (reason or details or f"Suspicious activity threshold reached ({row['suspicious_count']} detections).")[:400]
    now_precise = _utc_now_precise()
    new_lock_count = int(row["lock_count"] or 0) + 1
    should_terminate_now = new_lock_count >= PROCTOR_MAX_LOCKS
    term_type = "auto_ai_proctoring" if should_terminate_now else ""
    term_reason = (
        f"Automatic AI-proctoring termination: {PROCTOR_MAX_LOCKS} examination locks reached."
        if should_terminate_now
        else ""
    )
    conn.execute(
        """
        UPDATE proctor_sessions
        SET is_locked = 1,
            lock_reason = ?,
            locked_at = ?,
            lock_count = ?,
            flagged = 1,
            recovery_started_at = NULL,
            is_terminated = CASE WHEN ? THEN 1 ELSE is_terminated END,
            terminated_at = CASE WHEN ? THEN ? ELSE terminated_at END,
            termination_type = CASE WHEN ? THEN ? ELSE termination_type END,
            termination_reason = CASE WHEN ? THEN ? ELSE termination_reason END,
            status = CASE WHEN ? THEN 'abandoned' ELSE status END,
            ended_at = CASE WHEN ? THEN COALESCE(ended_at, datetime('now')) ELSE ended_at END,
            updated_at = datetime('now')
        WHERE id = ?
        """,
        (
            lock_reason,
            now_precise,
            new_lock_count,
            1 if should_terminate_now else 0,
            1 if should_terminate_now else 0,
            now_precise,
            1 if should_terminate_now else 0,
            term_type,
            1 if should_terminate_now else 0,
            term_reason,
            1 if should_terminate_now else 0,
            1 if should_terminate_now else 0,
            session_id,
        ),
    )
    conn.execute(
        """
        INSERT INTO proctor_events (
            session_id, student_id, quiz_id, exam_room_id, exam_attempt_id,
            event_type, severity, warning_delta, score_delta, duration_seconds, details
        )
        VALUES (?, ?, ?, ?, ?, 'quiz_locked', 'high', 0, 0.0, 0.0, ?)
        """,
        (
            session_id,
            student_id,
            row["quiz_id"],
            row["exam_room_id"],
            row["exam_attempt_id"],
            (details or lock_reason)[:400],
        ),
    )
    if should_terminate_now:
        conn.execute(
            """
            INSERT INTO proctor_events (
                session_id, student_id, quiz_id, exam_room_id, exam_attempt_id,
                event_type, severity, warning_delta, score_delta, duration_seconds, details
            )
            VALUES (?, ?, ?, ?, ?, 'quiz_terminated', 'high', 0, 0.0, 0.0, ?)
            """,
            (
                session_id,
                student_id,
                row["quiz_id"],
                row["exam_room_id"],
                row["exam_attempt_id"],
                term_reason,
            ),
        )
    updated = conn.execute("SELECT * FROM proctor_sessions WHERE id = ?", (session_id,)).fetchone()
    _sync_exam_attempt_from_proctor(conn, updated)
    return _serialize_proctor_session(updated)


def record_proctor_heartbeat(
    conn: sqlite3.Connection,
    session_id: int,
    student_id: int,
    *,
    normal_behavior: bool,
    camera_connected: bool,
    face_count: int,
    face_status: str,
    phone_visible: bool,
    tab_visible: bool,
) -> dict[str, Any] | None:
    _begin_immediate(conn)
    row = conn.execute(
        "SELECT * FROM proctor_sessions WHERE id = ? AND student_id = ?",
        (session_id, student_id),
    ).fetchone()
    if not row:
        return None

    is_normal = bool(
        normal_behavior
        and camera_connected
        and face_count == 1
        and face_status == "ok"
        and not phone_visible
        and tab_visible
    )
    now_dt = datetime.now(timezone.utc)
    now_str = now_dt.strftime("%Y-%m-%d %H:%M:%S.%f")
    elapsed = 0.0

    if not row["is_locked"] or not is_normal:
        conn.execute(
            "UPDATE proctor_sessions SET recovery_started_at = NULL, updated_at = datetime('now') WHERE id = ?",
            (session_id,),
        )
    else:
        rec_dt = _parse_utc_precise(row["recovery_started_at"])
        if rec_dt is None:
            conn.execute(
                "UPDATE proctor_sessions SET recovery_started_at = ?, updated_at = datetime('now') WHERE id = ?",
                (now_str, session_id),
            )
            elapsed = 0.0
        else:
            elapsed = max(0.0, (now_dt - rec_dt).total_seconds())

    updated = conn.execute("SELECT * FROM proctor_sessions WHERE id = ?", (session_id,)).fetchone()
    return {
        "session": _serialize_proctor_session(updated),
        "is_normal": is_normal,
        "recovery_elapsed_seconds": round(elapsed, 2),
        "recovery_required_seconds": PROCTOR_RECOVERY_SECONDS,
        "ready_to_unlock": bool(row["is_locked"] and is_normal and elapsed >= PROCTOR_RECOVERY_SECONDS),
    }


def unlock_proctor_session(
    conn: sqlite3.Connection,
    session_id: int,
    student_id: int,
    details: str = "Normal exam behavior restored for 10 continuous seconds.",
) -> dict[str, Any] | None:
    _begin_immediate(conn)
    row = conn.execute(
        "SELECT * FROM proctor_sessions WHERE id = ? AND student_id = ?",
        (session_id, student_id),
    ).fetchone()
    if not row:
        return None
    if row["is_terminated"]:
        raise PermissionError("Examination has been terminated and cannot be unlocked.")
    if not row["is_locked"]:
        return _serialize_proctor_session(row)

    now_dt = datetime.now(timezone.utc)
    rec_dt = _parse_utc_precise(row["recovery_started_at"])
    locked_dt = _parse_utc_precise(row["locked_at"])
    rec_elapsed = (now_dt - rec_dt).total_seconds() if rec_dt else 0.0
    lock_elapsed = (now_dt - locked_dt).total_seconds() if locked_dt else 0.0

    if rec_dt is None or rec_elapsed < PROCTOR_RECOVERY_SECONDS or lock_elapsed < PROCTOR_RECOVERY_SECONDS:
        raise PermissionError(
            f"Unlock denied: {PROCTOR_RECOVERY_SECONDS:.0f} continuous seconds of verified normal behavior required "
            f"(observed {rec_elapsed:.1f}s)."
        )

    # Keep suspicious_count intact; next suspicious event after unlock re-locks immediately
    next_threshold = int(row["suspicious_count"]) + 1
    conn.execute(
        """
        UPDATE proctor_sessions
        SET is_locked = 0,
            unlocked_at = ?,
            next_lock_threshold = ?,
            recovery_started_at = NULL,
            updated_at = datetime('now')
        WHERE id = ?
        """,
        (_utc_now_precise(), next_threshold, session_id),
    )
    conn.execute(
        """
        INSERT INTO proctor_events (
            session_id, student_id, quiz_id, exam_room_id, exam_attempt_id,
            event_type, severity, warning_delta, score_delta, duration_seconds, details
        )
        VALUES (?, ?, ?, ?, ?, 'quiz_unlocked', 'low', 0, 0.0, ?, ?)
        """,
        (
            session_id,
            student_id,
            row["quiz_id"],
            row["exam_room_id"],
            row["exam_attempt_id"],
            round(rec_elapsed, 1),
            details[:400],
        ),
    )
    updated = conn.execute("SELECT * FROM proctor_sessions WHERE id = ?", (session_id,)).fetchone()
    _sync_exam_attempt_from_proctor(conn, updated)
    return _serialize_proctor_session(updated)


def get_generated_quiz_with_questions(
    conn: sqlite3.Connection,
    quiz_id: int,
    student_id: int,
) -> dict[str, Any] | None:
    quiz = conn.execute(
        "SELECT * FROM generated_quizzes WHERE id = ? AND student_id = ?",
        (quiz_id, student_id),
    ).fetchone()
    if not quiz:
        return None
    q_rows = conn.execute(
        "SELECT * FROM generated_questions WHERE quiz_id = ? ORDER BY question_index ASC",
        (quiz_id,),
    ).fetchall()
    questions = []
    for q in q_rows:
        questions.append(
            {
                "question_type": q["question_type"],
                "question": q["question_text"],
                "options": json.loads(q["options_json"] or "[]"),
                "correct_index": q["correct_index"],
                "expected_answer": q["expected_answer"],
                "key_points": json.loads(q["key_points_json"] or "[]"),
                "explanation": q["explanation"],
                "source_reference": q["source_reference"],
            }
        )
    return {
        "quiz_id": int(quiz["id"]),
        "topic_tag": quiz["topic_tag"],
        "level": quiz["difficulty"],
        "question_type": quiz["question_type"],
        "mode": quiz["mode"],
        "time_limit_seconds": int(quiz["time_limit_seconds"] or 0),
        "ai_source": quiz["ai_source"],
        "is_ai_generated": quiz["ai_source"] == "gemini",
        "questions": questions,
    }


def get_active_proctor_session_for_student(
    conn: sqlite3.Connection,
    student_id: int,
) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT ps.*
        FROM proctor_sessions ps
        JOIN generated_quizzes gq ON gq.id = ps.quiz_id
        WHERE ps.student_id = ?
          AND ps.status = 'in_progress'
          AND gq.submitted = 0
        ORDER BY ps.id DESC
        LIMIT 1
        """,
        (student_id,),
    ).fetchone()
    if not row:
        return None
    if row["is_locked"]:
        # Refreshing must restart normal-behavior recovery from zero
        conn.execute(
            "UPDATE proctor_sessions SET recovery_started_at = NULL WHERE id = ?",
            (row["id"],),
        )
        row = conn.execute("SELECT * FROM proctor_sessions WHERE id = ?", (row["id"],)).fetchone()
    return _serialize_proctor_session(row)


def autosave_proctor_session(
    conn: sqlite3.Connection,
    session_id: int,
    student_id: int,
    answers_draft: list[dict[str, Any]],
    elapsed_seconds: int = 0,
    remaining_seconds: int | None = None,
) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT id, remaining_seconds, is_locked, is_terminated FROM proctor_sessions WHERE id = ? AND student_id = ?",
        (session_id, student_id),
    ).fetchone()
    if not row:
        return None
    if row["is_terminated"]:
        raise PermissionError("Examination has been terminated.")
    rem = int(row["remaining_seconds"] or 0) if remaining_seconds is None else max(0, int(remaining_seconds))
    conn.execute(
        """
        UPDATE proctor_sessions
        SET answers_draft_json = ?,
            elapsed_seconds = ?,
            remaining_seconds = ?,
            updated_at = datetime('now')
        WHERE id = ?
        """,
        (json.dumps(answers_draft), max(0, int(elapsed_seconds)), rem, session_id),
    )
    updated = conn.execute("SELECT * FROM proctor_sessions WHERE id = ?", (session_id,)).fetchone()
    return _serialize_proctor_session(updated)


def complete_proctor_session(
    conn: sqlite3.Connection,
    session_id: int,
    student_id: int,
    attempt_id: int | None = None,
    status: str = "completed",
) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT id, is_terminated FROM proctor_sessions WHERE id = ? AND student_id = ?",
        (session_id, student_id),
    ).fetchone()
    if not row:
        return None
    if row["is_terminated"]:
        raise PermissionError("Examination has been terminated.")
    safe_status = status if status in ("completed", "abandoned") else "completed"
    conn.execute(
        """
        UPDATE proctor_sessions
        SET status = ?,
            attempt_id = COALESCE(?, attempt_id),
            ended_at = COALESCE(ended_at, datetime('now')),
            updated_at = datetime('now')
        WHERE id = ?
        """,
        (safe_status, attempt_id, session_id),
    )
    updated = conn.execute("SELECT * FROM proctor_sessions WHERE id = ?", (session_id,)).fetchone()
    return _serialize_proctor_session(updated)


def list_admin_proctor_attempts(
    conn: sqlite3.Connection,
    flagged_only: bool = False,
    limit: int = 100,
) -> list[dict[str, Any]]:
    where = "WHERE ps.flagged = 1" if flagged_only else ""
    rows = conn.execute(
        f"""
        SELECT ps.id AS session_id,
               ps.student_id,
               s.username,
               s.display_name,
               ps.quiz_id,
               gq.topic_tag,
               gq.difficulty,
               gq.question_type,
               ps.attempt_id,
               qa.score,
               qa.total,
               ps.status,
               ps.camera_verified,
               ps.warning_count,
               ps.suspicious_count,
               ps.violation_score,
               ps.warning_level,
               ps.tab_switch_count,
               ps.fullscreen_exit_count,
               ps.flagged,
               ps.review_status,
               ps.review_notes,
               ps.is_locked,
               ps.lock_count,
               ps.is_terminated,
               ps.termination_type,
               ps.termination_reason,
               ps.terminated_at,
               ps.exam_room_id,
               ps.exam_attempt_id,
               ps.elapsed_seconds,
               ps.started_at,
               ps.ended_at
        FROM proctor_sessions ps
        JOIN students s ON s.id = ps.student_id
        JOIN generated_quizzes gq ON gq.id = ps.quiz_id
        LEFT JOIN quiz_attempts qa ON qa.id = ps.attempt_id
        {where}
        ORDER BY ps.id DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    results = []
    for r in rows:
        item = dict(r)
        item["camera_verified"] = bool(item["camera_verified"])
        item["flagged"] = bool(item["flagged"])
        item["is_locked"] = bool(item.get("is_locked"))
        item["is_terminated"] = bool(item.get("is_terminated"))
        item["violation_score"] = round(float(item["violation_score"] or 0.0), 1)
        if item["total"]:
            item["accuracy"] = round((item["score"] / item["total"]) * 100, 1)
        else:
            item["accuracy"] = None
        results.append(item)
    return results


def get_admin_proctor_attempt_detail(
    conn: sqlite3.Connection,
    session_id: int,
) -> dict[str, Any] | None:
    rows = conn.execute(
        """
        SELECT ps.id AS session_id,
               ps.student_id,
               s.username,
               s.display_name,
               s.email,
               ps.quiz_id,
               gq.topic_tag,
               gq.difficulty,
               gq.question_type,
               ps.attempt_id,
               qa.score,
               qa.total,
               ps.status,
               ps.camera_verified,
               ps.warning_count,
               ps.suspicious_count,
               ps.violation_score,
               ps.warning_level,
               ps.tab_switch_count,
               ps.fullscreen_exit_count,
               ps.flagged,
               ps.review_status,
               ps.review_notes,
               ps.reviewed_by,
               ps.reviewed_at,
               ps.is_locked,
               ps.lock_count,
               ps.lock_reason,
               ps.is_terminated,
               ps.termination_type,
               ps.termination_reason,
               ps.terminated_by,
               ps.terminated_at,
               ps.exam_room_id,
               ps.exam_attempt_id,
               ps.elapsed_seconds,
               ps.started_at,
               ps.ended_at
        FROM proctor_sessions ps
        JOIN students s ON s.id = ps.student_id
        JOIN generated_quizzes gq ON gq.id = ps.quiz_id
        LEFT JOIN quiz_attempts qa ON qa.id = ps.attempt_id
        WHERE ps.id = ?
        """,
        (session_id,),
    ).fetchone()
    if not rows:
        return None
    detail = dict(rows)
    detail["camera_verified"] = bool(detail["camera_verified"])
    detail["flagged"] = bool(detail["flagged"])
    detail["is_locked"] = bool(detail.get("is_locked"))
    detail["is_terminated"] = bool(detail.get("is_terminated"))
    detail["violation_score"] = round(float(detail["violation_score"] or 0.0), 1)
    detail["accuracy"] = round((detail["score"] / detail["total"]) * 100, 1) if detail["total"] else None
    detail["events"] = get_proctor_events(conn, session_id)
    return detail


def review_admin_proctor_attempt(
    conn: sqlite3.Connection,
    session_id: int,
    admin_id: int,
    review_status: str,
    review_notes: str = "",
) -> dict[str, Any] | None:
    row = conn.execute("SELECT id FROM proctor_sessions WHERE id = ?", (session_id,)).fetchone()
    if not row:
        return None
    conn.execute(
        """
        UPDATE proctor_sessions
        SET review_status = ?,
            review_notes = ?,
            reviewed_by = ?,
            reviewed_at = datetime('now'),
            updated_at = datetime('now')
        WHERE id = ?
        """,
        (review_status, review_notes[:1000], admin_id, session_id),
    )
    return get_admin_proctor_attempt_detail(conn, session_id)


def terminate_proctor_session(
    conn: sqlite3.Connection,
    session_id: int,
    admin_id: int | None,
    reason: str = "Terminated by administrator based on AI proctoring.",
    termination_type: str = "admin_manual",
) -> dict[str, Any] | None:
    _begin_immediate(conn)
    row = conn.execute("SELECT * FROM proctor_sessions WHERE id = ?", (session_id,)).fetchone()
    if not row:
        return None
    if row["is_terminated"]:
        return _serialize_proctor_session(row)

    now_precise = _utc_now_precise()
    clean_reason = (reason or "Terminated by administrator based on AI proctoring.").strip()[:400]
    ev_type = "admin_terminated" if termination_type == "admin_manual" else "quiz_terminated"
    conn.execute(
        """
        UPDATE proctor_sessions
        SET is_terminated = 1,
            is_locked = 1,
            lock_reason = ?,
            terminated_at = ?,
            terminated_by = ?,
            termination_reason = ?,
            termination_type = ?,
            flagged = 1,
            review_status = CASE WHEN review_status = 'pending' THEN 'flagged_confirmed' ELSE review_status END,
            status = 'abandoned',
            ended_at = COALESCE(ended_at, datetime('now')),
            recovery_started_at = NULL,
            updated_at = datetime('now')
        WHERE id = ?
        """,
        (clean_reason, now_precise, admin_id, clean_reason, termination_type, session_id),
    )
    conn.execute(
        """
        INSERT INTO proctor_events (
            session_id, student_id, quiz_id, exam_room_id, exam_attempt_id,
            event_type, severity, warning_delta, score_delta, duration_seconds, details
        )
        VALUES (?, ?, ?, ?, ?, ?, 'high', 0, 0.0, 0.0, ?)
        """,
        (
            session_id,
            row["student_id"],
            row["quiz_id"],
            row["exam_room_id"],
            row["exam_attempt_id"],
            ev_type,
            clean_reason,
        ),
    )
    updated = conn.execute("SELECT * FROM proctor_sessions WHERE id = ?", (session_id,)).fetchone()
    _sync_exam_attempt_from_proctor(conn, updated)
    return _serialize_proctor_session(updated)


def admin_unlock_proctor_session(
    conn: sqlite3.Connection,
    session_id: int,
    admin_id: int,
    details: str = "Unlocked by administrator.",
) -> dict[str, Any] | None:
    _begin_immediate(conn)
    row = conn.execute("SELECT * FROM proctor_sessions WHERE id = ?", (session_id,)).fetchone()
    if not row:
        return None
    if row["is_terminated"]:
        raise PermissionError("Examination has been terminated and cannot be unlocked.")
    if not row["is_locked"]:
        return _serialize_proctor_session(row)

    next_threshold = int(row["suspicious_count"] or 0) + 1
    conn.execute(
        """
        UPDATE proctor_sessions
        SET is_locked = 0,
            unlocked_at = ?,
            next_lock_threshold = ?,
            recovery_started_at = NULL,
            updated_at = datetime('now')
        WHERE id = ?
        """,
        (_utc_now_precise(), next_threshold, session_id),
    )
    conn.execute(
        """
        INSERT INTO proctor_events (
            session_id, student_id, quiz_id, exam_room_id, exam_attempt_id,
            event_type, severity, warning_delta, score_delta, duration_seconds, details
        )
        VALUES (?, ?, ?, ?, ?, 'admin_unlocked', 'low', 0, 0.0, 0.0, ?)
        """,
        (
            session_id,
            row["student_id"],
            row["quiz_id"],
            row["exam_room_id"],
            row["exam_attempt_id"],
            f"Admin #{admin_id}: {details}"[:400],
        ),
    )
    updated = conn.execute("SELECT * FROM proctor_sessions WHERE id = ?", (session_id,)).fetchone()
    _sync_exam_attempt_from_proctor(conn, updated)
    return _serialize_proctor_session(updated)


def admin_lock_proctor_session(
    conn: sqlite3.Connection,
    session_id: int,
    admin_id: int,
    reason: str = "Locked by administrator.",
) -> dict[str, Any] | None:
    _begin_immediate(conn)
    row = conn.execute("SELECT * FROM proctor_sessions WHERE id = ?", (session_id,)).fetchone()
    if not row:
        return None
    if row["is_terminated"]:
        raise PermissionError("Examination has been terminated.")
    if row["is_locked"]:
        return _serialize_proctor_session(row)

    clean_reason = (reason or "Locked by administrator.").strip()[:400]
    now_precise = _utc_now_precise()
    new_lock_count = int(row["lock_count"] or 0) + 1
    should_terminate_now = new_lock_count >= PROCTOR_MAX_LOCKS
    term_type = "auto_ai_proctoring" if should_terminate_now else ""
    term_reason = (
        f"Automatic AI-proctoring termination: {PROCTOR_MAX_LOCKS} examination locks reached."
        if should_terminate_now
        else ""
    )
    conn.execute(
        """
        UPDATE proctor_sessions
        SET is_locked = 1,
            lock_reason = ?,
            locked_at = ?,
            lock_count = ?,
            flagged = 1,
            recovery_started_at = NULL,
            is_terminated = CASE WHEN ? THEN 1 ELSE is_terminated END,
            terminated_at = CASE WHEN ? THEN ? ELSE terminated_at END,
            termination_type = CASE WHEN ? THEN ? ELSE termination_type END,
            termination_reason = CASE WHEN ? THEN ? ELSE termination_reason END,
            status = CASE WHEN ? THEN 'abandoned' ELSE status END,
            ended_at = CASE WHEN ? THEN COALESCE(ended_at, datetime('now')) ELSE ended_at END,
            updated_at = datetime('now')
        WHERE id = ?
        """,
        (
            clean_reason,
            now_precise,
            new_lock_count,
            1 if should_terminate_now else 0,
            1 if should_terminate_now else 0,
            now_precise,
            1 if should_terminate_now else 0,
            term_type,
            1 if should_terminate_now else 0,
            term_reason,
            1 if should_terminate_now else 0,
            1 if should_terminate_now else 0,
            session_id,
        ),
    )
    conn.execute(
        """
        INSERT INTO proctor_events (
            session_id, student_id, quiz_id, exam_room_id, exam_attempt_id,
            event_type, severity, warning_delta, score_delta, duration_seconds, details
        )
        VALUES (?, ?, ?, ?, ?, 'admin_locked', 'high', 0, 0.0, 0.0, ?)
        """,
        (
            session_id,
            row["student_id"],
            row["quiz_id"],
            row["exam_room_id"],
            row["exam_attempt_id"],
            f"Admin #{admin_id}: {clean_reason}"[:400],
        ),
    )
    if should_terminate_now:
        conn.execute(
            """
            INSERT INTO proctor_events (
                session_id, student_id, quiz_id, exam_room_id, exam_attempt_id,
                event_type, severity, warning_delta, score_delta, duration_seconds, details
            )
            VALUES (?, ?, ?, ?, ?, 'quiz_terminated', 'high', 0, 0.0, 0.0, ?)
            """,
            (
                session_id,
                row["student_id"],
                row["quiz_id"],
                row["exam_room_id"],
                row["exam_attempt_id"],
                term_reason,
            ),
        )
    updated = conn.execute("SELECT * FROM proctor_sessions WHERE id = ?", (session_id,)).fetchone()
    _sync_exam_attempt_from_proctor(conn, updated)
    return _serialize_proctor_session(updated)


def get_proctor_evidence_row(conn: sqlite3.Connection, event_id: int) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT id, session_id, student_id, exam_room_id, evidence_path
        FROM proctor_events
        WHERE id = ?
        """,
        (event_id,),
    ).fetchone()
    return dict(row) if row else None


# --- Admin-Controlled Examination Rooms ---


def generate_exam_room_code(conn: sqlite3.Connection) -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    for _ in range(16):
        code = "EX" + "".join(secrets.choice(alphabet) for _ in range(4))
        exists_exam = conn.execute("SELECT 1 FROM exam_rooms WHERE room_code = ?", (code,)).fetchone()
        exists_arena = conn.execute("SELECT 1 FROM arena_rooms WHERE room_code = ?", (code,)).fetchone()
        if not exists_exam and not exists_arena:
            return code
    return "EX" + secrets.token_hex(2).upper()


def _serialize_exam_room(
    row: sqlite3.Row,
    *,
    include_answers: bool = False,
) -> dict[str, Any]:
    data = dict(row)
    try:
        raw_questions = json.loads(data.pop("questions_json", "[]") or "[]")
    except Exception:
        raw_questions = []
    questions = []
    for idx, q in enumerate(raw_questions):
        q_item = {
            "question_index": idx,
            "question_type": q.get("question_type", "mcq"),
            "question": q.get("question", ""),
            "options": list(q.get("options") or []),
        }
        if include_answers:
            q_item["correct_index"] = q.get("correct_index")
            q_item["expected_answer"] = q.get("expected_answer", "")
            q_item["key_points"] = list(q.get("key_points") or [])
            q_item["explanation"] = q.get("explanation", "")
        questions.append(q_item)
    data["questions"] = questions
    data["question_count"] = len(questions)
    data["proctoring_enabled"] = bool(data.get("proctoring_enabled"))
    data["require_webcam"] = bool(data.get("require_webcam"))
    data["allow_late_join"] = bool(data.get("allow_late_join"))
    return data


def _serialize_exam_attempt(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["is_locked"] = bool(data.get("is_locked"))
    data["is_terminated"] = bool(data.get("is_terminated"))
    try:
        data["answers"] = json.loads(data.pop("answers_json", "[]") or "[]")
    except Exception:
        data["answers"] = []
    return data


def create_exam_room(
    conn: sqlite3.Connection,
    *,
    admin_id: int,
    title: str,
    description: str,
    instructions: str,
    source_type: str,
    source_quiz_id: int | None,
    source_arena_room_id: int | None,
    topic_tag: str,
    difficulty: str,
    questions: list[dict[str, Any]],
    duration_minutes: int,
    scheduled_start_at: str | None,
    scheduled_end_at: str | None,
    proctoring_enabled: bool,
    require_webcam: bool,
    allow_late_join: bool,
) -> dict[str, Any]:
    room_code = generate_exam_room_code(conn)
    cur = conn.execute(
        """
        INSERT INTO exam_rooms (
            room_code, admin_id, title, description, instructions,
            source_type, source_quiz_id, source_arena_room_id,
            topic_tag, difficulty, questions_json, duration_minutes,
            scheduled_start_at, scheduled_end_at,
            proctoring_enabled, require_webcam, allow_late_join,
            max_locks, lock_threshold, status
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'lobby')
        """,
        (
            room_code,
            admin_id,
            title.strip(),
            description.strip(),
            instructions.strip(),
            source_type,
            source_quiz_id,
            source_arena_room_id,
            topic_tag.strip() or "General",
            difficulty.strip() or "Intermediate",
            json.dumps(questions),
            int(duration_minutes),
            scheduled_start_at,
            scheduled_end_at,
            1 if proctoring_enabled else 0,
            1 if require_webcam else 0,
            1 if allow_late_join else 0,
            PROCTOR_MAX_LOCKS,
            PROCTOR_LOCK_THRESHOLD,
        ),
    )
    row = conn.execute("SELECT * FROM exam_rooms WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _serialize_exam_room(row, include_answers=True)


def get_exam_room_by_code(
    conn: sqlite3.Connection,
    room_code: str,
    *,
    include_answers: bool = False,
) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT er.*, s.display_name AS admin_name, s.username AS admin_username
        FROM exam_rooms er
        JOIN students s ON s.id = er.admin_id
        WHERE upper(er.room_code) = upper(?)
        LIMIT 1
        """,
        (room_code.strip(),),
    ).fetchone()
    if not row:
        return None
    return _serialize_exam_room(row, include_answers=include_answers)


def list_exam_rooms_for_user(
    conn: sqlite3.Connection,
    *,
    student_id: int,
    is_admin: bool,
) -> list[dict[str, Any]]:
    if is_admin:
        rows = conn.execute(
            """
            SELECT er.*, s.display_name AS admin_name,
                   (SELECT COUNT(*) FROM exam_attempts ea WHERE ea.room_id = er.id) AS student_count,
                   (SELECT COUNT(*) FROM exam_attempts ea WHERE ea.room_id = er.id AND ea.is_terminated = 1) AS terminated_count,
                   (SELECT COUNT(*) FROM exam_attempts ea WHERE ea.room_id = er.id AND ea.is_locked = 1 AND ea.is_terminated = 0) AS locked_count
            FROM exam_rooms er
            JOIN students s ON s.id = er.admin_id
            ORDER BY CASE er.status WHEN 'active' THEN 0 WHEN 'lobby' THEN 1 ELSE 2 END, er.id DESC
            LIMIT 50
            """
        ).fetchall()
    else:
        rows = conn.execute(
            """
            SELECT er.*, s.display_name AS admin_name,
                   ea.status AS my_attempt_status,
                   ea.is_locked AS my_is_locked,
                   ea.is_terminated AS my_is_terminated,
                   ea.score AS my_score,
                   ea.total AS my_total,
                   (SELECT COUNT(*) FROM exam_attempts ea2 WHERE ea2.room_id = er.id) AS student_count
            FROM exam_attempts ea
            JOIN exam_rooms er ON er.id = ea.room_id
            JOIN students s ON s.id = er.admin_id
            WHERE ea.student_id = ?
            ORDER BY CASE er.status WHEN 'active' THEN 0 WHEN 'lobby' THEN 1 ELSE 2 END, er.id DESC
            LIMIT 50
            """,
            (student_id,),
        ).fetchall()
    results = []
    for r in rows:
        item = _serialize_exam_room(r, include_answers=is_admin)
        if "my_is_locked" in item:
            item["my_is_locked"] = bool(item["my_is_locked"])
        if "my_is_terminated" in item:
            item["my_is_terminated"] = bool(item["my_is_terminated"])
        results.append(item)
    return results


def list_source_quizzes_for_admin(conn: sqlite3.Connection) -> dict[str, list[dict[str, Any]]]:
    quiz_rows = conn.execute(
        """
        SELECT gq.id, gq.topic_tag, gq.difficulty, gq.question_type, gq.time_limit_seconds,
               gq.created_at, s.display_name AS creator_name,
               (SELECT COUNT(*) FROM generated_questions q WHERE q.quiz_id = gq.id) AS question_count
        FROM generated_quizzes gq
        JOIN students s ON s.id = gq.student_id
        WHERE gq.mode != 'exam_room'
        ORDER BY gq.id DESC
        LIMIT 40
        """
    ).fetchall()
    arena_rows = conn.execute(
        """
        SELECT ar.id, ar.room_code, ar.topic_tag, ar.level AS difficulty, ar.questions_json,
               ar.timer_seconds, ar.created_at, s.display_name AS host_name
        FROM arena_rooms ar
        JOIN students s ON s.id = ar.host_student_id
        ORDER BY ar.id DESC
        LIMIT 40
        """
    ).fetchall()
    arena_list = []
    for r in arena_rows:
        d = dict(r)
        try:
            qs = json.loads(d.pop("questions_json", "[]") or "[]")
        except Exception:
            qs = []
        d["question_count"] = len(qs)
        arena_list.append(d)
    return {
        "generated_quizzes": [dict(r) for r in quiz_rows if r["question_count"] > 0],
        "arena_rooms": [a for a in arena_list if a["question_count"] > 0],
    }


def join_exam_room(
    conn: sqlite3.Connection,
    *,
    room_code: str,
    student_id: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    room_row = conn.execute(
        "SELECT * FROM exam_rooms WHERE upper(room_code) = upper(?) LIMIT 1",
        (room_code.strip(),),
    ).fetchone()
    if not room_row:
        raise LookupError("Examination room not found.")
    if room_row["status"] == "ended":
        raise ValueError("This examination room has already ended.")

    existing = conn.execute(
        "SELECT * FROM exam_attempts WHERE room_id = ? AND student_id = ?",
        (room_row["id"], student_id),
    ).fetchone()
    if existing:
        return _serialize_exam_room(room_row, include_answers=False), _serialize_exam_attempt(existing)

    if room_row["status"] == "active" and not room_row["allow_late_join"]:
        raise ValueError("Late join is disabled for this active examination.")

    cur = conn.execute(
        """
        INSERT INTO exam_attempts (room_id, student_id, status, total)
        VALUES (?, ?, 'waiting', ?)
        """,
        (room_row["id"], student_id, len(json.loads(room_row["questions_json"] or "[]"))),
    )
    attempt_row = conn.execute("SELECT * FROM exam_attempts WHERE id = ?", (cur.lastrowid,)).fetchone()
    return _serialize_exam_room(room_row, include_answers=False), _serialize_exam_attempt(attempt_row)


def start_exam_room(conn: sqlite3.Connection, room_code: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM exam_rooms WHERE upper(room_code) = upper(?) LIMIT 1",
        (room_code.strip(),),
    ).fetchone()
    if not row:
        return None
    if row["status"] == "ended":
        raise ValueError("Cannot start an examination that has already ended.")
    conn.execute(
        """
        UPDATE exam_rooms
        SET status = 'active',
            started_at = COALESCE(started_at, datetime('now')),
            updated_at = datetime('now')
        WHERE id = ?
        """,
        (row["id"],),
    )
    updated = conn.execute("SELECT * FROM exam_rooms WHERE id = ?", (row["id"],)).fetchone()
    return _serialize_exam_room(updated, include_answers=True)


def end_exam_room(conn: sqlite3.Connection, room_code: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM exam_rooms WHERE upper(room_code) = upper(?) LIMIT 1",
        (room_code.strip(),),
    ).fetchone()
    if not row:
        return None
    conn.execute(
        """
        UPDATE exam_rooms
        SET status = 'ended',
            ended_at = COALESCE(ended_at, datetime('now')),
            updated_at = datetime('now')
        WHERE id = ?
        """,
        (row["id"],),
    )
    updated = conn.execute("SELECT * FROM exam_rooms WHERE id = ?", (row["id"],)).fetchone()
    return _serialize_exam_room(updated, include_answers=True)


def start_exam_attempt(
    conn: sqlite3.Connection,
    *,
    room_code: str,
    student_id: int,
    camera_verified: bool = False,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any] | None]:
    _begin_immediate(conn)
    room_row = conn.execute(
        "SELECT * FROM exam_rooms WHERE upper(room_code) = upper(?) LIMIT 1",
        (room_code.strip(),),
    ).fetchone()
    if not room_row:
        raise LookupError("Examination room not found.")
    if room_row["status"] == "lobby":
        raise ValueError("Examination has not been started by the administrator yet.")
    if room_row["status"] == "ended":
        raise ValueError("This examination room has already ended.")

    attempt_row = conn.execute(
        "SELECT * FROM exam_attempts WHERE room_id = ? AND student_id = ?",
        (room_row["id"], student_id),
    ).fetchone()
    if not attempt_row:
        if not room_row["allow_late_join"]:
            raise ValueError("Late join is disabled for this examination.")
        cur = conn.execute(
            "INSERT INTO exam_attempts (room_id, student_id, status, total) VALUES (?, ?, 'waiting', ?)",
            (room_row["id"], student_id, len(json.loads(room_row["questions_json"] or "[]"))),
        )
        attempt_row = conn.execute("SELECT * FROM exam_attempts WHERE id = ?", (cur.lastrowid,)).fetchone()

    if attempt_row["is_terminated"] or attempt_row["status"] == "terminated":
        raise PermissionError(attempt_row["termination_reason"] or "Your examination has been terminated.")
    if attempt_row["status"] == "submitted":
        raise ValueError("You have already submitted this examination.")

    if room_row["proctoring_enabled"] and room_row["require_webcam"] and not camera_verified:
        raise ValueError("Webcam verification is required before starting this proctored examination.")

    questions = json.loads(room_row["questions_json"] or "[]")
    quiz_id = attempt_row["quiz_id"]
    if not quiz_id:
        q_cur = conn.execute(
            """
            INSERT INTO generated_quizzes (
                student_id, topic_tag, difficulty, question_type, mode,
                time_limit_seconds, ai_source
            )
            VALUES (?, ?, ?, 'mixed', 'exam_room', ?, 'admin_exam')
            """,
            (
                student_id,
                room_row["topic_tag"],
                room_row["difficulty"],
                int(room_row["duration_minutes"] or 30) * 60,
            ),
        )
        quiz_id = q_cur.lastrowid
        for idx, q in enumerate(questions):
            conn.execute(
                """
                INSERT INTO generated_questions (
                    quiz_id, question_index, question_type, question_text,
                    options_json, correct_index, expected_answer, key_points_json,
                    explanation, source_reference
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    quiz_id,
                    idx,
                    q.get("question_type", "mcq"),
                    q.get("question", ""),
                    json.dumps(q.get("options") or []),
                    q.get("correct_index"),
                    q.get("expected_answer", ""),
                    json.dumps(q.get("key_points") or []),
                    q.get("explanation", ""),
                    f"Exam Room {room_row['room_code']}",
                ),
            )

    proctor_session_id = attempt_row["proctor_session_id"]
    proctor_sess = None
    if room_row["proctoring_enabled"]:
        if proctor_session_id:
            ps_row = conn.execute("SELECT * FROM proctor_sessions WHERE id = ?", (proctor_session_id,)).fetchone()
            if ps_row:
                if camera_verified and not ps_row["camera_verified"]:
                    conn.execute(
                        "UPDATE proctor_sessions SET camera_verified = 1, updated_at = datetime('now') WHERE id = ?",
                        (proctor_session_id,),
                    )
                    ps_row = conn.execute("SELECT * FROM proctor_sessions WHERE id = ?", (proctor_session_id,)).fetchone()
                proctor_sess = _serialize_proctor_session(ps_row)
        if not proctor_sess:
            rem_sec = int(room_row["duration_minutes"] or 30) * 60
            ps_cur = conn.execute(
                """
                INSERT INTO proctor_sessions (
                    student_id, quiz_id, exam_room_id, exam_attempt_id,
                    camera_verified, next_lock_threshold, remaining_seconds
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    student_id,
                    quiz_id,
                    room_row["id"],
                    attempt_row["id"],
                    1 if camera_verified else 0,
                    int(room_row["lock_threshold"] or PROCTOR_LOCK_THRESHOLD),
                    rem_sec,
                ),
            )
            proctor_session_id = ps_cur.lastrowid
            ps_row = conn.execute("SELECT * FROM proctor_sessions WHERE id = ?", (proctor_session_id,)).fetchone()
            proctor_sess = _serialize_proctor_session(ps_row)

    new_status = "locked" if attempt_row["is_locked"] else "in_progress"
    conn.execute(
        """
        UPDATE exam_attempts
        SET quiz_id = ?,
            proctor_session_id = ?,
            status = ?,
            started_at = COALESCE(started_at, datetime('now')),
            updated_at = datetime('now')
        WHERE id = ?
        """,
        (quiz_id, proctor_session_id, new_status, attempt_row["id"]),
    )
    updated_attempt = conn.execute("SELECT * FROM exam_attempts WHERE id = ?", (attempt_row["id"],)).fetchone()
    return (
        _serialize_exam_room(room_row, include_answers=False),
        _serialize_exam_attempt(updated_attempt),
        proctor_sess,
    )


def submit_exam_attempt(
    conn: sqlite3.Connection,
    *,
    room_code: str,
    student_id: int,
    answers: list[dict[str, Any]],
    duration_seconds: int = 0,
) -> dict[str, Any]:
    _begin_immediate(conn)
    room_row = conn.execute(
        "SELECT * FROM exam_rooms WHERE upper(room_code) = upper(?) LIMIT 1",
        (room_code.strip(),),
    ).fetchone()
    if not room_row:
        raise LookupError("Examination room not found.")

    attempt_row = conn.execute(
        "SELECT * FROM exam_attempts WHERE room_id = ? AND student_id = ?",
        (room_row["id"], student_id),
    ).fetchone()
    if not attempt_row:
        raise LookupError("You have not joined this examination room.")
    if attempt_row["is_terminated"] or attempt_row["status"] == "terminated":
        raise PermissionError(attempt_row["termination_reason"] or "Your examination has been terminated.")
    if attempt_row["is_locked"] or attempt_row["status"] == "locked":
        raise PermissionError("EXAM_LOCKED: Examination is currently locked due to suspicious activity.")
    if attempt_row["status"] == "submitted":
        raise ValueError("Examination already submitted.")

    if attempt_row["proctor_session_id"]:
        ps_row = conn.execute(
            "SELECT is_locked, is_terminated, termination_reason FROM proctor_sessions WHERE id = ?",
            (attempt_row["proctor_session_id"],),
        ).fetchone()
        if ps_row:
            if ps_row["is_terminated"]:
                raise PermissionError(ps_row["termination_reason"] or "Your examination has been terminated.")
            if ps_row["is_locked"]:
                raise PermissionError("EXAM_LOCKED: Examination is currently locked due to suspicious activity.")

    questions = json.loads(room_row["questions_json"] or "[]")
    ans_map = {int(a["question_index"]): a for a in answers if "question_index" in a}
    score = 0
    total = len(questions)
    for idx, q in enumerate(questions):
        user_a = ans_map.get(idx, {})
        q_type = q.get("question_type", "mcq")
        if q_type == "mcq":
            if user_a.get("selected_index") is not None and user_a.get("selected_index") == q.get("correct_index"):
                score += 1
        else:
            text_ans = str(user_a.get("text_answer") or "").strip().lower()
            expected = str(q.get("expected_answer") or "").strip().lower()
            key_pts = [str(k).strip().lower() for k in (q.get("key_points") or []) if str(k).strip()]
            if text_ans:
                if key_pts and any(k in text_ans for k in key_pts):
                    score += 1
                elif expected and expected in text_ans:
                    score += 1

    accuracy = round((score / total) * 100, 1) if total > 0 else 0.0
    conn.execute(
        """
        UPDATE exam_attempts
        SET status = 'submitted',
            answers_json = ?,
            score = ?,
            total = ?,
            accuracy = ?,
            duration_seconds = ?,
            submitted_at = datetime('now'),
            updated_at = datetime('now')
        WHERE id = ?
        """,
        (json.dumps(answers), score, total, accuracy, max(0, int(duration_seconds)), attempt_row["id"]),
    )
    if attempt_row["proctor_session_id"]:
        conn.execute(
            """
            UPDATE proctor_sessions
            SET status = 'completed',
                ended_at = COALESCE(ended_at, datetime('now')),
                updated_at = datetime('now')
            WHERE id = ?
            """,
            (attempt_row["proctor_session_id"],),
        )
    updated_attempt = conn.execute("SELECT * FROM exam_attempts WHERE id = ?", (attempt_row["id"],)).fetchone()
    return _serialize_exam_attempt(updated_attempt)


def get_exam_room_monitor(conn: sqlite3.Connection, room_code: str) -> dict[str, Any] | None:
    room_row = conn.execute(
        """
        SELECT er.*, s.display_name AS admin_name
        FROM exam_rooms er
        JOIN students s ON s.id = er.admin_id
        WHERE upper(er.room_code) = upper(?)
        LIMIT 1
        """,
        (room_code.strip(),),
    ).fetchone()
    if not room_row:
        return None
    room = _serialize_exam_room(room_row, include_answers=True)

    rows = conn.execute(
        """
        SELECT ea.*,
               s.username, s.display_name, s.email,
               ps.id AS session_id,
               ps.camera_verified,
               ps.warning_count,
               ps.suspicious_count,
               ps.violation_score,
               ps.warning_level,
               ps.tab_switch_count,
               ps.fullscreen_exit_count,
               ps.flagged,
               ps.review_status,
               ps.review_notes,
               ps.remaining_seconds,
               ps.elapsed_seconds
        FROM exam_attempts ea
        JOIN students s ON s.id = ea.student_id
        LEFT JOIN proctor_sessions ps ON ps.id = ea.proctor_session_id
        WHERE ea.room_id = ?
        ORDER BY ea.is_terminated DESC, ea.is_locked DESC, COALESCE(ps.violation_score, 0) DESC, ea.id ASC
        """,
        (room_row["id"],),
    ).fetchall()

    students = []
    for r in rows:
        item = _serialize_exam_attempt(r)
        item["camera_verified"] = bool(item.get("camera_verified"))
        item["flagged"] = bool(item.get("flagged"))
        item["violation_score"] = round(float(item.get("violation_score") or 0.0), 1)
        item["warning_count"] = int(item.get("warning_count") or 0)
        item["suspicious_count"] = int(item.get("suspicious_count") or 0)
        item["warning_level"] = item.get("warning_level") or "green"
        item["events"] = get_proctor_events(conn, item["session_id"]) if item.get("session_id") else []
        students.append(item)

    return {"room": room, "students": students}

