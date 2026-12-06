from typing import Any

from fastapi import WebSocket


class ExamRoomConnectionManager:
    def __init__(self) -> None:
        # room_code (upper) -> list of (websocket, student_id, is_admin)
        self.rooms: dict[str, list[tuple[WebSocket, int, bool]]] = {}

    async def connect(self, room_code: str, websocket: WebSocket, student_id: int, is_admin: bool = False) -> None:
        await websocket.accept()
        code = room_code.strip().upper()
        self.rooms.setdefault(code, []).append((websocket, student_id, is_admin))

    def disconnect(self, room_code: str, websocket: WebSocket) -> None:
        code = room_code.strip().upper()
        if code not in self.rooms:
            return
        self.rooms[code] = [(ws, sid, adm) for ws, sid, adm in self.rooms[code] if ws is not websocket]
        if not self.rooms[code]:
            self.rooms.pop(code, None)

    async def broadcast_event(
        self,
        room_code: str,
        payload: dict[str, Any],
        *,
        target_student_id: int | None = None,
        admins_only: bool = False,
    ) -> None:
        code = room_code.strip().upper()
        conns = list(self.rooms.get(code, []))
        if not conns:
            return
        dead: list[WebSocket] = []
        for ws, sid, is_adm in conns:
            if admins_only and not is_adm:
                continue
            if target_student_id is not None and not is_adm and sid != target_student_id:
                continue
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect(code, ws)


exam_ws_manager = ExamRoomConnectionManager()
