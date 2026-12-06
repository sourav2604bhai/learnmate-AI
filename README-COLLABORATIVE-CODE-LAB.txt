LEARNMATE AI - COLLABORATIVE CODE LAB

This build adds a separate authenticated /code-lab/ workspace and preserves the existing LearnMate dashboard and Study Arena.

Run locally:
  pip install -r requirements.txt
  uvicorn backend.main:app --reload
Then sign in and visit http://127.0.0.1:8000/code-lab/?room=demo-room

Implemented in this build:
- H9/Monaco editor bundle and Yjs document collaboration with IndexedDB local persistence.
- Yjs WebRTC provider for peer-to-peer document sync (public signaling services are used; document updates are P2P).
- Monaco remote cursor and selected-range decorations from Yjs awareness.
- Authenticated WebSocket room chat with in-memory recent history (up to 100 messages per room; server restart clears it).
- WebRTC mesh signaling relayed through the authenticated FastAPI room WebSocket; media streams are peer-to-peer.
- Floating, draggable, hideable/minimizable video panel with camera and microphone controls.

Important deployment notes:
- Camera/microphone require HTTPS (Render provides HTTPS).
- Video calls use Google public STUN servers. Some restrictive networks require a TURN server; none is configured in this prototype.
- WebRTC is peer-to-peer mesh. It is suitable for small rooms, not large meetings; test with 2-3 devices first.
- Room chat history is in memory and clears on process restart. Use a persistent database table before production use.
- Yjs signaling currently uses public signaling endpoints. The document data itself is peer-to-peer; for a production/private deployment, host your own signaling service and configure TURN credentials.
- Run two separate signed-in accounts/devices to verify editing, cursors, chat and video. A single browser tab cannot validate multiplayer.

Validation performed in this environment:
- Python syntax compilation passed for backend/main.py and backend/db.py.
- Node syntax checks passed for the modified Code Lab JavaScript files.
- Full pytest suite could not run because bcrypt is not installed in the execution environment and package installation is unavailable here. Install requirements locally, then run: python -m pytest -q
