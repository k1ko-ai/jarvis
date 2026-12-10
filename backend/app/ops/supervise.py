"""Keeps the JARVIS backend running when it is started by the autostart task (Phase 3M, Part 3).

Task Scheduler's own "restart on failure" only covers a task that could not be started, not
a process that stopped with an error later, so the task runs this instead of ``app.main``:
it starts the backend as a child process and, when the backend stops with an error, starts
it again after a minute, at most 3 times in 10 minutes. A clean stop (exit code 0) ends it.
Each start and stop is written to ``<data_dir>/logs/autostart.log`` (no secrets, ever).

Run: ``pythonw -m app.ops.supervise`` (``scripts\\install-autostart.ps1`` sets this up).
"""

from __future__ import annotations

import subprocess
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

RESTART_DELAY_S = 60.0
MAX_RESTARTS = 3
WINDOW_S = 600.0


def supervise(
    start: Callable[[], int],
    note: Callable[[str], None],
    *,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
) -> int:
    """Runs ``start`` (which returns the backend's exit code) until it stops cleanly or fails
    more than ``MAX_RESTARTS`` times within ``WINDOW_S``; returns the last exit code."""
    restarts: list[float] = []
    while True:
        note("start")
        code = start()
        if code == 0:
            note("stopped (exit code 0)")
            return 0
        now = clock()
        restarts = [t for t in restarts if now - t < WINDOW_S]
        if len(restarts) >= MAX_RESTARTS:
            note(f"stopped with exit code {code}; {MAX_RESTARTS} restarts already, giving up")
            return code
        note(f"stopped with exit code {code}; restarting in {int(RESTART_DELAY_S)} s")
        sleep(RESTART_DELAY_S)
        restarts.append(clock())


def _log_file() -> Path:
    from app.config import load_settings

    folder = load_settings().data_dir / "logs"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "autostart.log"


def main() -> int:
    log = _log_file()

    def note(text: str) -> None:
        with log.open("a", encoding="utf-8") as handle:
            handle.write(f"{datetime.now(UTC).isoformat(timespec='seconds')} {text}\n")

    def start() -> int:
        # sys.executable is pythonw.exe under the task, so the backend has no window either.
        return subprocess.call([sys.executable, "-m", "app.main"], cwd=Path(__file__).resolve().parents[2])

    return supervise(start, note)


if __name__ == "__main__":
    raise SystemExit(main())
