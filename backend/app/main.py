"""FastAPI application factory and development entry point."""

from __future__ import annotations

import uvicorn
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import router as health_router
from app.config import Settings, load_settings
from app.database import check_database, initialize_database
from app.ops.logging import configure_logging


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved_settings = settings or load_settings()
    configure_logging(resolved_settings.data_dir)
    app = FastAPI(title="JARVIS 2.0", version="0.0.1")
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:1420",
            "http://127.0.0.1:1420",
            "tauri://localhost",
            "http://tauri.localhost",
        ],
        allow_methods=["GET"],
        allow_headers=["Content-Type"],
    )
    app.state.settings = resolved_settings
    app.state.database_path = None
    app.state.database_ok = False
    app.include_router(health_router, prefix="/api/v1")

    @app.on_event("startup")
    def startup() -> None:
        database_path = initialize_database(resolved_settings.data_dir)
        app.state.database_path = database_path
        app.state.database_ok = check_database(database_path)

    return app


def main() -> None:
    settings = load_settings()
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)


if __name__ == "__main__":
    main()
