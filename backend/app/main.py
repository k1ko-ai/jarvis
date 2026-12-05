"""FastAPI application factory and development entry point (``python -m app.main``)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import structlog
import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.health import router as health_router
from app.config import Settings, load_settings
from app.database import check_database, initialize_database
from app.ops.logging import configure_logging

# Origins of the Vite dev server and of the Tauri 2 webview (Windows uses http://tauri.localhost).
ALLOWED_ORIGINS = [
    "http://localhost:1420",
    "http://127.0.0.1:1420",
    "tauri://localhost",
    "http://tauri.localhost",
]


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved_settings = settings or load_settings()
    log_file = configure_logging(resolved_settings.data_dir, resolved_settings.log_level)
    log = structlog.get_logger("jarvis")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        database_path = initialize_database(resolved_settings.data_dir)
        app.state.database_path = database_path
        log.info(
            "startup",
            env=resolved_settings.env,
            version=__version__,
            data_dir=str(resolved_settings.data_dir),
            log_file=str(log_file),
            database_ok=check_database(database_path),
        )
        yield
        log.info("shutdown")

    app = FastAPI(title="JARVIS 2.0", version=__version__, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=ALLOWED_ORIGINS,
        allow_methods=["GET"],
        allow_headers=["Content-Type"],
    )
    app.state.settings = resolved_settings
    app.state.database_path = None
    app.include_router(health_router, prefix="/api/v1")
    return app


def main() -> None:
    try:
        settings = load_settings()
    except ValueError as exc:
        raise SystemExit(f"JARVIS could not start: {exc}") from None
    # log_config=None keeps uvicorn's own loggers flowing through our redacting handlers.
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_config=None)


if __name__ == "__main__":
    main()
