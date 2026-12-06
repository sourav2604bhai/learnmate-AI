LearnMate AI — Midnight Edition UI refresh

What changed:
- Reworked the dashboard into a midnight-purple welcome panel, real-data learning stats, focus tasks, personalized weak-topic suggestion, topic performance, and quick actions.
- Retained existing API calls and navigation destinations. Dashboard statistics are sourced from the existing backend response; no sample stats are inserted.
- Added a fixed desktop sidebar and a collapsible mobile drawer with backdrop.
- Refined shared theme tokens for midnight dark mode and balanced light mode.
- Preserved subtle hover lighting and added restrained theme-aware hover shadows.
- Added reduced-motion support.

Run (Windows PowerShell, from this project folder):
  .\.venv\Scripts\Activate.ps1
  python -m uvicorn backend.main:app --reload

Then open http://127.0.0.1:8000

Important:
- Your existing learnmate.db is included so existing local accounts/data remain available. Keep this ZIP private because it contains your local database.
- Virtual environments are intentionally excluded; install dependencies from requirements.txt in your own .venv if needed.
- Python syntax compilation and frontend JavaScript syntax check passed in the build environment. Full API tests could not run here because bcrypt is not installed in the build environment.

COLLABORATIVE CODE LAB (prototype integration)
- Open /code-lab/ after signing into LearnMate AI.
- The H9 editor bundle, Monaco assets, and source modules are served locally under /static/code-lab/.
- H9 Yjs collaboration still uses the signaling endpoints configured in frontend/code-lab/js/collab.js.
- Room chat is authenticated using the LearnMate session cookie and is shared across connected clients in the same room. Chat history is in-memory and resets when the server restarts.
- The video panel currently supports local camera/microphone preview, hide, and minimize. It is NOT yet a peer-to-peer group video call; WebRTC peer signaling and TURN configuration remain to be implemented.
- Test with two signed-in browser profiles and the same ?room=ROOMNAME URL. Use HTTPS for camera/microphone on deployed hosts.
