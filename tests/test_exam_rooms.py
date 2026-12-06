import base64
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

_TEST_DB = Path(tempfile.gettempdir()) / "learnmate_exam_rooms_test.db"
_TEST_UPLOADS = Path(tempfile.gettempdir()) / "learnmate_exam_rooms_uploads"
os.environ["LEARNMATE_DB_PATH"] = str(_TEST_DB)
os.environ["LEARNMATE_UPLOAD_DIR"] = str(_TEST_UPLOADS)
os.environ["LEARNMATE_AI_RATE_LIMIT_PER_MIN"] = "0"

from backend import db  # noqa: E402
from backend.main import app  # noqa: E402


async def _mock_gemini_quiz(prompt: str, **kwargs) -> str:
    return json.dumps(
        {
            "questions": [
                {
                    "question_type": "mcq",
                    "question": "Which data structure uses LIFO?",
                    "options": ["Queue", "Stack", "Heap", "Graph"],
                    "correct_index": 1,
                    "expected_answer": "",
                    "key_points": [],
                    "explanation": "Stack is Last-In-First-Out.",
                    "source_reference": "Notes",
                }
            ]
        }
    )


class ExamRoomsAndTerminationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if _TEST_DB.exists():
            _TEST_DB.unlink()
        db.init_db()
        cls.cm = TestClient(app)
        cls.admin_client = cls.cm.__enter__()
        res = cls.admin_client.post(
            "/api/auth/register",
            json={
                "name": "Exam Admin",
                "username": "exam_admin_user",
                "email": "exam_admin@example.com",
                "password": "Password123!",
            },
        )
        assert res.status_code == 200, res.text
        cls.admin_user = res.json()["student"]
        with db.get_conn() as conn:
            conn.execute("UPDATE students SET is_admin = 1 WHERE id = ?", (cls.admin_user["id"],))

        # Create two regular student clients
        cls.student1_client = TestClient(app)
        r1 = cls.student1_client.post(
            "/api/auth/register",
            json={
                "name": "Student One",
                "username": "student_one_exam",
                "email": "student1_exam@example.com",
                "password": "Password123!",
            },
        )
        assert r1.status_code == 200, r1.text
        cls.student1 = r1.json()["student"]

        cls.student2_client = TestClient(app)
        r2 = cls.student2_client.post(
            "/api/auth/register",
            json={
                "name": "Student Two",
                "username": "student_two_exam",
                "email": "student2_exam@example.com",
                "password": "Password123!",
            },
        )
        assert r2.status_code == 200, r2.text
        cls.student2 = r2.json()["student"]

    @classmethod
    def tearDownClass(cls):
        cls.cm.__exit__(None, None, None)

    def test_01_admin_create_independent_and_existing_quiz_rooms(self):
        # Non-admin cannot create exam room
        denied = self.student1_client.post(
            "/api/exam-rooms",
            json={
                "title": "Unauthorized Exam",
                "source_type": "independent",
                "questions": [
                    {
                        "question_type": "mcq",
                        "question": "2+2?",
                        "options": ["3", "4", "5", "6"],
                        "correct_index": 1,
                    }
                ],
            },
        )
        self.assertEqual(denied.status_code, 403)

        # Admin creates an independent exam room
        create_res = self.admin_client.post(
            "/api/exam-rooms",
            json={
                "title": "CS101 Midterm",
                "description": "Proctored midterm",
                "instructions": "No phones or tab switching.",
                "source_type": "independent",
                "topic_tag": "Algorithms",
                "difficulty": "Intermediate",
                "duration_minutes": 45,
                "proctoring_enabled": True,
                "require_webcam": True,
                "questions": [
                    {
                        "question_type": "mcq",
                        "question": "Time complexity of binary search?",
                        "options": ["O(n)", "O(log n)", "O(n^2)", "O(1)"],
                        "correct_index": 1,
                        "explanation": "Binary search halves the search space.",
                    }
                ],
            },
        )
        self.assertEqual(create_res.status_code, 200, create_res.text)
        room = create_res.json()["room"]
        self.assertEqual(room["status"], "lobby")
        self.assertTrue(room["room_code"].startswith("EX"))
        self.assertEqual(room["question_count"], 1)

        # Admin converts an existing generated quiz into an exam room
        with patch("backend.services.gemini_service.call_gemini_raw", side_effect=_mock_gemini_quiz):
            quiz_res = self.admin_client.post(
                "/api/quizzes/practice/generate",
                json={"topic_tag": "Stacks", "level": "Beginner", "count": 1, "question_type": "mcq"},
            )
            self.assertEqual(quiz_res.status_code, 200)
            quiz_id = quiz_res.json()["quiz_id"]

        src_res = self.admin_client.get("/api/exam-rooms/admin/source-quizzes")
        self.assertEqual(src_res.status_code, 200)
        self.assertTrue(any(q["id"] == quiz_id for q in src_res.json()["generated_quizzes"]))

        conv_res = self.admin_client.post(
            "/api/exam-rooms",
            json={
                "title": "Converted Stacks Exam",
                "source_type": "existing_quiz",
                "source_quiz_id": quiz_id,
                "duration_minutes": 20,
            },
        )
        self.assertEqual(conv_res.status_code, 200, conv_res.text)
        self.assertEqual(conv_res.json()["room"]["source_type"], "existing_quiz")
        self.assertEqual(conv_res.json()["room"]["question_count"], 1)

    def test_02_lobby_proctoring_evidence_15_lock_and_3_lock_auto_termination(self):
        create_res = self.admin_client.post(
            "/api/exam-rooms",
            json={
                "title": "Auto Termination Exam",
                "instructions": "Stay focused on screen.",
                "source_type": "independent",
                "duration_minutes": 30,
                "proctoring_enabled": True,
                "require_webcam": True,
                "questions": [
                    {
                        "question_type": "mcq",
                        "question": "Capital of France?",
                        "options": ["Berlin", "Madrid", "Paris", "Rome"],
                        "correct_index": 2,
                    }
                ],
            },
        )
        self.assertEqual(create_res.status_code, 200)
        code = create_res.json()["room"]["room_code"]

        # Student 1 joins lobby
        join_res = self.student1_client.post("/api/exam-rooms/join", json={"room_code": code})
        self.assertEqual(join_res.status_code, 200)
        self.assertEqual(join_res.json()["attempt"]["status"], "waiting")

        # Student cannot see correct_index
        view_res = self.student1_client.get(f"/api/exam-rooms/{code}")
        self.assertEqual(view_res.status_code, 200)
        self.assertNotIn("correct_index", view_res.json()["room"]["questions"][0])

        # Cannot start attempt while in lobby
        early_start = self.student1_client.post(
            f"/api/exam-rooms/{code}/start-attempt",
            json={"camera_verified": True},
        )
        self.assertEqual(early_start.status_code, 400)

        # Admin starts exam
        start_room = self.admin_client.post(f"/api/exam-rooms/{code}/start")
        self.assertEqual(start_room.status_code, 200)
        self.assertEqual(start_room.json()["room"]["status"], "active")

        # Student 1 starts attempt with webcam verification
        start_att = self.student1_client.post(
            f"/api/exam-rooms/{code}/start-attempt",
            json={"camera_verified": True},
        )
        self.assertEqual(start_att.status_code, 200, start_att.text)
        session_id = start_att.json()["proctor_session"]["id"]

        # Log event with screenshot evidence
        fake_jpg = base64.b64encode(b"\xff\xd8\xff\xe0MOCKJPEGDATA").decode("ascii")
        ev_with_img = self.student1_client.post(
            f"/api/proctoring/sessions/{session_id}/events",
            json={
                "event_type": "looking_away",
                "duration_seconds": 3.0,
                "details": "Looked away #1",
                "screenshot_base64": f"data:image/jpeg;base64,{fake_jpg}",
            },
        )
        self.assertEqual(ev_with_img.status_code, 200)
        ev_id = ev_with_img.json()["event"]["id"]
        self.assertTrue(ev_with_img.json()["event"]["has_evidence"])

        # Admin can fetch evidence, student 2 cannot
        adm_ev = self.admin_client.get(f"/api/proctoring/evidence/{ev_id}")
        self.assertEqual(adm_ev.status_code, 200)
        self.assertEqual(adm_ev.content, b"\xff\xd8\xff\xe0MOCKJPEGDATA")
        other_ev = self.student2_client.get(f"/api/proctoring/evidence/{ev_id}")
        self.assertEqual(other_ev.status_code, 403)

        # Log 14 more suspicious events -> 15th triggers Lock #1
        for i in range(13):
            r = self.student1_client.post(
                f"/api/proctoring/sessions/{session_id}/events",
                json={"event_type": "looking_away", "duration_seconds": 2.0, "details": f"Event {i+2}"},
            )
            self.assertEqual(r.status_code, 200)
            self.assertFalse(r.json()["session"]["is_locked"])

        lock1 = self.student1_client.post(
            f"/api/proctoring/sessions/{session_id}/events",
            json={"event_type": "phone_detected", "duration_seconds": 1.5, "details": "Phone #15"},
        )
        self.assertEqual(lock1.status_code, 200)
        self.assertTrue(lock1.json()["session"]["is_locked"])
        self.assertEqual(lock1.json()["session"]["lock_count"], 1)
        self.assertFalse(lock1.json()["session"]["is_terminated"])

        # Submitting while locked is blocked (423)
        sub_locked = self.student1_client.post(
            f"/api/exam-rooms/{code}/submit",
            json={"answers": [{"question_index": 0, "selected_index": 2}], "duration_seconds": 60},
        )
        self.assertEqual(sub_locked.status_code, 423)

        # Admin unlocks -> lock_count preserved at 1
        u1 = self.admin_client.post(
            f"/api/exam-rooms/{code}/students/{self.student1['id']}/unlock",
            json={"reason": "Warning issued"},
        )
        self.assertEqual(u1.status_code, 200)
        self.assertFalse(u1.json()["session"]["is_locked"])
        self.assertEqual(u1.json()["session"]["lock_count"], 1)

        # Next suspicious event triggers Lock #2
        lock2 = self.student1_client.post(
            f"/api/proctoring/sessions/{session_id}/events",
            json={"event_type": "tab_switch", "duration_seconds": 1.0, "details": "Tab switch lock 2"},
        )
        self.assertEqual(lock2.status_code, 200)
        self.assertTrue(lock2.json()["session"]["is_locked"])
        self.assertEqual(lock2.json()["session"]["lock_count"], 2)
        self.assertFalse(lock2.json()["session"]["is_terminated"])

        # Admin unlocks again -> lock_count preserved at 2
        u2 = self.admin_client.post(
            f"/api/exam-rooms/{code}/students/{self.student1['id']}/unlock",
            json={"reason": "Final warning"},
        )
        self.assertEqual(u2.status_code, 200)
        self.assertEqual(u2.json()["session"]["lock_count"], 2)

        # 3rd lock -> AUTOMATIC TERMINATION
        lock3 = self.student1_client.post(
            f"/api/proctoring/sessions/{session_id}/events",
            json={"event_type": "multiple_faces", "duration_seconds": 2.0, "details": "Multiple faces lock 3"},
        )
        self.assertEqual(lock3.status_code, 200)
        s3 = lock3.json()["session"]
        self.assertEqual(s3["lock_count"], 3)
        self.assertTrue(s3["is_terminated"])
        self.assertEqual(s3["termination_type"], "auto_ai_proctoring")

        # Cannot unlock, log events, or submit after termination
        unlock_after = self.admin_client.post(
            f"/api/exam-rooms/{code}/students/{self.student1['id']}/unlock",
            json={"reason": "Try unlock"},
        )
        self.assertEqual(unlock_after.status_code, 403)

        sub_after = self.student1_client.post(
            f"/api/exam-rooms/{code}/submit",
            json={"answers": [{"question_index": 0, "selected_index": 2}], "duration_seconds": 90},
        )
        self.assertEqual(sub_after.status_code, 403)

        ev_after = self.student1_client.post(
            f"/api/proctoring/sessions/{session_id}/events",
            json={"event_type": "looking_away", "duration_seconds": 1.0},
        )
        self.assertEqual(ev_after.status_code, 403)

    def test_03_admin_manual_termination_based_on_ai_proctoring(self):
        create_res = self.admin_client.post(
            "/api/exam-rooms",
            json={
                "title": "Manual Termination Exam",
                "source_type": "independent",
                "duration_minutes": 30,
                "proctoring_enabled": True,
                "require_webcam": False,
                "questions": [
                    {
                        "question_type": "mcq",
                        "question": "HTTP 403 means?",
                        "options": ["OK", "Not Found", "Forbidden", "Server Error"],
                        "correct_index": 2,
                    }
                ],
            },
        )
        self.assertEqual(create_res.status_code, 200)
        code = create_res.json()["room"]["room_code"]

        self.admin_client.post(f"/api/exam-rooms/{code}/start")
        self.student2_client.post("/api/exam-rooms/join", json={"room_code": code})
        start_att = self.student2_client.post(
            f"/api/exam-rooms/{code}/start-attempt",
            json={"camera_verified": True},
        )
        self.assertEqual(start_att.status_code, 200)
        session_id = start_att.json()["proctor_session"]["id"]

        # Log a high-severity AI proctoring event
        self.student2_client.post(
            f"/api/proctoring/sessions/{session_id}/events",
            json={"event_type": "phone_detected", "duration_seconds": 4.0, "details": "Phone clearly visible"},
        )

        # Admin checks live monitor
        mon = self.admin_client.get(f"/api/exam-rooms/{code}/monitor")
        self.assertEqual(mon.status_code, 200)
        students = mon.json()["students"]
        self.assertEqual(len(students), 1)
        self.assertEqual(students[0]["suspicious_count"], 1)

        # Admin manually terminates Student 2 based on AI proctoring
        term_res = self.admin_client.post(
            f"/api/exam-rooms/{code}/students/{self.student2['id']}/terminate",
            json={"reason": "Confirmed mobile phone usage via AI proctoring"},
        )
        self.assertEqual(term_res.status_code, 200, term_res.text)
        self.assertTrue(term_res.json()["attempt"]["is_terminated"])
        self.assertEqual(term_res.json()["attempt"]["termination_type"], "admin_manual")
        self.assertTrue(term_res.json()["session"]["is_terminated"])

        # Student 2 cannot submit or restart
        sub_res = self.student2_client.post(
            f"/api/exam-rooms/{code}/submit",
            json={"answers": [{"question_index": 0, "selected_index": 2}], "duration_seconds": 20},
        )
        self.assertEqual(sub_res.status_code, 403)

        restart_res = self.student2_client.post(
            f"/api/exam-rooms/{code}/start-attempt",
            json={"camera_verified": True},
        )
        self.assertEqual(restart_res.status_code, 403)


if __name__ == "__main__":
    unittest.main()
