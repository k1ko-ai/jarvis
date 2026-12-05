"""FastAPI dependencies: DB session, authenticated session, workspace header."""

from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.db.models import AppUser, Workspace
from app.runtime import Runtime
from app.security.auth import Session


def get_runtime(request: Request) -> Runtime:
    runtime: Runtime = request.app.state.runtime
    return runtime


RuntimeDep = Annotated[Runtime, Depends(get_runtime)]


async def get_db(runtime: RuntimeDep) -> AsyncIterator[AsyncSession]:
    async with runtime.sessionmaker() as session:
        yield session


DbDep = Annotated[AsyncSession, Depends(get_db)]


@dataclass
class AuthContext:
    session: Session
    token: str
    pin_set: bool

    @property
    def device_id(self) -> str:
        return self.session.device_id


def _bearer(request: Request) -> str:
    header = request.headers.get("authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise ApiError(401, "unauthorized", "Missing or invalid session token")
    return token.strip()


async def pin_is_set(db: AsyncSession) -> bool:
    pin_hash = await db.scalar(select(AppUser.pin_hash).where(AppUser.id == 1))
    return pin_hash is not None


async def _resolve(request: Request, runtime: Runtime, db: AsyncSession) -> AuthContext:
    token = _bearer(request)
    session = runtime.sessions.get(token)
    if session is None:
        raise ApiError(401, "unauthorized", "Session expired or revoked")
    return AuthContext(session=session, token=token, pin_set=await pin_is_set(db))


def _check_lock(runtime: Runtime, ctx: AuthContext) -> None:
    if not ctx.pin_set:
        return  # nothing to unlock with yet; the client is sent to PIN setup
    idle_limit = runtime.auto_lock_minutes * 60
    if ctx.session.locked or runtime.sessions.idle_seconds(ctx.session) > idle_limit:
        ctx.session.locked = True
        raise ApiError(423, "locked", "Session is locked; unlock with the PIN")


async def auth_any(request: Request, runtime: RuntimeDep, db: DbDep) -> AuthContext:
    """Valid session, locked or not (used by /auth/unlock)."""
    return await _resolve(request, runtime, db)


async def auth_unlocked(request: Request, runtime: RuntimeDep, db: DbDep) -> AuthContext:
    """Valid, unlocked session; PIN may still be unset (used by PIN setup and /auth/me)."""
    ctx = await _resolve(request, runtime, db)
    _check_lock(runtime, ctx)
    runtime.sessions.touch(ctx.session)
    return ctx


async def auth_required(request: Request, runtime: RuntimeDep, db: DbDep) -> AuthContext:
    """Default for every protected endpoint: unlocked session and a PIN already set."""
    ctx = await auth_unlocked(request, runtime, db)
    if not ctx.pin_set:
        raise ApiError(403, "pin_required", "Set a PIN before using JARVIS")
    return ctx


AnyAuth = Annotated[AuthContext, Depends(auth_any)]
UnlockedAuth = Annotated[AuthContext, Depends(auth_unlocked)]
Auth = Annotated[AuthContext, Depends(auth_required)]


async def require_workspace(
    db: DbDep,
    _auth: Auth,
    x_workspace_id: Annotated[str | None, Header()] = None,
) -> str:
    if not x_workspace_id:
        raise ApiError(400, "workspace_required", "X-Workspace-Id header is required")
    workspace = await db.get(Workspace, x_workspace_id)
    if workspace is None:
        raise ApiError(404, "not_found", "Workspace not found")
    return workspace.id


WorkspaceId = Annotated[str, Depends(require_workspace)]
