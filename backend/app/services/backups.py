"""Backups in the running app (D-17): manual and daily backups, verification, rotation, the
restore marker, and the start-up steps that run before migrations."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import structlog
from sqlalchemy.ext.asyncio import AsyncSession

from app import __version__
from app.config import Settings
from app.db.engine import head_revision
from app.ops import backup
from app.platform.secrets import SecretStore
from app.runtime import Runtime
from app.services import audit

log = structlog.get_logger("jarvis.backup")


def backups_dir(settings: Settings) -> Path:
    return settings.data_dir / "backups"


def password_set(secrets: SecretStore) -> bool:
    return bool(secrets.get(backup.PASSWORD_SECRET))


def _password(secrets: SecretStore) -> str:
    password = secrets.get(backup.PASSWORD_SECRET)
    if not password:
        raise backup.BackupError(
            "backup_password_not_set", "Set the backup password in Settings → Backup first"
        )
    return password


async def create_now(
    runtime: Runtime, kind: str = "manual", session: AsyncSession | None = None
) -> backup.BackupInfo:
    """Create, verify and rotate; the result (verified or not) is audited in ``session`` (the
    request's own, which already holds the write lock) or in a new one."""
    password = _password(runtime.secrets)
    folder = backups_dir(runtime.settings)
    if runtime.backup_lock.locked():
        raise backup.BackupError("backup_busy", "A backup is already being made")
    async with runtime.backup_lock:
        item = await asyncio.to_thread(
            backup.create,
            runtime.settings.database_path,
            folder,
            password,
            kind=kind,
            app_version=__version__,
            memory_key=runtime.secrets.get(backup.MEMORY_KEY_SECRET),
        )
        try:
            checked = await asyncio.to_thread(backup.verify, folder / item.id, password)
        except backup.BackupError as exc:
            checked = backup.info(folder / item.id)
            checked.error = checked.error or exc.code
        checked.counts = item.counts
        removed = await asyncio.to_thread(backup.rotate, folder)
    entry = {"kind": kind, "verified": bool(checked.verified), "rotated": len(removed)}
    actor = "user" if kind == "manual" else "jarvis"
    if session is not None:
        await audit.append(session, "backup.create", actor=actor, target=item.id, data=entry)
        await session.commit()
    else:
        async with runtime.sessionmaker() as own:
            await audit.append(own, "backup.create", actor=actor, target=item.id, data=entry)
            await own.commit()
    log.info("backup_created", backup=item.id, kind=kind, verified=checked.verified, rotated=len(removed))
    return checked


def due_daily(items: list[backup.BackupInfo], now: datetime | None = None) -> bool:
    """No verified regular backup today (local time of the computer)."""
    today = (now or datetime.now(UTC)).astimezone().date()
    for item in items:
        created = datetime.fromisoformat(item.created_at.replace("Z", "+00:00")).astimezone().date()
        if item.kind != "pre_restore" and item.verified and created == today:
            return False
    return True


async def daily_if_due(runtime: Runtime) -> backup.BackupInfo | None:
    if not password_set(runtime.secrets):
        return None
    items = await asyncio.to_thread(backup.list_backups, backups_dir(runtime.settings))
    if not due_daily(items):
        return None
    return await create_now(runtime, "daily")


async def run_forever(runtime: Runtime) -> None:
    """Daily backup at the first check of each day (start-up, then every interval)."""
    while True:
        try:
            await daily_if_due(runtime)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # a failing backup must never stop the backend; status shows it
            log.warning("backup_daily_failed", error_type=type(exc).__name__, code=getattr(exc, "code", None))
        await asyncio.sleep(runtime.settings.backup_check_interval_s)


def status(runtime: Runtime) -> dict[str, Any]:
    items = backup.list_backups(backups_dir(runtime.settings))
    return {
        "password_set": password_set(runtime.secrets),
        "items": [i.out() for i in items],
        "last_success_at": backup.last_success(items),
        "stale": backup.is_stale(items),
        "pending_restore": backup.pending_restore(runtime.settings.data_dir),
        "last_restore": runtime.restore_state,
        "folder": str(backups_dir(runtime.settings)),
    }


def before_migrations(settings: Settings, secrets: SecretStore) -> dict[str, Any] | None:
    """Start-up, before Alembic and before any connection: apply a staged restore, then copy the
    database if migrations are about to change it. Returns what happened to a restore."""
    folder = backups_dir(settings)
    state: dict[str, Any] | None = None
    marker = backup.pending_restore(settings.data_dir)
    if marker is not None:
        state = {"backup": marker.get("backup"), "requested_at": marker.get("requested_at")}
        try:
            applied = backup.apply_restore(
                settings.database_path,
                folder,
                settings.data_dir,
                _password(secrets),
                current_memory_key=secrets.get(backup.MEMORY_KEY_SECRET),
                app_version=__version__,
            )
        except backup.BackupError as exc:
            backup.cancel_restore(settings.data_dir)
            state.update(ok=False, error=exc.code)
            log.error("backup_restore_failed", backup=state["backup"], code=exc.code)
        else:
            if applied is not None:
                memory_key = "kept"
                if applied.memory_key and secrets.get(backup.MEMORY_KEY_SECRET) != applied.memory_key:
                    if getattr(secrets, "writable", True):
                        secrets.set(backup.MEMORY_KEY_SECRET, applied.memory_key)
                        memory_key = "restored"
                    else:
                        # A read-only store (JARVIS_SECRET_* variables): the owner must copy the
                        # key into the host settings; memory stays locked until then.
                        memory_key = "not_storable"
                        log.error("backup_memory_key_not_storable", backup=applied.backup)
                state.update(ok=True, pre_restore=applied.pre_restore, error=None, memory_key=memory_key)
                log.warning("backup_restored", backup=applied.backup, pre_restore=applied.pre_restore)
    copy = backup.pre_migration_copy(settings.database_path, folder, head_revision())
    if copy is not None:
        log.info("backup_pre_migration", file=copy.name)
    return state
