"""Test-only launcher for the Playwright suite. Not used by the application.

Starts the real backend (serving frontend/dist) on 127.0.0.1:<port> with a fresh data
dir, and writes a few single-use launch codes to <data_dir>/launch-codes.txt so the
browser tests can pair devices the same way the owner does from the console.

Usage: python e2e/server.py <port> <data_dir>
"""

from __future__ import annotations

import shutil
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "backend"))

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.platform.secrets import MemorySecretStore  # noqa: E402


def main() -> None:
    port = int(sys.argv[1])
    data_dir = Path(sys.argv[2]).resolve()
    shutil.rmtree(data_dir, ignore_errors=True)
    data_dir.mkdir(parents=True)
    settings = Settings(
        env="test", port=port, data_dir=data_dir, frontend_dist=REPO / "frontend" / "dist",
        secret_backend="memory", log_level="WARNING",
    )
    app = create_app(settings, secret_store=MemorySecretStore(), print_launch_link=False)
    original = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(asgi_app):  # type: ignore[no-untyped-def]
        async with original(asgi_app) as state:
            codes = [asgi_app.state.runtime.launch_codes.issue() for _ in range(4)]
            (data_dir / "launch-codes.txt").write_text("\n".join(codes), encoding="utf-8")
            yield state

    app.router.lifespan_context = lifespan
    uvicorn.run(app, host="127.0.0.1", port=port, log_config=None, log_level="warning")


if __name__ == "__main__":
    main()
