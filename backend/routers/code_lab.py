import os
import re
from typing import Any

from fastapi import APIRouter, Depends, Query

from backend import db
from backend.deps import require_current_student

router = APIRouter(prefix="/api/code-lab", tags=["code-lab"])


@router.get("/me")
def code_lab_me(student: dict[str, Any] = Depends(require_current_student)):
    return {"id": student["id"], "name": student["display_name"], "username": student["username"]}


@router.get("/ice-config")
def get_ice_config(student: dict[str, Any] = Depends(require_current_student)):
    """Provide STUN and optional TURN server configuration from environment variables."""
    ice_servers: list[dict[str, Any]] = [
        {"urls": "stun:stun.l.google.com:19302"},
        {"urls": "stun:stun1.l.google.com:19302"},
    ]
    turn_url = os.getenv("LEARNMATE_TURN_URL", "").strip()
    turn_user = os.getenv("LEARNMATE_TURN_USERNAME", "").strip()
    turn_cred = os.getenv("LEARNMATE_TURN_CREDENTIAL", "").strip()
    if turn_url:
        entry: dict[str, Any] = {"urls": turn_url}
        if turn_user:
            entry["username"] = turn_user
        if turn_cred:
            entry["credential"] = turn_cred
        ice_servers.append(entry)

    yjs_signaling = [
        s.strip()
        for s in os.getenv(
            "LEARNMATE_YJS_SIGNALING",
            "wss://signaling.yjs.dev,wss://y-webrtc-signaling-eu.herokuapp.com,wss://y-webrtc-signaling-us.herokuapp.com",
        ).split(",")
        if s.strip()
    ]
    return {
        "iceServers": ice_servers,
        "turnConfigured": bool(turn_url),
        "yjsSignaling": yjs_signaling,
    }


@router.get("/rooms/{room_code}/messages")
def get_room_chat_history(
    room_code: str,
    limit: int = Query(default=100, ge=1, le=200),
    _student: dict[str, Any] = Depends(require_current_student),
):
    room = re.sub(r"[^a-zA-Z0-9_-]", "", room_code)[:48] or "learnmate-room"
    with db.get_conn() as conn:
        messages = db.get_code_lab_messages(conn, room, limit=limit)
    return {"room": room, "messages": messages}
