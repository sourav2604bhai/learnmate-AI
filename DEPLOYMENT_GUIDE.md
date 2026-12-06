# LearnMate AI 2.0 — Deployment Guide

## 1. Prerequisites
- Python **3.11+** (tested on Python 3.14)
- A Google Gemini API key from [Google AI Studio](https://aistudio.google.com/apikey)
- HTTPS reverse proxy (Nginx, Caddy, Render, Railway, or Fly.io) for production deployments

---

## 2. Environment Configuration (`.env`)

Copy `.env.example` to `.env`:
```powershell
Copy-Item .env.example .env
```

Set the required and recommended variables:
```env
GEMINI_API_KEY=your_gemini_api_key
GEMINI_MODEL=gemini-2.5-flash

# Persistent paths (adjust for mounted volumes in production)
LEARNMATE_DB_PATH=learnmate.db
LEARNMATE_STORAGE_BACKEND=local
LEARNMATE_UPLOAD_DIR=uploads

# Production security
LEARNMATE_SECURE_COOKIES=true
LEARNMATE_CORS_ORIGINS=https://your-domain.com
LEARNMATE_AI_RATE_LIMIT_PER_MIN=30

# Optional TURN server for Collaborative Code Lab WebRTC behind NAT
LEARNMATE_TURN_URL=turn:your-turn-server:3478
LEARNMATE_TURN_USERNAME=user
LEARNMATE_TURN_CREDENTIAL=password
```

---

## 3. Running Locally (Windows PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m uvicorn backend.main:app --host 0.0.0.0 --port 8000
```

Open **http://127.0.0.1:8000**.

---

## 4. Production Deployment (Uvicorn / Render / Linux)

Start command:
```bash
uvicorn backend.main:app --host 0.0.0.0 --port $PORT --workers 1
```
> **Note:** Keep `--workers 1` when using SQLite + in-memory WebSocket connection maps (`arena_manager` and `code_lab_connections`) so all WebSocket clients in a room share the same process.

### Checklist
- [ ] Mount persistent disk for `learnmate.db` and `uploads/`.
- [ ] Enable HTTPS (required for `LEARNMATE_SECURE_COOKIES=true` and browser `getUserMedia` camera/mic in Code Lab).
- [ ] Set `GEMINI_API_KEY` in host secrets (never commit `.env`).
- [ ] Verify `/api/health` returns `{"status": "ok", "ai": {"gemini_configured": true, ...}}`.
