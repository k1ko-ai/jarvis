"""WebSocket connection registry: broadcast events, close a device's sockets on revoke."""

from __future__ import annotations

import asyncio
import contextlib
from dataclasses import dataclass
from typing import Any

from fastapi import WebSocket

WS_CLOSE_UNAUTHORIZED = 4401


@dataclass(eq=False)
class Connection:
    websocket: WebSocket
    device_id: str
    token_hash: str


class Hub:
    def __init__(self) -> None:
        self._connections: set[Connection] = set()
        self._lock = asyncio.Lock()

    def __len__(self) -> int:
        return len(self._connections)

    async def add(self, connection: Connection) -> None:
        async with self._lock:
            self._connections.add(connection)

    async def remove(self, connection: Connection) -> None:
        async with self._lock:
            self._connections.discard(connection)

    async def broadcast(self, event: dict[str, Any]) -> None:
        async with self._lock:
            targets = list(self._connections)
        for connection in targets:
            with contextlib.suppress(Exception):
                await connection.websocket.send_json(event)

    async def close_where(self, *, device_id: str | None = None, token_hashes: set[str] | None = None) -> int:
        async with self._lock:
            targets = [
                c
                for c in self._connections
                if (device_id is not None and c.device_id == device_id)
                or (token_hashes is not None and c.token_hash in token_hashes)
            ]
            for connection in targets:
                self._connections.discard(connection)
        for connection in targets:
            with contextlib.suppress(Exception):
                await connection.websocket.close(code=WS_CLOSE_UNAUTHORIZED)
        return len(targets)
