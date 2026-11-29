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
    conn = sqlite3.connect(get_db_path())
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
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
    return data


def _migrate_students_table(conn: sqlite3.Connection) -> None:
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(students)").fetchall()}
    if "email" not in cols:
        conn.execute("ALTER TABLE students ADD COLUMN email TEXT")
    if "password_hash" not in cols:
        conn.execute("ALTER TABLE students ADD COLUMN password_hash TEXT")
    if "is_registered" not in cols:
        conn.execute("ALTER TABLE students ADD COLUMN is_registered INTEGER NOT NULL DEFAULT 0")

    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_students_username_lower ON students(lower(username))"
    )
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_students_email_lower ON students(lower(email)) WHERE email IS NOT NULL"
    )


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
        _seed_initial_data(conn)
        _migrate_existing_accounts(conn)


def _seed_initial_data(conn: sqlite3.Connection) -> None:
    existing = conn.execute("SELECT COUNT(*) AS cnt FROM students").fetchone()["cnt"]
    if existing > 0:
        return

    # Seeded starter learner (real registered account, preserved across migrations)
    cur = conn.execute(
        """
        INSERT INTO students (username, display_name, email, password_hash, is_current, is_demo, is_friend, is_registered)
        VALUES ('alex_learner', 'Alex (You)', 'alex@learnmate.ai', ?, 1, 0, 1, 1)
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
