# LearnMate AI 2.0 — Project Audit & Upgrade Plan

**Audit Date:** 2026-12-05  
**Workspace:** `work_lm/`  
**Target:** Upgrade existing **LearnMate AI** into **LearnMate AI 2.0 — Your Personal AI Learning Companion** (Web + Shared FastAPI Backend + Native Kotlin Android App).

---

## 1. Existing Project Inventory (Verified)

### Backend (`backend/`)
- `backend/__init__.py`
- `backend/db.py` (1,187 lines): SQLite initialization (`learnmate.db` or `LEARNMATE_DB_PATH`), bcrypt password hashing, SHA-256 hashed session tokens (`sessions` table with 7-day TTL), student migrations (`_migrate_students_table`, `_migrate_existing_accounts`), starter plan seeding (`seed_starter_plan_for_student`), XP awarding with idempotent `reference_key`, weak/strong topic analytics from `quiz_attempts`, global/friends leaderboards, friend search/requests/friendships, Study Arena room state & finalization.
- `backend/ai_service.py` (232 lines): `.env` loader, `get_ai_status()`, HTTPX-based Gemini `generateContent` REST client (`_call_gemini`), plus `generate_learning_plan`, `generate_quiz`, and `generate_tutor_reply` with silent `demo_fallback` responses.
- `backend/main.py` (1,544 lines): FastAPI app with `lifespan` calling `db.init_db()`, static mount `/static` -> `frontend/`, HTML routes (`/`, `/login`, `/signup`, `/code-lab/`), auth endpoints (`/api/auth/register`, `/api/auth/login`, `/api/auth/logout`, `/api/auth/me`), progress & profile (`/api/progress`, `/api/student`), learning plans & modules (`/api/plans`, `/api/plans/{plan_id}`, `/api/modules/{module_id}`), AI tutor (`/api/tutor/chat`), quizzes (`/api/quizzes/generate`, `/api/quizzes/submit`, `/api/weak-topics`), planner (`/api/planner/tasks`), leaderboard (`/api/leaderboard`), friends (`/api/friends/*`), Study Arena REST + WebSocket (`/api/arena/rooms/*`, `/ws/arena/{room_code}`), and Collaborative Code Lab endpoint + WebSocket (`/api/code-lab/me`, `/ws/code-lab/{room_code}`).

### Frontend (`frontend/`)
- `frontend/index.html`, `frontend/login.html`, `frontend/signup.html`
- `frontend/api.js` (96 lines): Fetch wrapper with 401 redirect to `/login` and endpoint bindings.
- `frontend/components.js` (241 lines): `escapeHtml`, `showToast`, stat card, circular progress SVG, `mountQuizRunner`.
- `frontend/app.js` (2,100 lines): Vanilla ES module SPA with views: `dashboard`, `learn`, `tests`, `planner`, `arena`, `friends`, `leaderboard`, `progress`, plus light/dark/system theme switcher and responsive sidebar.
- `frontend/styles.css` (1,909 lines): Midnight purple & light/dark theme tokens and component styling.
- `frontend/code-lab/`: Preserved H9/Monaco editor (`vendor/vs/`, `vendor/h9-collab.bundle.js`, `js/app.js`, `js/collab.js`, `js/editor.js`, `js/file-tree.js`, `js/runner.js`, `js/simulation.js`, `js/terminal.js`, `js/code-lab-room.js`, `css/style.css`, `index.html`, `manifest.json`).

### Tests & Config
- `tests/test_api.py` (384 lines): 6 `unittest` integration tests covering auth blocking, registration/login/logout/bcrypt, plans/modules/tutor + ownership isolation, quiz -> weak topics -> planner recommendations, friends workflow + Study Arena challenge, and legacy DB migration. Baseline run passed (`Ran 6 tests in 2.631s`).
- `requirements.txt`: `fastapi`, `uvicorn[standard]`, `httpx`, `bcrypt`.
- `.env.example`, `.gitignore`, `README-UPGRADE.txt`, `README-COLLABORATIVE-CODE-LAB.txt`, `README-CODE-LAB-FIXES.txt`.

