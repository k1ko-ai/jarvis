"""WebSocket /api/v1/ws. Auth is the first message, never the URL (D-07)."""

from __future__ import annotations

import asyncio
import contextlib

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.runtime import Runtime
from app.security.auth import hash_token
from app.ws.hub import WS_CLOSE_UNAUTHORIZED, Connection

router = APIRouter()

AUTH_TIMEOUT_S = 5.0


@router.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket) -> None:
    runtime: Runtime = websocket.app.state.runtime
    await websocket.accept()
    try:
        message = await asyncio.wait_for(websocket.receive_json(), timeout=AUTH_TIMEOUT_S)
    except (TimeoutError, WebSocketDisconnect, ValueError):
        with contextlib.suppress(Exception):
            await websocket.close(code=WS_CLOSE_UNAUTHORIZED)
        return
    raw_token = message.get("token") if isinstance(message, dict) and message.get("type") == "auth" else None
    token = raw_token if isinstance(raw_token, str) else None
    session = runtime.sessions.get(token) if token else None
    if token is None or session is None or session.locked:
        await websocket.close(code=WS_CLOSE_UNAUTHORIZED)
        return
    connection = Connection(websocket=websocket, device_id=session.device_id, token_hash=hash_token(token))
    await runtime.hub.add(connection)
    try:
        await websocket.send_json({"type": "auth.ok", "kill_switch": runtime.kill_switch_active})
        while True:
            incoming = await websocket.receive_json()
            if runtime.sessions.get(token) is None:  # revoked or expired meanwhile
                await websocket.close(code=WS_CLOSE_UNAUTHORIZED)
                break
            if isinstance(incoming, dict) and incoming.get("type") == "ping":
                await websocket.send_json({"type": "pong"})
    except (WebSocketDisconnect, RuntimeError, ValueError):
        pass
    finally:
        await runtime.hub.remove(connection)
