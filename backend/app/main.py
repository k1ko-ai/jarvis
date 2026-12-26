"""FastAPI application factory and entry point (``python -m app.main``).

One origin serves both the UI (``frontend/dist`` at ``/``) and the API (``/api/v1``),
so a phone needs a single URL (D-07).
"""

from __future__ import annotations

import asyncio
import mimetypes
import sys
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

import structlog
import uvicorn
from fastapi import APIRouter, FastAPI
from fastapi.responses import FileResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app import __version__
from app.api import (
    audit,
    auth,
    backups,
    chat,
    crm,
    devices,
    health,
    learning,
    memory,
    offline,
    profile,
    projects,
    providers,
    secrets,
    system,
    talk,
    tasks,
    voice,
    workspaces,
    ws,
)
from app.api import settings as settings_api
from app.config import REPO_ROOT, Settings, check_bind_host, load_settings
from app.core.clock import now_iso
from app.core.errors import ApiError, install_error_handlers
from app.db.engine import check_database, create_engine, create_sessionmaker, upgrade_database
from app.learning import engine as learning_engine
from app.llm.factory import build_provider
from app.memory import keys as memory_keys
from app.memory import manage as memory_manage
from app.memory.embedder import Embedder, FastEmbedE5
from app.memory.service import MemoryService
from app.ops.logging import configure_logging
from app.platform import get_platform
from app.platform.secrets import SecretStore, create_secret_store, guard_shared_store
from app.runtime import Runtime
from app.security.auth import Clock
from app.security.origin import OriginHostMiddleware
from app.services import audit as audit_service
from app.services import backups as backup_service
from app.services import providers as providers_service
from app.services import settings as settings_service
from app.services import system as system_service
from app.services.llm_registry import ProviderFactory
from app.voice.azure import build_speech
from app.voice.base import SpeechFactory, SttFactory
from app.voice.engines import build_stt
from app.voice.talk import UpstreamFactory, connect_openai

API_PREFIX = "/api/v1"


def _print_launch_link(runtime: Runtime) -> None:
    code = runtime.launch_codes.issue()
    url = f"{runtime.settings.effective_launch_url_base()}/#launch={code}"
    minutes = runtime.settings.launch_code_ttl_s // 60
    # Printed to the console only, never to the log file: the code grants a device token.
    print(f"\n  JARVIS launch link (single use, valid {minutes} min):\n  {url}\n", flush=True)


async def _check_providers_forever(runtime: Runtime) -> None:
    """Never assume a model is available: check at startup and then periodically."""
    log = structlog.get_logger("jarvis.providers")
    while True:
        interval = runtime.settings.llm_check_interval_s
        try:
            async with runtime.sessionmaker() as session:
                if await providers_service.check_all(session, runtime.llm):
                    # e.g. checked a second after waking from sleep, before the network was up (F-6)
                    interval = min(interval, runtime.settings.llm_retry_interval_s)
            await chat.purge_expired_uploads(runtime)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # a failing check must never stop the backend
            log.warning("provider_check_failed", error_type=type(exc).__name__)
        await asyncio.sleep(interval)


async def _record_restore(session: AsyncSession, state: dict[str, Any]) -> None:
    """After a restore JARVIS starts in safe mode: Emergency Stop on until the owner checks the data."""
    if state.get("ok"):
        await settings_service.set_value(session, "system.kill_switch", {"active": True, "since": now_iso()})
    await audit_service.append(
        session,
        "backup.restore",
        actor="jarvis",
        target=state.get("backup"),
        decision=None if state.get("ok") else "deny",
        data={k: v for k, v in state.items() if k in ("ok", "error", "pre_restore", "memory_key")},
    )
    await session.commit()