### Existing SQLite Tables
1. `students`
2. `sessions`
3. `friend_requests`
4. `friendships`
5. `learning_plans`
6. `modules`
7. `chat_messages`
8. `quiz_attempts`
9. `study_tasks`
10. `xp_events`
11. `arena_rooms`
12. `arena_room_players`
13. `arena_room_answers`
14. `arena_invites`

---

## 2. Environment & Dependency Findings

- **Python:** 3.13.15 installed.
- **Database:** No pre-existing `learnmate.db` file in workspace (fresh DB will be created on first startup, while migration logic must safely upgrade any existing DB).
- **Backup:** Full pre-upgrade snapshot copied to conversation scratch directory before edits.
- **Gemini Credentials:** `.env` file is not present in workspace (`GEMINI_API_KEY` is currently unset). Real Gemini calls will be guarded and clearly reported as unconfigured until a valid key is supplied in `.env`.
- **Android Build Environment:** `java.exe` (Java 26) is installed, but `ANDROID_HOME`, `ANDROID_SDK_ROOT`, `gradle`, and `adb` are not installed on this machine. The complete native Kotlin Jetpack Compose Android project (`android/`) will be authored with proper Gradle/Kotlin/Compose configuration and wrapper, and build status will be reported honestly.

---

## 3. Incomplete Functionality, Gaps & Risks

### AI Reliability & Security Gaps
1. **Silent Demo Fallbacks:** `backend/ai_service.py` catches all exceptions and silently returns hardcoded `demo_fallback` content as if it were generated output, without reporting API errors, quota/rate limits (HTTP 429), timeouts, or unconfigured keys transparently.
2. **Missing Schema Validation on AI Outputs:** Gemini JSON outputs are parsed ad-hoc without Pydantic validation, and there is no prompt-injection boundary for untrusted uploaded document text.
3. **No Rate Limiting:** Expensive AI endpoints have no per-user rate limiting.

### Missing Core PS-HN-17 Learning Features
4. **Smart Study Vault & PDF/TXT Extraction:** No document upload, 10 MB validation, magic-byte/content validation, `PyMuPDF` page-wise extraction, scanned-PDF detection, chunking with page citations, storage abstraction, or document search/preview/deletion.
5. **Document-Grounded AI Tutor:** Existing `/api/tutor/chat` is tied strictly to `learning_plans`, has no document chunk retrieval, no explanation modes (simple, step-by-step, real-world example, beginner, exam-oriented), no source/page citations, no multilingual (English/Hindi) support, and no clear distinction between document-grounded vs. general vs. unanswerable queries.
6. **AI Summarizer:** No full/chapter/short/detailed summarization, no definitions/key points/formulas/exam notes extraction, no map-reduce chunked summarization for large documents, and no save/regenerate/download flow.
7. **Practice Arena Server-Side Integrity:** `POST /api/quizzes/submit` currently trusts client-submitted `questions` (including `correct_index`!). We must preserve backward compatibility for existing tests/clients while introducing server-stored `generated_quizzes` and `generated_questions` so answer keys are verified server-side, plus supporting short-answer/descriptive questions, timed practice, and quiz history.
8. **AI Revision Planner:** Existing `study_tasks` are manual flat items. Missing exam-date-aware schedule generation, daily study hour constraints (never exceeding user availability), weekly calendar view, and rescheduling incomplete tasks.
9. **Flashcards & Spaced Repetition:** Missing AI flashcard generation, SM-2-style spaced repetition scheduling (`next_review_at`, `ease_factor`, `interval_days`), and review history.
10. **Learning Analytics:** Existing `/api/progress` lacks learning streaks, weekly activity series, subject/chapter completion metrics, and grounded study recommendations.

