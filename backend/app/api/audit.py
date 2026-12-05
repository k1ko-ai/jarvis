"""Audit log (Activity screen) and hash-chain verification."""

from __future__ import annotations

from fastapi import APIRouter, Query
from sqlalchemy import select

from app.db.models import AuditEntry
from app.security.deps import Auth, DbDep
from app.services import audit

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("")
async def list_audit(
    _ctx: Auth,
    db: DbDep,
    action: str | None = None,
    before: int | None = Query(default=None, ge=1),
    limit: int = Query(default=50, ge=1, le=200),
) -> dict[str, object]:
    query = select(AuditEntry).order_by(AuditEntry.id.desc()).limit(limit)
    if action:
        query = query.where(AuditEntry.action.startswith(action))
    if before:
        query = query.where(AuditEntry.id < before)
    rows = (await db.scalars(query)).all()
    next_cursor = rows[-1].id if len(rows) == limit else None
    return {"items": [audit.entry_to_dict(r) for r in rows], "next_cursor": next_cursor}


@router.get("/verify")
async def verify_audit(_ctx: Auth, db: DbDep) -> dict[str, object]:
    return await audit.verify(db)
