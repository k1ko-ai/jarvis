"""Fallback consent (MVP_PHASE_SPECS Phase 2: no silent switching).

``ask`` emits WS ``chat.fallback_request`` and waits for ``POST /runs/{id}/fallback``
with ``once | session | no``. ``session`` lasts for the conversation until the backend
restarts (D-10 (5)). No answer within the timeout counts as ``no``.
"""

from __future__ import annotations

import asyncio
from typing import Any, Literal

from app.ws.hub import Hub

Decision = Literal["once", "session", "no"]
ASK_TIMEOUT_S = 300.0


class FallbackBroker:
    def __init__(self, hub: Hub, timeout_s: float = ASK_TIMEOUT_S) -> None:
        self._hub = hub
        self._timeout_s = timeout_s
        self._pending: dict[str, asyncio.Future[Decision]] = {}
        self._session_consent: set[str] = set()

    def has_session_consent(self, conversation_id: str) -> bool:
        return conversation_id in self._session_consent

    def pending(self, run_id: str) -> bool:
        future = self._pending.get(run_id)
        return future is not None and not future.done()

    async def ask(self, run_id: str, conversation_id: str, event: dict[str, Any]) -> Decision:
        future: asyncio.Future[Decision] = asyncio.get_running_loop().create_future()
        self._pending[run_id] = future
        try:
            await self._hub.broadcast({"type": "chat.fallback_request", "run_id": run_id, **event})
            decision = await asyncio.wait_for(future, timeout=self._timeout_s)
        except TimeoutError:
            decision = "no"
        finally:
            self._pending.pop(run_id, None)
        if decision == "session":
            self._session_consent.add(conversation_id)
        return decision

    def answer(self, run_id: str, decision: Decision) -> bool:
        future = self._pending.get(run_id)
        if future is None or future.done():
            return False
        future.set_result(decision)
        return True
