# LearnMate AI 2.0 — Gemini AI Configuration Guide

## 1. Obtaining an API Key
1. Visit [Google AI Studio](https://aistudio.google.com/apikey).
2. Create an API key for your project.

## 2. Backend `.env` Setup
Create `.env` in the project root (`work_lm/.env`):
```env
GEMINI_API_KEY=your_actual_api_key_here
GEMINI_MODEL=gemini-2.5-flash
LEARNMATE_AI_RATE_LIMIT_PER_MIN=30
```
- Never commit `.env` (it is listed in `.gitignore`).
- Never place `GEMINI_API_KEY` in `frontend/` or `android/`. All Gemini requests are proxied through `backend/services/gemini_service.py`.

## 3. Reliability & Error Behavior
- **Unconfigured Key:** Returns HTTP `503` with `error_code: "gemini_not_configured"`. The UI offers a clear notice and an explicit opt-in `Use Local Offline Mode (Non-AI)` button where supported.
- **Timeouts & Retries:** `call_gemini_raw` uses `httpx.AsyncClient` with `30s`–`35s` timeouts and up to 2 exponential-backoff retries on transient `429`/`5xx` errors.
- **Schema Validation:** Every structured response is validated with Pydantic v2 (`backend/schemas/models.py`). Invalid JSON returns HTTP `502` (`gemini_invalid_output`).
- **Prompt Injection Defense:** Uploaded document chunks are wrapped in `<untrusted_study_material>` tags with strict system instructions.

## 4. Verifying Live Gemini
1. Start the backend with `.env` configured.
2. Check `GET /api/health`: confirm `"gemini_configured": true`.
3. Open **AI Personal Tutor** or **AI Summarizer** in the web app and submit a request.
