# LearnMate AI 2.0 — Your Personal AI Learning Companion

**Upload Your Notes. Understand Every Concept. Learn Smarter.**

LearnMate AI 2.0 is a full-stack, cross-platform AI learning platform featuring a **responsive web application**, a **shared FastAPI + SQLite backend**, **Google Gemini AI integration**, and a **native Kotlin Jetpack Compose Android application**.

---

## Key Features

### 1. Smart Study Vault
- Upload PDF and TXT study materials (up to 10 MB per file) with magic-byte and UTF-8 validation.
- Page-wise PDF text extraction using PyMuPDF (`fitz`), scanned-PDF detection, and overlapping chunk indexing.
- Document preview, subject/topic organization, search, download, and strict per-student ownership isolation.

### 2. Gemini AI Personal Tutor
- Document-grounded Q&A using retrieved chunks from the student's Study Vault, plus general concept explanations.
- Multiple explanation modes: `simple`, `step_by_step`, `real_world`, `beginner`, and `exam_oriented`.
- English (`en`) and Hindi (`hi`) support, source/page citations, follow-up questions, and persistent conversation history.
- Prompt-injection boundary (`<untrusted_study_material>`) and transparent error reporting (no silent fake AI responses).

### 3. AI Summarizer
- Generate `short`, `detailed`, `chapter_wise`, `exam_notes`, and `full` summaries from uploaded documents.
- Map-reduce chunked summarization for large documents, structured definitions/key points/formulas, regenerate, and Markdown/text download.

### 4. Practice Arena & Multiplayer Study Arena
- AI-generated MCQs, short-answer, and descriptive questions (topic-based or document-grounded).
- Server-side answer key storage (`generated_quizzes` / `generated_questions`), timed quizzes, XP rewards, weak-topic detection, and quiz history.
- Real-time multiplayer **Study Arena** rooms over WebSockets (`/ws/arena/{room_code}`).

### 5. AI Revision Planner
- Exam-date-aware study schedules respecting daily study hour limits and preferred session lengths.
- Daily & weekly task views, completion tracking, and automatic rescheduling of incomplete tasks.

### 6. Flashcards & Learning Analytics
- AI-generated and manual flashcards with SM-2 spaced repetition (`hard`, `medium`, `easy`).
- Learning Analytics dashboard: streaks, weekly activity, weak/strong topics, flashcard/revision metrics, and AI study recommendations.

### 7. Social, Leaderboards & Collaborative Code Lab
- Friends system (search, requests, accept/reject/cancel, friends-only & global leaderboards).
- **Collaborative Code Lab** (`/code-lab/`) with Monaco editor, Yjs collaboration, SQLite-persisted room chat (`/ws/code-lab/{room_code}`), and configurable STUN/TURN WebRTC signaling (`/api/code-lab/ice-config`).

### 8. Native Android Application (`android/`)
- Built with **Kotlin**, **Jetpack Compose**, **Material 3**, **Retrofit**, **OkHttp**, **Coroutines**, **ViewModel**, **Navigation Compose**, and **DataStore**.
- Connects to the same FastAPI backend using `Authorization: Bearer <token>` for seamless cross-platform sync.

---

## Project Structure

```text
work_lm/
├── backend/
│   ├── main.py                 # FastAPI app, v1 routes, WebSockets (/ws/arena, /ws/code-lab)
│   ├── db.py                   # SQLite schema & safe migrations
│   ├── deps.py                 # Cookie/Bearer/WS auth & AI rate limiter
│   ├── ai_service.py           # Backward-compatible AI facade
│   ├── routers/                # files, tutor, summaries, quizzes, planner, flashcards, analytics, code_lab
│   ├── schemas/                # Pydantic v2 request & structured AI output schemas
│   └── services/               # gemini_service, pdf_service, storage_service, document_service, retrieval_service, quiz_service, planner_service
├── frontend/
│   ├── index.html              # Web SPA shell (12 navigation views)
│   ├── login.html, signup.html # Auth pages
│   ├── api.js, components.js   # Fetch client, upload progress, shared UI components
│   ├── app.js                  # Main SPA router, Dashboard, Arena, Friends, Leaderboard
│   ├── views_learning.js       # Vault, Tutor, Summarizer, Analytics, Settings
│   ├── views_practice.js       # Practice Arena, Revision Planner, Flashcards
│   └── code-lab/               # Collaborative Code Lab (Monaco + Yjs + WebRTC + Room Chat)
├── android/                    # Native Kotlin Jetpack Compose Android project
├── tests/
│   └── test_api.py             # 10 integration tests (v1 + v2 + WebSockets + migrations)
├── .env.example                # Environment configuration template
├── requirements.txt            # Python dependencies
└── CONTINUATION_STATUS.md      # Audit & implementation status report
```

---

## Windows Setup & Run Instructions

### 1. Create Virtual Environment & Install Dependencies
```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 2. Configure Environment (`.env`)
Copy `.env.example` to `.env` and add your Google Gemini API key:
```powershell
Copy-Item .env.example .env
```
Edit `.env`:
```env
GEMINI_API_KEY=your_actual_gemini_api_key_here
GEMINI_MODEL=gemini-2.5-flash
```

### 3. Start the Backend & Web App
```powershell
.\.venv\Scripts\python.exe -m uvicorn backend.main:app --host 0.0.0.0 --port 8000 --reload
```
Open **http://127.0.0.1:8000** in your browser.

---

## Running Tests

Automated tests mock Gemini REST calls for deterministic execution and test SQLite migrations, file uploads, PDF extraction, ownership isolation, Practice Arena, Revision Planner, Flashcards, Analytics, Bearer auth, and WebSockets:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

To verify live Gemini responses, configure `GEMINI_API_KEY` in `.env`, start the server, and test `/api/tutor/ask` or `/api/summaries/generate` from the web UI or Android app.

---

## Native Android Build Instructions

The `android/` directory contains a complete Kotlin Jetpack Compose project (`minSdk = 26`, `targetSdk = 35`, `compileSdk = 35`).

1. Open `android/` in **Android Studio** (Ladybug or newer) with JDK 17 and Android SDK 35 installed.
2. Wait for Gradle sync (`gradle-8.9`).
3. By default, `DEFAULT_BASE_URL` is `http://10.0.2.2:8000/` (Android Emulator loopback to host `localhost:8000`). For a physical device, update the Server URL on the Login or Settings screen to your host machine's LAN IP (e.g. `http://192.168.1.x:8000/`).
4. Build the debug APK:
   ```powershell
   cd android
   .\gradlew assembleDebug
   ```
   *(Note: An APK was not pre-built on this host because Java/Gradle/Android SDK are not installed in this environment.)*

---

## Deployment Notes

- **HTTPS Required in Production:** Set `LEARNMATE_SECURE_COOKIES=true` and `LEARNMATE_CORS_ORIGINS=https://your-domain.com`. HTTPS is required by browsers for WebRTC camera/microphone access in Collaborative Code Lab.
- **TURN Server:** For WebRTC video calling behind restrictive NATs, configure `LEARNMATE_TURN_URL`, `LEARNMATE_TURN_USERNAME`, and `LEARNMATE_TURN_CREDENTIAL`.
- **Database:** SQLite (`learnmate.db`) is automatically initialized and safely migrated on startup. Back up `learnmate.db` and `uploads/` before upgrading.
