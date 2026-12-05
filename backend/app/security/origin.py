"""Origin/Host allow-list middleware (D-07). A mismatch returns 403 before any routing.

Patterns come from config. ``*`` is allowed only as a whole port (``127.0.0.1:*``,
``http://127.0.0.1:*``). A missing Origin header is accepted (non-browser clients and
same-origin GETs); auth is still required by the endpoints.
"""

from __future__ import annotations

import json
from collections.abc import Iterable

from starlette.types import ASGIApp, Receive, Scope, Send


def _matches(value: str, patterns: Iterable[str]) -> bool:
    value = value.lower()
    for pattern in patterns:
        pattern = pattern.lower()
        if pattern.endswith(":*"):
            prefix = pattern[:-1]  # keep the colon
            if value.startswith(prefix) and value[len(prefix) :].isdigit():
                return True
            if value == pattern[:-2]:  # same host on the scheme's default port
                return True
        elif value == pattern:
            return True
    return False


class OriginHostMiddleware:
    def __init__(self, app: ASGIApp, allowed_origins: list[str], allowed_hosts: list[str]) -> None:
        self.app = app
        self.allowed_origins = allowed_origins
        self.allowed_hosts = allowed_hosts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        headers = {key.decode("latin-1"): value.decode("latin-1") for key, value in scope["headers"]}
        host = headers.get("host", "")
        origin = headers.get("origin")
        if not _matches(host, self.allowed_hosts):
            await self._reject(scope, send, "host_not_allowed")
            return
        if origin is not None and not _matches(origin, self.allowed_origins):
            await self._reject(scope, send, "origin_not_allowed")
            return
        await self.app(scope, receive, send)

    async def _reject(self, scope: Scope, send: Send, reason: str) -> None:
        if scope["type"] == "websocket":
            # Closing before accept makes the server answer the handshake with 403.
            await send({"type": "websocket.close", "code": 1008})
            return
        body = json.dumps(
            {"error": {"code": "forbidden", "message": reason.replace("_", " "), "details": {}}}
        ).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 403,
                "headers": [(b"content-type", b"application/json")],
            }
        )
        await send({"type": "http.response.body", "body": body})
