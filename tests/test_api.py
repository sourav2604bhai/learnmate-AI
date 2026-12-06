import faulthandler
import json
import os
import sqlite3
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pymupdf as fitz
from fastapi.testclient import TestClient

# Use isolated temporary database & upload directory for tests
_TEST_DB = Path(tempfile.gettempdir()) / "learnmate_test.db"
_TEST_UPLOADS = Path(tempfile.gettempdir()) / "learnmate_test_uploads"
os.environ["LEARNMATE_DB_PATH"] = str(_TEST_DB)
os.environ["LEARNMATE_UPLOAD_DIR"] = str(_TEST_UPLOADS)
os.environ["LEARNMATE_AI_RATE_LIMIT_PER_MIN"] = "0"

from backend import db  # noqa: E402
from backend.main import app  # noqa: E402


async def _mock_call_gemini_raw(prompt: str, **kwargs) -> str:
    """Deterministic schema-valid mock for Gemini REST calls in automated tests."""
    p = prompt.lower()
    if "create a structured learning plan" in p or '"modules"' in p:
        return json.dumps(
            {
                "modules": [
                    {
                        "title": "Foundations & Core Syntax",
                        "summary": "Understand the foundational concepts and key syntax.",
                        "content": "Learn the core building blocks, terminology, and basic examples.",
                        "topic_tag": "SQL Basics",
                    },
                    {
                        "title": "Practical Queries & Joins",
                        "summary": "Apply queries to filter, sort, and combine records.",
                        "content": "Practice writing SELECT, WHERE, and JOIN clauses on sample tables.",
                        "topic_tag": "SQL Basics",
                    },
                ]
            }
        )
    if "grade the student's written answer" in p or "score_fraction" in p:
        return json.dumps(
            {
                "score_fraction": 0.9,
                "is_correct": True,
                "feedback": "Good explanation covering the core concept accurately.",
            }
        )
    if "practice questions" in p or '"questions"' in p:
        count = 3
        if "generate 2 " in p:
            count = 2
        elif "generate 4 " in p:
            count = 4
        questions = []
        for idx in range(count):
            if "short_answer" in p and idx == count - 1:
                questions.append(
                    {
                        "question_type": "short_answer",
                        "question": "Explain how photosynthesis converts light energy.",
                        "options": [],
                        "correct_index": None,
                        "expected_answer": "Chlorophyll absorbs light to convert CO2 and water into glucose and oxygen.",
                        "key_points": ["chlorophyll", "glucose", "oxygen"],
                        "explanation": "Light energy drives the synthesis of glucose from carbon dioxide and water.",
                        "source_reference": "Page 1",
                    }
                )
            else:
                questions.append(
                    {
                        "question_type": "mcq",
                        "question": f"Sample question {idx + 1} on the study topic?",
                        "options": ["Option A", "Option B", "Option C", "Option D"],
                        "correct_index": 0,
                        "expected_answer": "",
                        "key_points": [],
                        "explanation": "Option A is correct based on the core definition.",
                        "source_reference": "Page 1",
                    }
                )
        return json.dumps({"questions": questions})
    if "grounding_type" in p or "follow_up_questions" in p:
        grounded = "<untrusted_study_material>" in prompt
        return json.dumps(
            {
                "answer": (
                    "Based on your uploaded notes (Page 1), photosynthesis uses chlorophyll to convert "
                    "sunlight, water, and carbon dioxide into glucose and oxygen."
                    if grounded
                    else "A primary key uniquely identifies each row in a relational database table."
                ),
                "grounding_type": "document_grounded" if grounded else "general_knowledge",
                "citations": (
                    [
                        {
                            "material_id": 1,
                            "title": "Biology Notes",
                            "page_number": 1,
                            "excerpt": "Photosynthesis converts sunlight into chemical energy.",
                        }
                    ]
                    if grounded
                    else []
                ),
                "follow_up_questions": [
                    "What are the two main stages of photosynthesis?",
                    "Why is chlorophyll green?",
                ],
            }
        )
    if "short_summary" in p and "exam_notes" in p:
        return json.dumps(
            {
                "title": "Photosynthesis Study Summary",
                "short_summary": "Photosynthesis converts light energy into glucose and oxygen in chloroplasts.",
                "detailed_summary": (
                    "Plants capture solar energy via chlorophyll inside chloroplasts, driving light-dependent "
                    "reactions and the Calvin cycle to produce glucose and release oxygen."
                ),
                "chapter_summaries": [
                    {"section": "Overview", "summary": "Light energy is converted to chemical energy."}
                ],
                "definitions": ["Chlorophyll: Green pigment that absorbs light energy."],
                "key_points": ["Occurs in chloroplasts", "Produces glucose and O2"],
                "formulas": ["6CO2 + 6H2O + light -> C6H12O6 + 6O2"],
                "exam_notes": ["Memorize the balanced chemical equation for photosynthesis."],
            }
        )
    if "section_title" in p:
        return json.dumps(
            {
                "section_title": "Section 1",
                "summary": "Core summary of this section's material.",
                "definitions": ["Term: Definition"],
                "key_points": ["Key takeaway 1"],
                "formulas": [],
            }
        )
    if "revision" in p and "scheduled_date" in p:
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        day_after = (date.today() + timedelta(days=2)).isoformat()
        return json.dumps(
            {
                "tasks": [
                    {
                        "subject": "Biology",
                        "topic": "Photosynthesis",
                        "scheduled_date": tomorrow,
                        "duration_minutes": 45,
                        "priority": "high",
                        "difficulty": "medium",
                        "suggested_activity": "Review notes and solve 5 practice questions.",
                    },
                    {
                        "subject": "Biology",
                        "topic": "Cell Respiration",
                        "scheduled_date": day_after,
                        "duration_minutes": 45,
                        "priority": "medium",
                        "difficulty": "medium",
                        "suggested_activity": "Summarize key pathways and review flashcards.",
                    },
                ]
            }
        )
    if "recommendations" in p or "focus_summary" in p:
        return json.dumps(
            {
                "recommendations": [
                    "Spend 20 minutes reviewing your weak topics with the AI Tutor.",
                    "Complete your due flashcards to lock in long-term retention.",
                ],
                "focus_summary": "Focus on weak topics and daily spaced repetition.",
            }
        )
    if "flashcards" in p:
        return json.dumps(
            {
                "flashcards": [
                    {
                        "front": "What organelle performs photosynthesis?",
                        "back": "The chloroplast.",
                        "hint": "Contains chlorophyll",
                        "topic": "Photosynthesis",
                    },
                    {
                        "front": "What are the outputs of photosynthesis?",
                        "back": "Glucose and oxygen.",
                        "hint": "Sugar + gas",
                        "topic": "Photosynthesis",
                    },
                ]
            }
        )
    return json.dumps({"ok": True})