### Cross-Platform & Collaborative Code Lab Gaps
11. **Mobile Bearer Token Return:** `_extract_token` already supports `Authorization: Bearer <token>`, and `sessions` works across platforms, but `/api/auth/login` and `/api/auth/register` only set the HTTP-only cookie without returning `access_token` in JSON for Android Retrofit clients.
12. **Code Lab Persistence & WebRTC Signaling:**
    - `code_lab_history` is purely in-memory (`dict` in `main.py`), cleared on server restart.
    - `WebSocket` endpoints (`/ws/arena/{room_code}` and `/ws/code-lab/{room_code}`) only check cookies (`websocket.cookies.get`) and fail if a client passes a Bearer token or query token.
    - `code-lab-room.js` hardcodes public STUN servers with no backend-provided ICE/TURN configuration endpoint.
    - `Add from Friends` in Code Lab only copies a URL rather than creating persistent room invites if desired (we can add `/api/code-lab/invites` + preserve URL sharing).
13. **Web Navigation & Design Upgrade:** Missing views for Smart Study Vault, AI Summarizer, Flashcards, Learning Analytics, Profile & Settings, and upgraded Dashboard/Practice Arena/AI Revision Planner.

---

## 4. Implementation Plan (Phased Execution)

- **Phase 1:** Audit & backup (Done).
- **Phase 2:** Modularize backend (`backend/services/`, `backend/routers/`, `backend/schemas/`), add safe SQLite migrations for all 12+ new tables (`study_materials`, `document_chunks`, `summaries`, `ai_conversations`, `ai_messages`, `generated_quizzes`, `generated_questions`, `revision_plans`, `revision_tasks`, `flashcards`, `flashcard_reviews`, `learning_progress`, `code_lab_messages`), add auth Bearer token in login/register JSON, rate limiter, CORS, and overhaul `gemini_service.py` / `ai_service.py` with Pydantic validation, timeouts, bounded retries, transparent error reporting, and explicit offline fallback labeling.
- **Phase 3:** Implement `storage_service.py`, `pdf_service.py` (PyMuPDF page-wise extraction, scanned PDF detection, chunking), `document_service.py`, `retrieval_service.py`, and `/api/files/*` endpoints.
- **Phase 4:** Upgrade AI Personal Tutor (`/api/tutor/*`) with document/topic Q&A, conversation history, explanation modes, citations, Hindi/English support, and prompt-injection hardening.
- **Phase 5:** Implement AI Summarizer (`/api/summaries/*`) with section-wise map-reduce summarization, structured outputs (short, detailed, chapter-wise, definitions, key points, formulas, exam notes), save, regenerate, and markdown/text download.
- **Phase 6:** Upgrade Practice Arena (`/api/quizzes/*`) with server-side answer key storage (`generated_quizzes`/`generated_questions`), MCQ + short-answer + descriptive questions, document-grounded generation, timed quizzes, quiz history, while preserving existing `/api/quizzes/generate`, `/api/quizzes/submit`, XP, and Study Arena multiplayer rooms.
- **Phase 7:** Implement AI Revision Planner (`/api/planner/*`) with exam-date scheduling respecting daily hours, daily/weekly calendar views, reschedule incomplete tasks, and AI schedule regeneration, preserving existing `study_tasks`.
- **Phase 8:** Implement Flashcards & Spaced Repetition (`/api/flashcards/*`) and real Learning Analytics (`/api/analytics/*`).
- **Phase 9:** Upgrade Web Frontend (`index.html`, `styles.css`, `api.js`, `components.js`, `app.js`, modular view helpers) with all 12 navigation items, Midnight Navy & Purple Light/Dark design system, loading skeletons, empty/error states, and real data.
- **Phase 10 & 11:** Build complete Native Android Application (`android/`) using Kotlin, Jetpack Compose, Material 3, Retrofit/OkHttp, Coroutines, ViewModel, Repository, DataStore, and native file picker (`ActivityResultContracts.OpenDocument`) connected to the shared FastAPI backend.
- **Phase 12:** Repair and enhance Code Lab (persistent room chat in SQLite, backend ICE/TURN config endpoint `/api/code-lab/ice-config`, WebSocket auth via cookie or token, preserve Monaco + H9 bundle) and verify Friends & Study Arena.
- **Phase 13 & 14:** Expand `tests/test_api.py` (using mocked Gemini responses + full coverage of all new features, ownership isolation, migrations, and WebSockets), run full test suite, verify live server endpoints, and write `README.md` with Windows setup, deployment, Android build, and hackathon demo instructions.
