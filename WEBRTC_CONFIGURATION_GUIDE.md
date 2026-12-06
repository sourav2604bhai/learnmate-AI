# LearnMate AI 2.0 — WebRTC & Collaborative Code Lab Guide

## 1. Architecture
Collaborative Code Lab (`/code-lab/`) combines:
- **Code Synchronization:** Monaco Editor + Yjs CRDT (`frontend/code-lab/js/collab.js`).
- **Authenticated Room Channel & Signaling:** FastAPI WebSocket `/ws/code-lab/{room_code}` with SQLite-persisted chat (`code_lab_messages`) and WebRTC signaling (`webrtc-offer`, `webrtc-answer`, `webrtc-ice`, `media-state`, `media-request`).
- **ICE Configuration Endpoint:** `GET /api/code-lab/ice-config` returns Google STUN servers plus optional TURN credentials from environment variables.

## 2. Media Controls Implemented
- **Camera On/Off** (`#lm-camera`) & **Mic Mute/Unmute** (`#lm-mic`)
- **End Call** (`#lm-end-call`): Stops local tracks, closes peer connections, clears remote tiles, and broadcasts `media-state: {camera: false, mic: false}`.
- **Permission & Hardware Handling:** Friendly messages for `NotAllowedError`, `NotFoundError`, `NotReadableError`, and `track.onended` device disconnection.

## 3. Production TURN Configuration
Public STUN works on local networks and simple NATs, but restrictive/symmetric NATs require a TURN server (e.g., Metered, Twilio, or self-hosted `coturn`).

Set these backend environment variables (never hardcode in frontend):
```env
LEARNMATE_TURN_URL=turn:your-turn-host:3478
LEARNMATE_TURN_USERNAME=your_turn_username
LEARNMATE_TURN_CREDENTIAL=your_turn_credential
```

## 4. Two-Device Verification Steps
1. Deploy over **HTTPS** (required by browsers for `navigator.mediaDevices.getUserMedia` on non-localhost origins).
2. Sign in as User A and User B on two separate devices/browsers.
3. Open the same room URL: `https://your-domain/code-lab/?room=study-101`.
4. Click **Camera on** on both devices and verify remote video tiles and audio streams connect.
