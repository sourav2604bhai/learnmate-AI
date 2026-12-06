import os
import time
from collections import defaultdict, deque
from threading import Lock
from typing import Any

from fastapi import Depends, HTTPException, Request, Response, WebSocket

from backend import db

SESSION_COOKIE_NAME = "learnmate_session"
SESSION_TTL_DAYS = 7

_rate_lock = Lock()
_rate_buckets: dict[int, deque[float]] = defaultdict(deque)


def extract_token(request: Request) -> str | None:
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        if token:
            return token
    cookie_token = request.cookies.get(SESSION_COOKIE_NAME)
    if cookie_token:
        return cookie_token
    return None


def extract_ws_token(websocket: WebSocket) -> str | None:
    auth_header = websocket.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        if token:
            return token
    query_token = websocket.query_params.get("token")
    if query_token:
        return query_token.strip() or None
    cookie_token = websocket.cookies.get(SESSION_COOKIE_NAME)
    if cookie_token:
        return cookie_token
    return None


def set_session_cookie(response: Response, token: str) -> None:
    secure_cookie = os.getenv("LEARNMATE_SECURE_COOKIES", "false").strip().lower() in {"1", "true", "yes"}
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        httponly=True,
        samesite="lax",
        secure=secure_cookie,
        max_age=SESSION_TTL_DAYS * 24 * 60 * 60,
        path="/",
    )


def optional_current_student(request: Request) -> dict[str, Any] | None:
    token = extract_token(request)
    if not token:
        return None
    with db.get_conn() as conn:
        return db.get_student_by_session_token(conn, token)


def require_current_student(request: Request) -> dict[str, Any]:
    student = optional_current_student(request)
    if not student:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return student


def require_admin_student(student: dict[str, Any] = Depends(require_current_student)) -> dict[str, Any]:
    if not student.get("is_admin"):
        raise HTTPException(status_code=403, detail="Administrator access required.")
    return student


def rate_limit_ai(student: dict[str, Any] = Depends(require_current_student)) -> dict[str, Any]:
    limit = int(os.getenv("LEARNMATE_AI_RATE_LIMIT_PER_MIN", "30") or 30)
    if limit <= 0:
        return student
    now = time.monotonic()
    window_start = now - 60.0
    sid = int(student["id"])
    with _rate_lock:
        bucket = _rate_buckets[sid]
        while bucket and bucket[0] < window_start:
            bucket.popleft()
        if len(bucket) >= limit:
            raise HTTPException(
                status_code=429,
                detail="Too many AI requests in a short window. Please wait a moment and try again.",
            )
        bucket.append(now)
    return student