async def _prepare_memory(runtime: Runtime) -> None:
    """Load the embedding model and embed items that lack a current vector (re-index)."""
    log = structlog.get_logger("jarvis.memory")
    try:
        async with runtime.sessionmaker() as session:
            purged = await memory_manage.purge_deleted(session)
            await session.commit()
        if purged:
            log.info("memory_purged", items=purged)
        async with runtime.sessionmaker() as session:
            embedded = await runtime.memory.reindex(session)
        if embedded:
            log.info("memory_reindexed", items=embedded)
        embedder = runtime.memory.embedder
        if isinstance(embedder, FastEmbedE5):
            await embedder.warm_up()
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # search falls back to full-text; /health shows the embedder state
        log.warning("memory_prepare_failed", error_type=type(exc).__name__)


def _default_embedder(settings: Settings) -> Embedder | None:
    if settings.memory_embedder == "off":
        return None
    return FastEmbedE5(settings.data_dir / "models")


def _mount_frontend(app: FastAPI, dist: Path) -> None:
    mimetypes.add_type("application/manifest+json", ".webmanifest")  # PWA (Phase 3M)
    index = dist / "index.html"
    root = dist.resolve()

    @app.get("/{path:path}", include_in_schema=False)
    async def spa(path: str) -> FileResponse:
        if path.startswith("api/"):
            raise ApiError(404, "not_found", "Not found")
        if not index.is_file():
            raise ApiError(404, "not_found", "Frontend is not built; run npm run build in frontend/")
        candidate = (root / path).resolve()
        if path and candidate.is_file() and candidate.is_relative_to(root):
            if path == "sw.js":  # the service worker must update as soon as a new build is served
                return FileResponse(
                    candidate, media_type="text/javascript", headers={"Cache-Control": "no-cache"}
                )
            if path == "version.json":  # F-49: open pages compare it with their own build
                return FileResponse(candidate, headers={"Cache-Control": "no-store"})
            return FileResponse(candidate)
        return FileResponse(index, headers={"Cache-Control": "no-store"})


