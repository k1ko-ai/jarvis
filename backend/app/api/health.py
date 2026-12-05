"""Foundation health endpoint."""

from fastapi import APIRouter, Request

from app import __version__
from app.database import check_database

router = APIRouter()


@router.get("/health")
def health(request: Request) -> dict[str, str]:
    database_path = request.app.state.database_path
    database_ok = bool(database_path and check_database(database_path))
    return {
        "status": "ok" if database_ok else "degraded",
        "version": __version__,
        "env": request.app.state.settings.env,
        "db": "ok" if database_ok else "unavailable",
    }
