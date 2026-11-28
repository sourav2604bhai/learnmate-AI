import faulthandler
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

# Use an isolated temporary database for tests
_TEST_DB = Path(tempfile.gettempdir()) / "learnmate_test.db"
os.environ["LEARNMATE_DB_PATH"] = str(_TEST_DB)

from backend import db  # noqa: E402
from backend.main import app  # noqa: E402


class LearnMateAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        faulthandler.dump_traceback_later(20, exit=True)
        if _TEST_DB.exists():
            _TEST_DB.unlink()
        db.init_db()
        cls._client_cm = TestClient(app)
        cls.client = cls._client_cm.__enter__()

    @classmethod
    def tearDownClass(cls):
        faulthandler.cancel_dump_traceback_later()
        cls._client_cm.__exit__(None, None, None)
        if _TEST_DB.exists():
            _TEST_DB.unlink()

    def _register_and_login_client(self, name: str, username: str, email: str, password: str = "secret123"):
        c = TestClient(app)
        c.__enter__()
        res = c.post(
            "/api/auth/register",
            json={"name": name, "username": username, "email": email, "password": password},
        )
        return c, res

    def test_01_unauthenticated_access_is_blocked_and_redirects(self):
        r_health = self.client.get("/api/health")
        self.assertEqual(r_health.status_code, 200)
        self.assertEqual(r_health.json()["status"], "ok")

        r_root = self.client.get("/", follow_redirects=False)
        self.assertEqual(r_root.status_code, 302)
        self.assertEqual(r_root.headers["location"], "/login")

        for path in ("/api/auth/me", "/api/progress", "/api/plans", "/api/friends", "/api/friends/requests"):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 401, f"Expected 401 for {path}")

    def test_02_register_login_logout_and_password_hashing(self):
        # Register primary student
        reg = self.client.post(
            "/api/auth/register",
            json={
                "name": "Alice Tester",
                "username": "alice_test",
                "email": "alice@example.com",
                "password": "Password123!",
            },
        )
        self.assertEqual(reg.status_code, 200)
        student = reg.json()["student"]
        self.assertEqual(student["username"], "alice_test")
        self.assertEqual(student["is_demo"], 0)
        self.assertNotIn("password_hash", student)

        # Verify password is stored hashed, not plain text
        with db.get_conn() as conn:
            row = conn.execute(
                "SELECT password_hash FROM students WHERE id = ?", (student["id"],)
            ).fetchone()
            self.assertIsNotNone(row["password_hash"])
            self.assertNotEqual(row["password_hash"], "Password123!")
            self.assertTrue(row["password_hash"].startswith("$2"))

        # Duplicate email/username rejected
        dup_email = self.client.post(
            "/api/auth/register",
            json={
                "name": "Alice Two",
                "username": "alice_two",
                "email": "ALICE@example.com",
                "password": "Password123!",
            },
        )
        self.assertEqual(dup_email.status_code, 400)

        dup_user = self.client.post(
            "/api/auth/register",
            json={
                "name": "Alice Three",
                "username": "ALICE_TEST",
                "email": "alice3@example.com",
                "password": "Password123!",
            },
        )
        self.assertEqual(dup_user.status_code, 400)

        # Authenticated /api/progress works
        p = self.client.get("/api/progress")
        self.assertEqual(p.status_code, 200)
        self.assertEqual(p.json()["student"]["username"], "alice_test")
        self.assertGreaterEqual(p.json()["progress"]["total_lessons"], 3)

        # Logout clears session
        out = self.client.post("/api/auth/logout")
        self.assertEqual(out.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

        # Wrong password rejected
        bad_login = self.client.post(
            "/api/auth/login",
            json={"email": "alice@example.com", "password": "wrong-password"},
        )
        self.assertEqual(bad_login.status_code, 401)

        # Valid login restores session
        good_login = self.client.post(
            "/api/auth/login",
            json={"email": "alice@example.com", "password": "Password123!"},
        )
        self.assertEqual(good_login.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)

    def test_03_create_plan_toggle_module_and_tutor(self):
        r = self.client.post(
            "/api/plans",
            json={"topic": "SQL Basics", "level": "Beginner", "goal": "Write SELECT queries"},
        )
        self.assertEqual(r.status_code, 200)
        plan = r.json()["plan"]
        self.assertEqual(plan["topic"], "SQL Basics")
        self.assertGreaterEqual(len(plan["modules"]), 2)

        mod_id = plan["modules"][0]["id"]
        t = self.client.patch(f"/api/modules/{mod_id}", json={"completed": True})
        self.assertEqual(t.status_code, 200)
        self.assertTrue(t.json()["xp_awarded"])

        chat = self.client.post(
            "/api/tutor/chat",
            json={"plan_id": plan["id"], "module_id": mod_id, "message": "What is a primary key?"},
        )
        self.assertEqual(chat.status_code, 200)
        self.assertTrue(len(chat.json()["reply"]) > 10)

        # Private record isolation: another student cannot access Alice's plan or module
        bob_client, bob_reg = self._register_and_login_client("Bob Peer", "bob_peer", "bob@example.com")
        try:
            self.assertEqual(bob_reg.status_code, 200)
            self.assertEqual(bob_client.get(f"/api/plans/{plan['id']}").status_code, 404)
            self.assertEqual(
                bob_client.patch(f"/api/modules/{mod_id}", json={"completed": False}).status_code,
                404,
            )
            self.assertEqual(
                bob_client.post(
                    "/api/tutor/chat",
                    json={"plan_id": plan["id"], "message": "Leak?"},
                ).status_code,
                404,
            )
        finally:
            bob_client.__exit__(None, None, None)

    def test_04_quiz_updates_weak_topics_and_planner_recommendations(self):
        gen = self.client.post(
            "/api/quizzes/generate",
            json={"topic_tag": "Recursion", "level": "Intermediate", "count": 3, "mode": "lesson_quiz"},
        )
        self.assertEqual(gen.status_code, 200)
        questions = gen.json()["questions"]

        wrong_answers = [(q["correct_index"] + 1) % 4 for q in questions]
        sub = self.client.post(
            "/api/quizzes/submit",
            json={
                "topic_tag": "Recursion",
                "mode": "lesson_quiz",
                "questions": questions,
                "answers": wrong_answers,
            },
        )
        self.assertEqual(sub.status_code, 200)
        self.assertEqual(sub.json()["score"], 0)
        weak_tags = [w["topic_tag"] for w in sub.json()["weak_topics"]]
        self.assertIn("Recursion", weak_tags)

        planner = self.client.get("/api/planner/tasks")
        self.assertEqual(planner.status_code, 200)
        rec_tags = [rt["topic_tag"] for rt in planner.json()["recommended_tasks"]]
        self.assertIn("Recursion", rec_tags)

    def test_05_friends_workflow_and_study_arena_challenge(self):
        # Log in Bob and Charlie
        bob_client = TestClient(app)
        bob_client.__enter__()
        charlie_client, charlie_reg = self._register_and_login_client(
            "Charlie Study", "charlie_study", "charlie@example.com"
        )
        try:
            self.assertEqual(charlie_reg.status_code, 200)
            charlie_id = charlie_reg.json()["student"]["id"]

            bob_login = bob_client.post(
                "/api/auth/login",
                json={"email": "bob@example.com", "password": "secret123"},
            )
            self.assertEqual(bob_login.status_code, 200)
            bob_id = bob_login.json()["student"]["id"]
            alice_id = self.client.get("/api/auth/me").json()["student"]["id"]

            # Search excludes demo accounts and self
            search_demo = self.client.get("/api/friends/search?q=maya_demo")
            self.assertEqual(search_demo.status_code, 200)
            self.assertEqual(search_demo.json()["students"], [])

            search_bob = self.client.get("/api/friends/search?q=bob_peer")
            self.assertEqual(search_bob.status_code, 200)
            self.assertEqual(len(search_bob.json()["students"]), 1)
            self.assertEqual(search_bob.json()["students"][0]["relationship"], "none")

            # Cannot send request to self or demo account
            self.assertEqual(
                self.client.post("/api/friends/requests", json={"receiver_id": alice_id}).status_code,
                400,
            )
            with db.get_conn() as conn:
                demo_id = conn.execute("SELECT id FROM students WHERE is_demo = 1 LIMIT 1").fetchone()["id"]
            self.assertEqual(
                self.client.post("/api/friends/requests", json={"receiver_id": demo_id}).status_code,
                400,
            )

            # Send request to Charlie, then cancel it
            req_c = self.client.post("/api/friends/requests", json={"receiver_id": charlie_id})
            self.assertEqual(req_c.status_code, 200)
            req_c_id = req_c.json()["request"]["id"]

            # Duplicate request blocked
            self.assertEqual(
                self.client.post("/api/friends/requests", json={"receiver_id": charlie_id}).status_code,
                409,
            )

            # Cancel outgoing request
            cancel_c = self.client.post(f"/api/friends/requests/{req_c_id}/cancel")
            self.assertEqual(cancel_c.status_code, 200)
            self.assertEqual(len(self.client.get("/api/friends/requests").json()["outgoing"]), 0)

            # Charlie sends request to Alice, Alice rejects it
            req_ca = charlie_client.post("/api/friends/requests", json={"receiver_id": alice_id})
            self.assertEqual(req_ca.status_code, 200)
            req_ca_id = req_ca.json()["request"]["id"]
            self.assertEqual(len(self.client.get("/api/friends/requests").json()["incoming"]), 1)
            rej_ca = self.client.post(f"/api/friends/requests/{req_ca_id}/reject")
            self.assertEqual(rej_ca.status_code, 200)
            self.assertEqual(len(self.client.get("/api/friends/requests").json()["incoming"]), 0)

            # Alice sends request to Bob, Bob accepts
            req_ab = self.client.post("/api/friends/requests", json={"receiver_id": bob_id})
            self.assertEqual(req_ab.status_code, 200)
            req_ab_id = req_ab.json()["request"]["id"]
            acc_ab = bob_client.post(f"/api/friends/requests/{req_ab_id}/accept")
            self.assertEqual(acc_ab.status_code, 200)

            # Both see each other in /api/friends
            alice_friends = self.client.get("/api/friends").json()["friends"]
            bob_friends = bob_client.get("/api/friends").json()["friends"]
            self.assertEqual([f["id"] for f in alice_friends], [bob_id])
            self.assertEqual([f["id"] for f in bob_friends], [alice_id])

            # Friends leaderboard only includes Alice and Bob
            friends_lb = self.client.get("/api/friends/leaderboard?timeframe=all").json()
            lb_ids = {e["id"] for e in friends_lb["entries"]}
            self.assertEqual(lb_ids, {alice_id, bob_id})

            # Study Arena challenge against accepted friend Bob
            before_xp = friends_lb["current_student"]["total_xp"]
            gen = self.client.post(
                "/api/quizzes/generate",
                json={"topic_tag": "Python Loops", "level": "Beginner", "count": 3, "mode": "arena"},
            )
            questions = gen.json()["questions"]
            correct_answers = [q["correct_index"] for q in questions]

            sub = self.client.post(
                "/api/quizzes/submit",
                json={
                    "topic_tag": "Python Loops",
                    "mode": "arena",
                    "challenged_friend_id": bob_id,
                    "questions": questions,
                    "answers": correct_answers,
                },
            )
            self.assertEqual(sub.status_code, 200)
            self.assertGreater(sub.json()["xp_earned"], 0)
            self.assertEqual(sub.json()["challenged_friend"]["id"], bob_id)

            # Challenging non-friend Charlie is rejected
            bad_arena = self.client.post(
                "/api/quizzes/submit",
                json={
                    "topic_tag": "Python Loops",
                    "mode": "arena",
                    "challenged_friend_id": charlie_id,
                    "questions": questions,
                    "answers": correct_answers,
                },
            )
            self.assertEqual(bad_arena.status_code, 400)

            after_lb = self.client.get("/api/leaderboard?timeframe=weekly&scope=friends").json()
            self.assertGreater(after_lb["current_student"]["total_xp"], before_xp)

            # Remove friend
            rem = self.client.delete(f"/api/friends/{bob_id}")
            self.assertEqual(rem.status_code, 200)
            self.assertEqual(self.client.get("/api/friends").json()["friends"], [])
            self.assertEqual(bob_client.get("/api/friends").json()["friends"], [])
        finally:
            bob_client.__exit__(None, None, None)
            charlie_client.__exit__(None, None, None)

    def test_06_safe_migration_preserves_legacy_records(self):
        legacy_db = Path(tempfile.gettempdir()) / "learnmate_legacy_migration.db"
        if legacy_db.exists():
            legacy_db.unlink()
        prev_env = os.environ.get("LEARNMATE_DB_PATH")
        try:
            conn = sqlite3.connect(legacy_db)
            conn.executescript(
                """
                CREATE TABLE students (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT UNIQUE NOT NULL,
                    display_name TEXT NOT NULL,
                    is_current INTEGER NOT NULL DEFAULT 0,
                    is_demo INTEGER NOT NULL DEFAULT 0,
                    is_friend INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL DEFAULT (datetime('now'))
                );
                INSERT INTO students (username, display_name, is_current, is_demo, is_friend)
                VALUES ('alex_learner', 'Alex (You)', 1, 0, 1);
                INSERT INTO students (username, display_name, is_current, is_demo, is_friend)
                VALUES ('maya_demo', 'Maya Patel (Demo)', 0, 1, 1);
                """
            )
            conn.commit()
            conn.close()

            os.environ["LEARNMATE_DB_PATH"] = str(legacy_db)
            db.init_db()

            with db.get_conn() as migrated:
                alex = migrated.execute(
                    "SELECT * FROM students WHERE username = 'alex_learner'"
                ).fetchone()
                maya = migrated.execute(
                    "SELECT * FROM students WHERE username = 'maya_demo'"
                ).fetchone()
                self.assertEqual(alex["is_registered"], 1)
                self.assertEqual(alex["email"], "alex_learner@learnmate.ai")
                self.assertIsNotNone(alex["password_hash"])
                self.assertEqual(maya["is_demo"], 1)
                self.assertEqual(maya["is_registered"], 0)
                self.assertIsNone(maya["password_hash"])
        finally:
            if prev_env is not None:
                os.environ["LEARNMATE_DB_PATH"] = prev_env
            if legacy_db.exists():
                legacy_db.unlink()


if __name__ == "__main__":
    unittest.main()