def _build_sample_pdf_bytes(text: str = "Photosynthesis converts sunlight into chemical energy in chloroplasts.") -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), f"Chapter 1: Plant Biology\n\n{text}")
    data = doc.tobytes()
    doc.close()
    return data


class LearnMateAPITests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        faulthandler.dump_traceback_later(30, exit=True)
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

        for path in (
            "/api/auth/me",
            "/api/progress",
            "/api/plans",
            "/api/friends",
            "/api/friends/requests",
            "/api/files",
            "/api/analytics/overview",
        ):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 401, f"Expected 401 for {path}")

    def test_02_register_login_logout_and_password_hashing(self):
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
        self.assertIn("access_token", reg.json())
        student = reg.json()["student"]
        self.assertEqual(student["username"], "alice_test")
        self.assertEqual(student["is_demo"], 0)
        self.assertNotIn("password_hash", student)

        with db.get_conn() as conn:
            row = conn.execute(
                "SELECT password_hash FROM students WHERE id = ?", (student["id"],)
            ).fetchone()
            self.assertIsNotNone(row["password_hash"])
            self.assertNotEqual(row["password_hash"], "Password123!")
            self.assertTrue(row["password_hash"].startswith("$2"))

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

        p = self.client.get("/api/progress")
        self.assertEqual(p.status_code, 200)
        self.assertEqual(p.json()["student"]["username"], "alice_test")
        self.assertGreaterEqual(p.json()["progress"]["total_lessons"], 3)

        out = self.client.post("/api/auth/logout")
        self.assertEqual(out.status_code, 200)
        self.assertEqual(self.client.get("/api/auth/me").status_code, 401)

        bad_login = self.client.post(
            "/api/auth/login",
            json={"email": "alice@example.com", "password": "wrong-password"},
        )
        self.assertEqual(bad_login.status_code, 401)

        good_login = self.client.post(
            "/api/auth/login",
            json={"email": "alice@example.com", "password": "Password123!"},
        )
        self.assertEqual(good_login.status_code, 200)
        self.assertIn("access_token", good_login.json())
        self.assertEqual(self.client.get("/api/auth/me").status_code, 200)

    def test_03_create_plan_toggle_module_and_tutor(self):
        with patch("backend.services.gemini_service.call_gemini_raw", side_effect=_mock_call_gemini_raw):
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
        with patch("backend.services.gemini_service.call_gemini_raw", side_effect=_mock_call_gemini_raw):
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
        bob_client, bob_reg = self._register_and_login_client("Bob Arena", "bob_arena", "bob_arena@example.com")
        charlie_client, charlie_reg = self._register_and_login_client(
            "Charlie Study", "charlie_study", "charlie@example.com"
        )
        try:
            self.assertEqual(bob_reg.status_code, 200)
            self.assertEqual(charlie_reg.status_code, 200)
            charlie_id = charlie_reg.json()["student"]["id"]
            bob_id = bob_reg.json()["student"]["id"]
            alice_id = self.client.get("/api/auth/me").json()["student"]["id"]

            search_demo = self.client.get("/api/friends/search?q=maya_demo")
            self.assertEqual(search_demo.status_code, 200)
            self.assertEqual(search_demo.json()["students"], [])

            search_bob = self.client.get("/api/friends/search?q=bob_arena")
            self.assertEqual(search_bob.status_code, 200)
            self.assertEqual(len(search_bob.json()["students"]), 1)
            self.assertEqual(search_bob.json()["students"][0]["relationship"], "none")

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

            req_c = self.client.post("/api/friends/requests", json={"receiver_id": charlie_id})
            self.assertEqual(req_c.status_code, 200)
            req_c_id = req_c.json()["request"]["id"]

            self.assertEqual(
                self.client.post("/api/friends/requests", json={"receiver_id": charlie_id}).status_code,
                409,
            )

            cancel_c = self.client.post(f"/api/friends/requests/{req_c_id}/cancel")
            self.assertEqual(cancel_c.status_code, 200)
            self.assertEqual(len(self.client.get("/api/friends/requests").json()["outgoing"]), 0)

            req_ca = charlie_client.post("/api/friends/requests", json={"receiver_id": alice_id})
            self.assertEqual(req_ca.status_code, 200)
            req_ca_id = req_ca.json()["request"]["id"]
            self.assertEqual(len(self.client.get("/api/friends/requests").json()["incoming"]), 1)
            rej_ca = self.client.post(f"/api/friends/requests/{req_ca_id}/reject")
            self.assertEqual(rej_ca.status_code, 200)
            self.assertEqual(len(self.client.get("/api/friends/requests").json()["incoming"]), 0)

            req_ab = self.client.post("/api/friends/requests", json={"receiver_id": bob_id})
            self.assertEqual(req_ab.status_code, 200)
            req_ab_id = req_ab.json()["request"]["id"]
            acc_ab = bob_client.post(f"/api/friends/requests/{req_ab_id}/accept")
            self.assertEqual(acc_ab.status_code, 200)

            alice_friends = self.client.get("/api/friends").json()["friends"]
            bob_friends = bob_client.get("/api/friends").json()["friends"]
            self.assertEqual([f["id"] for f in alice_friends], [bob_id])
            self.assertEqual([f["id"] for f in bob_friends], [alice_id])

            friends_lb = self.client.get("/api/friends/leaderboard?timeframe=all").json()
            lb_ids = {e["id"] for e in friends_lb["entries"]}
            self.assertEqual(lb_ids, {alice_id, bob_id})

            before_xp = friends_lb["current_student"]["total_xp"]
            with patch("backend.services.gemini_service.call_gemini_raw", side_effect=_mock_call_gemini_raw):
                gen = self.client.post(
                    "/api/quizzes/generate",
                    json={"topic_tag": "Python Loops", "level": "Beginner", "count": 3, "mode": "arena"},
                )
                self.assertEqual(gen.status_code, 200)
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
                INSERT INTO students (username, display_name, is_demo, is_friend)
                VALUES ('maya_demo', 'Maya Patel (Demo)', 1, 1);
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

    def test_07_study_vault_upload_validation_extraction_and_isolation(self):
        # 1. Invalid extension rejected
        bad_ext = self.client.post(
            "/api/files/upload",
            files={"file": ("malware.exe", b"MZ1234", "application/octet-stream")},
            data={"subject": "Security"},
        )
        self.assertEqual(bad_ext.status_code, 400)

        # 2. Fake PDF magic bytes rejected
        fake_pdf = self.client.post(
            "/api/files/upload",
            files={"file": ("fake.pdf", b"not-actually-a-pdf", "application/pdf")},
            data={"subject": "Biology"},
        )
        self.assertEqual(fake_pdf.status_code, 400)

        # 3. Oversized file (> 10 MB) rejected
        oversized = self.client.post(
            "/api/files/upload",
            files={"file": ("huge.txt", b"a" * (10 * 1024 * 1024 + 10), "text/plain")},
            data={"subject": "Biology"},
        )
        self.assertEqual(oversized.status_code, 413)

        # 4. Valid TXT upload
        txt_res = self.client.post(
            "/api/files/upload",
            files={"file": ("notes.txt", b"Cellular respiration breaks down glucose into ATP.", "text/plain")},
            data={"subject": "Biology", "topic": "Respiration", "title": "Respiration Notes"},
        )
        self.assertEqual(txt_res.status_code, 200)
        txt_mat = txt_res.json()["material"]
        self.assertEqual(txt_mat["file_type"], "txt")
        self.assertEqual(txt_mat["processing_status"], "ready")
        self.assertGreaterEqual(txt_mat["chunk_count"], 1)

        # 5. Valid PDF upload & PyMuPDF extraction
        pdf_bytes = _build_sample_pdf_bytes()
        pdf_res = self.client.post(
            "/api/files/upload",
            files={"file": ("biology.pdf", pdf_bytes, "application/pdf")},
            data={"subject": "Biology", "topic": "Photosynthesis", "title": "Biology Notes"},
        )
        self.assertEqual(pdf_res.status_code, 200)
        pdf_mat = pdf_res.json()["material"]
        self.assertEqual(pdf_mat["file_type"], "pdf")
        self.assertEqual(pdf_mat["page_count"], 1)
        self.assertEqual(pdf_mat["processing_status"], "ready")

        # 6. List, search, preview, download
        listed = self.client.get("/api/files?q=Photosynthesis")
        self.assertEqual(listed.status_code, 200)
        self.assertTrue(any(m["id"] == pdf_mat["id"] for m in listed.json()["materials"]))

        detail = self.client.get(f"/api/files/{pdf_mat['id']}")
        self.assertEqual(detail.status_code, 200)
        self.assertIn("chloroplasts", detail.json()["chunks"][0]["content"].lower())

        dl = self.client.get(f"/api/files/{pdf_mat['id']}/download")
        self.assertEqual(dl.status_code, 200)
        self.assertTrue(dl.content.startswith(b"%PDF-"))

        # 7. Cross-user ownership isolation
        eve_client, eve_reg = self._register_and_login_client("Eve Reader", "eve_reader", "eve@example.com")
        try:
            self.assertEqual(eve_reg.status_code, 200)
            self.assertEqual(eve_client.get(f"/api/files/{pdf_mat['id']}").status_code, 404)
            self.assertEqual(eve_client.get(f"/api/files/{pdf_mat['id']}/download").status_code, 404)
            self.assertEqual(eve_client.delete(f"/api/files/{pdf_mat['id']}").status_code, 404)
        finally:
            eve_client.__exit__(None, None, None)

        # 8. Delete TXT material
        del_res = self.client.delete(f"/api/files/{txt_mat['id']}")
        self.assertEqual(del_res.status_code, 200)

    def test_08_gemini_error_transparency_and_v2_tutor_summarizer(self):
        # Unconfigured GEMINI_API_KEY returns transparent 503 error
        prev_key = os.environ.pop("GEMINI_API_KEY", None)
        try:
            unconf = self.client.post(
                "/api/tutor/ask",
                json={"message": "Explain photosynthesis", "explanation_mode": "beginner", "language": "en"},
            )
            self.assertEqual(unconf.status_code, 503)
            self.assertEqual(unconf.json()["detail"]["error_code"], "gemini_not_configured")
        finally:
            if prev_key is not None:
                os.environ["GEMINI_API_KEY"] = prev_key

        # Invalid JSON from Gemini raises 502 gemini_invalid_output
        async def _bad_json(*_args, **_kwargs):
            return "not valid json"

        with patch("backend.services.gemini_service.call_gemini_raw", side_effect=_bad_json):
            bad_out = self.client.post("/api/tutor/ask", json={"message": "Explain photosynthesis"})
            self.assertEqual(bad_out.status_code, 502)
            self.assertEqual(bad_out.json()["detail"]["error_code"], "gemini_invalid_output")

        # Get existing uploaded PDF material
        files_list = self.client.get("/api/files?q=Photosynthesis").json()["materials"]
        self.assertTrue(len(files_list) >= 1)
        mat_id = files_list[0]["id"]

        # Document-grounded Tutor Q&A + conversation history + Hindi language
        with patch("backend.services.gemini_service.call_gemini_raw", side_effect=_mock_call_gemini_raw):
            ask = self.client.post(
                "/api/tutor/ask",
                json={
                    "material_id": mat_id,
                    "subject": "Biology",
                    "topic": "Photosynthesis",
                    "message": "How does photosynthesis work?",
                    "explanation_mode": "step_by_step",
                    "language": "hi",
                },
            )
            self.assertEqual(ask.status_code, 200)
            body = ask.json()
            self.assertEqual(body["grounding_type"], "document_grounded")
            self.assertTrue(len(body["citations"]) >= 1)
            conv_id = body["conversation"]["id"]

            convs = self.client.get("/api/tutor/conversations")
            self.assertEqual(convs.status_code, 200)
            self.assertTrue(any(c["id"] == conv_id for c in convs.json()["conversations"]))

            conv_detail = self.client.get(f"/api/tutor/conversations/{conv_id}")
            self.assertEqual(conv_detail.status_code, 200)
            self.assertGreaterEqual(len(conv_detail.json()["messages"]), 2)

            # AI Summarizer: generate, get, regenerate, download
            sum_res = self.client.post(
                "/api/summaries/generate",
                json={"material_id": mat_id, "summary_type": "detailed", "language": "en"},
            )
            self.assertEqual(sum_res.status_code, 200)
            summary = sum_res.json()["summary"]
            self.assertTrue(len(summary["exam_notes"]) >= 1)

            regen = self.client.post(f"/api/summaries/{summary['id']}/regenerate")
            self.assertEqual(regen.status_code, 200)

            dl_md = self.client.get(f"/api/summaries/{summary['id']}/download?format=md")
            self.assertEqual(dl_md.status_code, 200)
            self.assertIn("Photosynthesis", dl_md.text)

    def test_09_practice_arena_planner_flashcards_analytics_and_bearer_auth(self):
        # Test Bearer token authentication (used by Android Retrofit client)
        login = self.client.post(
            "/api/auth/login",
            json={"email": "alice@example.com", "password": "Password123!"},
        )
        self.assertEqual(login.status_code, 200)
        token = login.json()["access_token"]
        bearer_headers = {"Authorization": f"Bearer {token}"}

        bearer_client = TestClient(app)
        bearer_client.__enter__()
        try:
            me = bearer_client.get("/api/auth/me", headers=bearer_headers)
            self.assertEqual(me.status_code, 200)
            self.assertEqual(me.json()["student"]["username"], "alice_test")

            with patch("backend.services.gemini_service.call_gemini_raw", side_effect=_mock_call_gemini_raw):
                # Practice Arena v2: server-stored quiz, answer keys hidden before submit
                gen = bearer_client.post(
                    "/api/quizzes/practice/generate",
                    headers=bearer_headers,
                    json={
                        "topic_tag": "Plant Biology",
                        "level": "Intermediate",
                        "question_type": "mixed",
                        "count": 3,
                        "time_limit_seconds": 300,
                    },
                )
                self.assertEqual(gen.status_code, 200)
                quiz = gen.json()
                for q in quiz["questions"]:
                    self.assertNotIn("correct_index", q)
                    self.assertNotIn("expected_answer", q)

                answers = []
                for q in quiz["questions"]:
                    if q["question_type"] == "mcq":
                        answers.append({"question_index": q["index"], "selected_index": 0})
                    else:
                        answers.append(
                            {
                                "question_index": q["index"],
                                "text_answer": "Chlorophyll converts light into glucose and oxygen.",
                            }
                        )

                sub = bearer_client.post(
                    "/api/quizzes/practice/submit",
                    headers=bearer_headers,
                    json={"quiz_id": quiz["quiz_id"], "duration_seconds": 45, "answers": answers},
                )
                self.assertEqual(sub.status_code, 200)
                self.assertGreater(sub.json()["xp_earned"], 0)

                hist = bearer_client.get("/api/quizzes/history", headers=bearer_headers)
                self.assertEqual(hist.status_code, 200)
                self.assertTrue(len(hist.json()["history"]) >= 1)

                # Revision Planner v2
                exam_date = (date.today() + timedelta(days=7)).isoformat()
                rev_gen = bearer_client.post(
                    "/api/planner/revision-plans/generate",
                    headers=bearer_headers,
                    json={
                        "title": "Midterm Bio Plan",
                        "exam_date": exam_date,
                        "daily_hours": 2.0,
                        "preferred_session_minutes": 45,
                        "topics": [
                            {
                                "subject": "Biology",
                                "chapters": ["Photosynthesis", "Cell Respiration"],
                                "difficulty": "medium",
                            }
                        ],
                    },
                )
                self.assertEqual(rev_gen.status_code, 200)
                rev_plan = rev_gen.json()["revision_plan"]
                self.assertGreaterEqual(len(rev_plan["tasks"]), 1)
                first_task = rev_plan["tasks"][0]
                self.assertLessEqual(first_task["duration_minutes"], 120)

                tog = bearer_client.patch(
                    f"/api/planner/revision-tasks/{first_task['id']}",
                    headers=bearer_headers,
                    json={"completed": True},
                )
                self.assertEqual(tog.status_code, 200)

                resched = bearer_client.post(
                    f"/api/planner/revision-plans/{rev_plan['id']}/reschedule",
                    headers=bearer_headers,
                )
                self.assertEqual(resched.status_code, 200)

                # Flashcards & SM-2 Spaced Repetition
                fc_gen = bearer_client.post(
                    "/api/flashcards/generate",
                    headers=bearer_headers,
                    json={"subject": "Biology", "topic": "Photosynthesis", "count": 2},
                )
                self.assertEqual(fc_gen.status_code, 200)
                cards = fc_gen.json()["flashcards"]
                self.assertGreaterEqual(len(cards), 2)

                rev = bearer_client.post(
                    f"/api/flashcards/{cards[0]['id']}/review",
                    headers=bearer_headers,
                    json={"rating": "easy"},
                )
                self.assertEqual(rev.status_code, 200)
                self.assertGreaterEqual(rev.json()["flashcard"]["interval_days"], 1)

                # Learning Analytics
                overview = bearer_client.get("/api/analytics/overview", headers=bearer_headers)
                self.assertEqual(overview.status_code, 200)
                ov_data = overview.json()
                self.assertIn("weekly_activity", ov_data)
                self.assertIn("flashcard_stats", ov_data)

                recs = bearer_client.post("/api/analytics/recommendations", headers=bearer_headers)
                self.assertEqual(recs.status_code, 200)
                self.assertTrue(len(recs.json()["recommendations"]) >= 1)
        finally:
            bearer_client.__exit__(None, None, None)

    def test_10_websockets_code_lab_and_study_arena(self):
        login = self.client.post(
            "/api/auth/login",
            json={"email": "alice@example.com", "password": "Password123!"},
        )
        token = login.json()["access_token"]

        # Unauthenticated WebSocket rejected (fresh client without session cookie)
        unauth_client = TestClient(app)
        unauth_client.__enter__()
        try:
            with self.assertRaises(Exception):
                with unauth_client.websocket_connect("/ws/code-lab/test-room"):
                    pass
        finally:
            unauth_client.__exit__(None, None, None)

        # Authenticated Code Lab WebSocket via query token
        with self.client.websocket_connect(f"/ws/code-lab/test-room?token={token}") as ws:
            hist_msg = ws.receive_json()
            self.assertEqual(hist_msg["type"], "history")
            members_msg = ws.receive_json()
            self.assertEqual(members_msg["type"], "room-members")

            ws.send_json({"type": "chat", "text": "Hello from Code Lab test!"})
            chat_evt = ws.receive_json()
            self.assertEqual(chat_evt["type"], "chat")
            self.assertEqual(chat_evt["text"], "Hello from Code Lab test!")

        # Verify SQLite persistence of Code Lab chat
        msgs = self.client.get("/api/code-lab/rooms/test-room/messages")
        self.assertEqual(msgs.status_code, 200)
        self.assertTrue(any(m["text"] == "Hello from Code Lab test!" for m in msgs.json()["messages"]))

        # Verify ICE config endpoint
        ice = self.client.get("/api/code-lab/ice-config")
        self.assertEqual(ice.status_code, 200)
        self.assertTrue(len(ice.json()["iceServers"]) >= 1)

        # Authenticated Study Arena WebSocket
        with patch("backend.services.gemini_service.call_gemini_raw", side_effect=_mock_call_gemini_raw):
            room_res = self.client.post(
                "/api/arena/rooms",
                json={"topic_tag": "Python", "level": "Beginner", "count": 3},
            )
            self.assertEqual(room_res.status_code, 200)
            room_code = room_res.json()["room"]["room_code"]

        with self.client.websocket_connect(f"/ws/arena/{room_code}?token={token}") as arena_ws:
            state_msg = arena_ws.receive_json()
            self.assertEqual(state_msg["type"], "room_state")
            self.assertEqual(state_msg["room"]["room_code"], room_code)

    def test_11_live_quiz_proctoring_and_admin_dashboard(self):
        # 1. Generate a practice quiz as a regular student
        with patch("backend.services.gemini_service.call_gemini_raw", side_effect=_mock_call_gemini_raw):
            quiz_res = self.client.post(
                "/api/quizzes/practice/generate",
                json={
                    "topic_tag": "Cellular Respiration",
                    "level": "Beginner",
                    "count": 2,
                    "question_type": "mixed",
                    "time_limit_seconds": 180,
                },
            )
            self.assertEqual(quiz_res.status_code, 200)
            quiz = quiz_res.json()

        # 2. Cannot start proctoring without webcam verification
        unverified = self.client.post(
            "/api/proctoring/sessions",
            json={"quiz_id": quiz["quiz_id"], "camera_verified": False},
        )
        self.assertEqual(unverified.status_code, 400)

        # 3. Start verified proctoring session
        start_res = self.client.post(
            "/api/proctoring/sessions",
            json={"quiz_id": quiz["quiz_id"], "camera_verified": True},
        )
        self.assertEqual(start_res.status_code, 200)
        session = start_res.json()["session"]
        session_id = session["id"]
        self.assertTrue(session["camera_verified"])
        self.assertEqual(session["warning_level"], "green")

        # 4. Log real proctoring events -> escalates green -> yellow -> red & flags for review
        events_to_log = [
            ("looking_away", 2.4, "Head turned away from screen."),
            ("no_face", 3.1, "Face left camera frame."),
            ("phone_detected", 1.5, "Mobile phone detected."),
            ("tab_switch", 1.0, "Switched browser tab."),
        ]
        last_session = None
        for ev_type, dur, details in events_to_log:
            ev_res = self.client.post(
                f"/api/proctoring/sessions/{session_id}/events",
                json={"event_type": ev_type, "duration_seconds": dur, "details": details},
            )
            self.assertEqual(ev_res.status_code, 200)
            last_session = ev_res.json()["session"]

        self.assertEqual(last_session["warning_count"], 4)
        self.assertEqual(last_session["suspicious_count"], 4)
        self.assertEqual(last_session["tab_switch_count"], 1)
        self.assertEqual(last_session["warning_level"], "red")
        self.assertTrue(last_session["flagged"])
        self.assertGreater(last_session["violation_score"], 45.0)

        # 5. Auto-save draft answers
        save_res = self.client.post(
            f"/api/proctoring/sessions/{session_id}/autosave",
            json={
                "answers": [
                    {"question_index": 0, "selected_index": 0, "text_answer": ""},
                    {"question_index": 1, "selected_index": None, "text_answer": "ATP"},
                ],
                "elapsed_seconds": 42,
            },
        )
        self.assertEqual(save_res.status_code, 200)
        self.assertEqual(save_res.json()["session"]["elapsed_seconds"], 42)

        # 6. Submit quiz and complete proctoring session
        with patch("backend.services.gemini_service.call_gemini_raw", side_effect=_mock_call_gemini_raw):
            submit_res = self.client.post(
                "/api/quizzes/practice/submit",
                json={
                    "quiz_id": quiz["quiz_id"],
                    "topic_tag": "Cellular Respiration",
                    "mode": "practice",
                    "duration_seconds": 55,
                    "answers": [
                        {"question_index": 0, "selected_index": 0, "text_answer": ""},
                        {"question_index": 1, "selected_index": None, "text_answer": "ATP"},
                    ],
                },
            )
            self.assertEqual(submit_res.status_code, 200)
            attempt_id = submit_res.json()["attempt_id"]

        done_res = self.client.post(
            f"/api/proctoring/sessions/{session_id}/complete",
            json={"attempt_id": attempt_id, "status": "completed"},
        )
        self.assertEqual(done_res.status_code, 200)
        self.assertEqual(done_res.json()["session"]["status"], "completed")
        self.assertEqual(done_res.json()["session"]["attempt_id"], attempt_id)

        # 7. Non-admin student is blocked from Admin Proctoring Dashboard
        forbidden = self.client.get("/api/proctoring/admin/attempts")
        self.assertEqual(forbidden.status_code, 403)

        # 8. Admin (alex@learnmate.ai) can inspect attempts, timeline, and save review
        admin_client = TestClient(app)
        admin_client.__enter__()
        try:
            login_res = admin_client.post(
                "/api/auth/login",
                json={"email": "alex@learnmate.ai", "password": "learnmate123"},
            )
            self.assertEqual(login_res.status_code, 200)
            self.assertTrue(login_res.json()["student"]["is_admin"])

            list_res = admin_client.get("/api/proctoring/admin/attempts?flagged_only=true")
            self.assertEqual(list_res.status_code, 200)
            attempts = list_res.json()["attempts"]
            self.assertTrue(any(a["session_id"] == session_id for a in attempts))

            detail_res = admin_client.get(f"/api/proctoring/admin/attempts/{session_id}")
            self.assertEqual(detail_res.status_code, 200)
            detail = detail_res.json()["attempt"]
            self.assertEqual(len(detail["events"]), 4)
            self.assertEqual(detail["status"], "completed")

            review_res = admin_client.patch(
                f"/api/proctoring/admin/attempts/{session_id}/review",
                json={"review_status": "cleared", "review_notes": "False positive lighting change."},
            )
            self.assertEqual(review_res.status_code, 200)
            self.assertEqual(review_res.json()["attempt"]["review_status"], "cleared")
        finally:
            admin_client.__exit__(None, None, None)

    def test_12_proctoring_15_threshold_lock_unlock_and_refresh_persistence(self):
        with patch("backend.services.gemini_service.call_gemini_raw", side_effect=_mock_call_gemini_raw):
            quiz_res = self.client.post(
                "/api/quizzes/practice/generate",
                json={
                    "topic_tag": "Photosynthesis",
                    "level": "Beginner",
                    "count": 2,
                    "question_type": "mcq",
                    "time_limit_seconds": 300,
                },
            )
            self.assertEqual(quiz_res.status_code, 200)
            quiz = quiz_res.json()

        start_res = self.client.post(
            "/api/proctoring/sessions",
            json={"quiz_id": quiz["quiz_id"], "camera_verified": True},
        )
        self.assertEqual(start_res.status_code, 200)
        session_id = start_res.json()["session"]["id"]

        # Technical camera interruption must NOT increment suspicious_count
        tech_res = self.client.post(
            f"/api/proctoring/sessions/{session_id}/events",
            json={"event_type": "camera_interrupted", "duration_seconds": 2.0, "details": "Temporary frame drop"},
        )
        self.assertEqual(tech_res.status_code, 200)
        self.assertEqual(tech_res.json()["session"]["suspicious_count"], 0)
        self.assertFalse(tech_res.json()["session"]["is_locked"])

        # Save draft answers and remaining timer before lock
        self.client.post(
            f"/api/proctoring/sessions/{session_id}/autosave",
            json={
                "answers": [{"question_index": 0, "selected_index": 1, "text_answer": ""}],
                "elapsed_seconds": 45,
                "remaining_seconds": 255,
            },
        )

        # Log 14 suspicious events -> must NOT lock yet
        for i in range(14):
            ev_res = self.client.post(
                f"/api/proctoring/sessions/{session_id}/events",
                json={"event_type": "looking_away", "duration_seconds": 2.5, "details": f"Detection #{i + 1}"},
            )
            self.assertEqual(ev_res.status_code, 200)
            sess = ev_res.json()["session"]
            self.assertEqual(sess["suspicious_count"], i + 1)
            self.assertFalse(sess["is_locked"])

        # 15th suspicious event -> MUST lock immediately
        lock_ev = self.client.post(
            f"/api/proctoring/sessions/{session_id}/events",
            json={"event_type": "phone_detected", "duration_seconds": 1.5, "details": "Mobile phone visible"},
        )
        self.assertEqual(lock_ev.status_code, 200)
        locked_sess = lock_ev.json()["session"]
        self.assertEqual(locked_sess["suspicious_count"], 15)
        self.assertTrue(locked_sess["is_locked"])
        self.assertEqual(locked_sess["lock_count"], 1)

        # Submitting while locked must be blocked with 423
        blocked_submit = self.client.post(
            "/api/quizzes/practice/submit",
            json={
                "quiz_id": quiz["quiz_id"],
                "topic_tag": "Photosynthesis",
                "mode": "practice",
                "duration_seconds": 45,
                "answers": [
                    {"question_index": 0, "selected_index": 1, "text_answer": ""},
                    {"question_index": 1, "selected_index": 0, "text_answer": ""},
                ],
            },
        )
        self.assertEqual(blocked_submit.status_code, 423)

        # Active session endpoint preserves lock, answers, and paused timer across page refresh
        active_res = self.client.get("/api/proctoring/sessions/active")
        self.assertEqual(active_res.status_code, 200)
        active_data = active_res.json()
        self.assertTrue(active_data["session"]["is_locked"])
        self.assertEqual(active_data["session"]["remaining_seconds"], 255)
        self.assertEqual(active_data["session"]["answers_draft"][0]["selected_index"], 1)

        # Manual unlock attempt WITHOUT 10s verified normal behavior must be denied (403)
        early_unlock = self.client.post(
            f"/api/proctoring/sessions/{session_id}/unlock",
            json={"details": "Attempted manual bypass"},
        )
        self.assertEqual(early_unlock.status_code, 403)

        # Normal heartbeat starts server recovery; abnormal heartbeat resets it
        hb_ok = self.client.post(
            f"/api/proctoring/sessions/{session_id}/heartbeat",
            json={
                "normal_behavior": True,
                "camera_connected": True,
                "face_count": 1,
                "face_status": "ok",
                "phone_visible": False,
                "tab_visible": True,
            },
        )
        self.assertEqual(hb_ok.status_code, 200)
        self.assertTrue(hb_ok.json()["is_normal"])

        hb_bad = self.client.post(
            f"/api/proctoring/sessions/{session_id}/heartbeat",
            json={
                "normal_behavior": True,
                "camera_connected": True,
                "face_count": 2,
                "face_status": "multiple_faces",
                "phone_visible": False,
                "tab_visible": True,
            },
        )
        self.assertEqual(hb_bad.status_code, 200)
        self.assertFalse(hb_bad.json()["is_normal"])
        self.assertEqual(hb_bad.json()["recovery_elapsed_seconds"], 0.0)

        # Verify 9.9s is still rejected (403), and >= 10.0s is authorized (200)
        with db.get_conn() as conn:
            nine_nine = (datetime.now(timezone.utc) - timedelta(seconds=9.9)).strftime("%Y-%m-%d %H:%M:%S.%f")
            twelve_ago = (datetime.now(timezone.utc) - timedelta(seconds=12.0)).strftime("%Y-%m-%d %H:%M:%S.%f")
            conn.execute(
                "UPDATE proctor_sessions SET locked_at = ?, recovery_started_at = ? WHERE id = ?",
                (twelve_ago, nine_nine, session_id),
            )
        almost_unlock = self.client.post(f"/api/proctoring/sessions/{session_id}/unlock", json={})
        self.assertEqual(almost_unlock.status_code, 403)

        with db.get_conn() as conn:
            ten_one = (datetime.now(timezone.utc) - timedelta(seconds=10.2)).strftime("%Y-%m-%d %H:%M:%S.%f")
            conn.execute(
                "UPDATE proctor_sessions SET recovery_started_at = ? WHERE id = ?",
                (ten_one, session_id),
            )

        # Unlock after verified normal behavior -> suspicious_count stays 15 (not reset)
        unlock_res = self.client.post(
            f"/api/proctoring/sessions/{session_id}/unlock",
            json={"details": "Normal behavior confirmed for 10 continuous seconds."},
        )
        self.assertEqual(unlock_res.status_code, 200)
        unlocked_sess = unlock_res.json()["session"]
        self.assertFalse(unlocked_sess["is_locked"])
        self.assertEqual(unlocked_sess["suspicious_count"], 15)

        # New suspicious event after unlock -> re-locks immediately at 16
        relock_res = self.client.post(
            f"/api/proctoring/sessions/{session_id}/events",
            json={"event_type": "tab_switch", "duration_seconds": 1.0, "details": "Tab switched after unlock"},
        )
        self.assertEqual(relock_res.status_code, 200)
        relocked = relock_res.json()["session"]
        self.assertEqual(relocked["suspicious_count"], 16)
        self.assertTrue(relocked["is_locked"])
        self.assertEqual(relocked["lock_count"], 2)

        # Authorize second unlock via 10s normal recovery
        with db.get_conn() as conn:
            ten_two = (datetime.now(timezone.utc) - timedelta(seconds=10.2)).strftime("%Y-%m-%d %H:%M:%S.%f")
            conn.execute(
                "UPDATE proctor_sessions SET locked_at = ?, recovery_started_at = ? WHERE id = ?",
                (ten_two, ten_two, session_id),
            )
        unlock2 = self.client.post(f"/api/proctoring/sessions/{session_id}/unlock", json={})
        self.assertEqual(unlock2.status_code, 200)

        hist_res = self.client.get(f"/api/proctoring/sessions/{session_id}")
        event_types = [e["event_type"] for e in hist_res.json()["events"]]
        self.assertEqual(event_types.count("quiz_locked"), 2)
        self.assertEqual(event_types.count("quiz_unlocked"), 2)

        # Now submission succeeds
        with patch("backend.services.gemini_service.call_gemini_raw", side_effect=_mock_call_gemini_raw):
            ok_submit = self.client.post(
                "/api/quizzes/practice/submit",
                json={
                    "quiz_id": quiz["quiz_id"],
                    "topic_tag": "Photosynthesis",
                    "mode": "practice",
                    "duration_seconds": 60,
                    "answers": [
                        {"question_index": 0, "selected_index": 1, "text_answer": ""},
                        {"question_index": 1, "selected_index": 0, "text_answer": ""},
                    ],
                },
            )
            self.assertEqual(ok_submit.status_code, 200)
            self.client.post(
                f"/api/proctoring/sessions/{session_id}/complete",
                json={"attempt_id": ok_submit.json()["attempt_id"], "status": "completed"},
            )

    def test_13_proctoring_security_isolation_and_concurrency(self):
        from concurrent.futures import ThreadPoolExecutor

        with patch("backend.services.gemini_service.call_gemini_raw", side_effect=_mock_call_gemini_raw):
            quiz_res = self.client.post(
                "/api/quizzes/practice/generate",
                json={"topic_tag": "Concurrency", "level": "Beginner", "count": 1, "question_type": "mcq"},
            )
            quiz_id = quiz_res.json()["quiz_id"]

        start_res = self.client.post(
            "/api/proctoring/sessions",
            json={"quiz_id": quiz_id, "camera_verified": True},
        )
        session_id = start_res.json()["session"]["id"]

        # Another student cannot access, lock, unlock, or log events to this session
        other = TestClient(app)
        other.__enter__()
        try:
            reg = other.post(
                "/api/auth/register",
                json={
                    "name": "Intruder",
                    "username": "intruder_sec",
                    "email": "intruder_sec@example.com",
                    "password": "password123",
                },
            )
            self.assertEqual(reg.status_code, 200)
            self.assertEqual(other.get(f"/api/proctoring/sessions/{session_id}").status_code, 404)
            self.assertEqual(
                other.post(
                    f"/api/proctoring/sessions/{session_id}/events",
                    json={"event_type": "no_face", "duration_seconds": 1.0},
                ).status_code,
                404,
            )
            self.assertEqual(other.post(f"/api/proctoring/sessions/{session_id}/unlock", json={}).status_code, 404)
        finally:
            other.__exit__(None, None, None)

        # Fire 16 concurrent suspicious events -> atomic count == 16, lock_count == 1 (no duplicate locks)
        def send_ev(idx: int):
            return self.client.post(
                f"/api/proctoring/sessions/{session_id}/events",
                json={"event_type": "looking_away", "duration_seconds": 2.0, "details": f"Concurrent {idx}"},
            ).status_code

        with ThreadPoolExecutor(max_workers=6) as pool:
            statuses = list(pool.map(send_ev, range(16)))
        self.assertTrue(all(s == 200 for s in statuses))

        sess = self.client.get(f"/api/proctoring/sessions/{session_id}").json()
        self.assertEqual(sess["session"]["suspicious_count"], 16)
        self.assertTrue(sess["session"]["is_locked"])
        self.assertEqual(sess["session"]["lock_count"], 1)
        self.assertEqual(sum(1 for e in sess["events"] if e["event_type"] == "quiz_locked"), 1)

        # Duplicate explicit lock call stays idempotent
        dup_lock = self.client.post(f"/api/proctoring/sessions/{session_id}/lock", json={"reason": "Duplicate"})
        self.assertEqual(dup_lock.status_code, 200)
        self.assertEqual(dup_lock.json()["session"]["lock_count"], 1)


if __name__ == "__main__":
    unittest.main()
