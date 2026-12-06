"""Registry of in-flight runs, so Emergency Stop can cancel them all at once.

Phase 2 chat runs register here; a single run can be cancelled by id.
"""

from __future__ import annotations

import asyncio
from collections.abc import Coroutine
from typing import Any

from app.core.errors import ApiError


class RunRegistry:
    def __init__(self) -> None:
        self._runs: dict[str, asyncio.Task[Any]] = {}
        # Runs whose reply is saved and that only do follow-up work (summary, memory): no longer
        # cancellable by id, but still cancelled by Emergency Stop and awaited at shutdown.
        self._finished: set[str] = set()
        self.blocked = False

    def start(self, run_id: str, coroutine: Coroutine[Any, Any, Any]) -> asyncio.Task[Any]:
        if self.blocked:
            coroutine.close()
            raise ApiError(409, "kill_switch_active", "Emergency Stop is active; new runs are blocked")
        task = asyncio.create_task(coroutine)
        self._runs[run_id] = task
        task.add_done_callback(lambda _t: self._forget(run_id))
        return task

    def _forget(self, run_id: str) -> None:
        self._runs.pop(run_id, None)
        self._finished.discard(run_id)

    def finished(self, run_id: str) -> None:
        """The reply of this run is saved: from now on it is not "running" for the owner."""
        if run_id in self._runs:
            self._finished.add(run_id)

    def cancel(self, run_id: str) -> bool:
        task = self._runs.get(run_id)
        if task is None or task.done() or run_id in self._finished:
            return False
        task.cancel()
        return True

    def is_running(self, run_id: str) -> bool:
        task = self._runs.get(run_id)
        return task is not None and not task.done() and run_id not in self._finished

    def cancel_all(self) -> int:
        tasks = list(self._runs.values())
        for task in tasks:
            task.cancel()
        return len(tasks)

    async def shutdown(self, grace_s: float = 5.0) -> int:
        """Cancel every run and wait until each has saved its partial answer.

        Must finish before the DB engine is disposed: a run still awaiting a closed
        aiosqlite connection would never complete and the event loop would hang on exit.
        Returns how many runs did not finish within ``grace_s``.
        """
        tasks = list(self._runs.values())
        for task in tasks:
            task.cancel()
        if not tasks:
            return 0
        _done, pending = await asyncio.wait(tasks, timeout=grace_s)
        return len(pending)

    @property
    def active(self) -> int:
        return len(self._runs)
