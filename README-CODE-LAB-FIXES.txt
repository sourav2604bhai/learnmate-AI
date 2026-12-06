LearnMate AI Collaborative Code Lab - connection fixes

IMPORTANT: All collaborators must open the same PUBLIC HTTPS deployment URL and use the same room code.
Localhost/127.0.0.1 only works on the computer running the server.

This revision:
- Unifies the default Yjs room and room-chat room to `learnmate-room`.
- Hides the simulated Multiplayer Demo and New Peer Tab controls from normal users.
- Renames Share to Invite Friends and copies a shareable room URL.
- Adds explicit room chat connection state and reconnect backoff with WebSocket close code.
- Shows remote video participant labels and announces participants leaving.

Still required for production:
- Deploy to HTTPS (Render) and test from two different devices/accounts.
- Public STUN may not connect users behind restrictive NATs; configure a TURN service for reliable video.
- H9 Yjs uses its configured public signaling servers. Verify those servers are reachable from your network; for production, operate a private signaling service.
- Room chat history is in-memory and is cleared when the server restarts.
- The Invite Friends button currently shares a room link; it does not create persistent inbox invitations.
- Cursor decorations are driven by Yjs awareness and must be verified with two separate users after the shared room connection succeeds.
