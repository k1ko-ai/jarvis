"""Registry of in-flight runs, so Emergency Stop can cancel them all at once.

Phase 1 has no runs yet; Phase 2 chat streaming registers its tasks here.
"""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any

from app.core.errors import ApiError


class RunRegistry:
    def __init__(self) -> None:
        self._runs: dict[str, asyncio.Task[Any]] = {}
        self.blocked = False

    def start(self, run_id: str, coroutine: Coroutine[Any, Any, Any]) -> asyncio.Task[Any]:
        if self.blocked:
            coroutine.close()
            raise ApiError(409, "kill_switch_active", "Emergency Stop is active; new runs are blocked")
        task = asyncio.create_task(coroutine)
        self._runs[run_id] = task
        task.add_done_callback(lambda _t: self._runs.pop(run_id, None))
        return task

    def cancel_all(self) -> int:
        tasks = list(self._runs.values())
        for task in tasks:
            task.cancel()
        return len(tasks)

    @property
    def active(self) -> int:
        return len(self._runs)
