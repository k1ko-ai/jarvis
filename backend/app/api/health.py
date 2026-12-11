"""Health endpoint (no auth): service, database and Emergency Stop state."""

import time

from fastapi import APIRouter, Request

from app import __version__
from app.db.engine import check_database

router = APIRouter()


@router.get("/health")
def health(request: Request) -> dict[str, object]:
    database_path = request.app.state.database_path
    database_ok = bool(database_path and check_database(database_path))
    runtime = getattr(request.app.state, "runtime", None)
    return {
        "status": "ok" if database_ok else "degraded",
        "version": __version__,
        "env": request.app.state.settings.env,
        "db": "ok" if database_ok else "unavailable",
        "kill_switch": bool(runtime and runtime.kill_switch_active),
        "uptime_s": int(time.monotonic() - runtime.started) if runtime else 0,
        "memory": runtime.memory.status() if runtime else None,
        # Phase 3M: "tailnet" when the phone may reach JARVIS through `tailscale serve`.
        "remote_access": "tailnet" if request.app.state.settings.tailnet_host else "off",
    }