def create_app(
    settings: Settings | None = None,
    *,
    secret_store: SecretStore | None = None,
    clock: Clock | None = None,
    provider_factory: ProviderFactory | None = None,
    speech_factory: SpeechFactory | None = None,
    stt_factory: SttFactory | None = None,
    talk_factory: UpstreamFactory | None = None,
    print_launch_link: bool | None = None,
    embedder: Embedder | Literal["default"] | None = "default",
) -> FastAPI:
    resolved = settings or load_settings()
    log_file = configure_logging(resolved.data_dir, resolved.log_level)
    log = structlog.get_logger("jarvis")
    platform = get_platform()
    show_link = resolved.env != "test" if print_launch_link is None else print_launch_link

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        database_path = resolved.database_path
        # D-65: a test build reads the shared keys but never changes them.
        secrets = secret_store or guard_shared_store(
            create_secret_store(resolved.secret_backend, platform.default_secret_backend),
            resolved.data_dir,
            REPO_ROOT,
        )
        # A staged restore and the pre-migration copy happen before Alembic and any connection.
        restore_state = await asyncio.to_thread(backup_service.before_migrations, resolved, secrets)
        await asyncio.to_thread(upgrade_database, database_path)
        engine = create_engine(database_path)
        runtime = Runtime(
            settings=resolved,
            engine=engine,
            sessionmaker=create_sessionmaker(engine),
            secrets=secrets,
            clock=clock or time.monotonic,
            provider_factory=provider_factory or build_provider,
            speech_factory=speech_factory or build_speech,
            stt_factory=stt_factory or build_stt,
            talk_factory=talk_factory or connect_openai,
        )
        async with runtime.sessionmaker() as session:
            await settings_service.seed(session)
            runtime.restore_state = restore_state
            if restore_state is not None:
                await _record_restore(session, restore_state)
            await system_service.load_kill_switch(runtime, session)
            runtime.auto_lock_minutes = int(await settings_service.get_value(session, "ui.auto_lock_minutes"))
        async with runtime.sessionmaker() as session:
            cipher, lock_reason = await memory_keys.load_cipher(session, runtime.secrets)
        runtime.memory = MemoryService(
            _default_embedder(resolved) if embedder == "default" else embedder,
            cipher,
            runtime.llm,
            lock_reason=lock_reason,
        )
        app.state.runtime = runtime
        app.state.database_path = database_path
        log.info(
            "startup",
            env=resolved.env,
            version=__version__,
            platform=platform.name,
            data_dir=str(resolved.data_dir),
            log_file=str(log_file),
            database_ok=check_database(database_path),
            secret_backend=runtime.secrets.backend,
            secrets_read_only=getattr(runtime.secrets, "read_only_reason", None),
            kill_switch=runtime.kill_switch_active,
            memory_available=runtime.memory.available,
            memory_locked=runtime.memory.lock_reason,
            embedding_model=runtime.memory.status()["embedding_model"],
        )
        if show_link:
            _print_launch_link(runtime)
        checker = (
            asyncio.create_task(_check_providers_forever(runtime))
            if resolved.llm_check_interval_s > 0
            else None
        )
        memory_task = asyncio.create_task(_prepare_memory(runtime))
        backup_task = (
            asyncio.create_task(backup_service.run_forever(runtime))
            if resolved.backup_check_interval_s > 0
            else None
        )
        learning_task = (
            asyncio.create_task(learning_engine.run_forever(runtime))
            if resolved.learning_check_interval_s > 0
            else None
        )
        yield
        if learning_task:
            learning_task.cancel()
            await asyncio.gather(learning_task, return_exceptions=True)
        memory_task.cancel()
        await asyncio.gather(memory_task, return_exceptions=True)
        if backup_task:
            backup_task.cancel()
            await asyncio.gather(backup_task, return_exceptions=True)
        if checker:
            checker.cancel()
            await asyncio.gather(checker, return_exceptions=True)
        # Runs (and their post-reply summary) must stop before the engine closes.
        unfinished = await runtime.runs.shutdown()
        if unfinished:
            log.warning("shutdown_runs_unfinished", count=unfinished)
        await runtime.llm.close()
        await engine.dispose()
        log.info("shutdown")

    app = FastAPI(
        title="JARVIS 2.0",
        version=__version__,
        lifespan=lifespan,
        docs_url=f"{API_PREFIX}/docs" if resolved.env == "dev" else None,
        redoc_url=None,
        openapi_url=f"{API_PREFIX}/openapi.json" if resolved.env == "dev" else None,
    )
    app.add_middleware(
        OriginHostMiddleware,
        allowed_origins=resolved.effective_allowed_origins(),
        allowed_hosts=resolved.effective_allowed_hosts(),
    )
    install_error_handlers(app)
    app.state.settings = resolved
    app.state.database_path = None

    api = APIRouter(prefix=API_PREFIX)
    for module in (
        health,
        auth,
        devices,
        system,
        settings_api,
        workspaces,
        projects,
        tasks,
        audit,
        secrets,
        providers,
        chat,
        memory,
        learning,
        profile,
        crm,
        backups,
        offline,
        voice,
        talk,
        ws,
    ):
        api.include_router(module.router)
    app.include_router(api)
    _mount_frontend(app, resolved.frontend_dist)
    return app


def main() -> None:
    try:
        settings = load_settings()
        warning = check_bind_host(settings)
    except ValueError as exc:
        raise SystemExit(f"JARVIS could not start: {exc}") from None
    if warning:
        print(f"WARNING: {warning}", file=sys.stderr, flush=True)
    app = create_app(settings)
    if warning:
        structlog.get_logger("jarvis").warning("non_loopback_bind", host=settings.host)
    # log_config=None keeps uvicorn's own loggers flowing through our redacting handlers.
    uvicorn.run(app, host=settings.host, port=settings.port, log_config=None)


if __name__ == "__main__":
    main()
