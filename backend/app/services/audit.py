"""Append-only audit log with a SHA-256 hash chain (SECURITY_ARCHITECTURE, Phase 1 baseline).

Each row's hash covers its own fields and the previous row's hash, so editing or
deleting any row (after bypassing the triggers) breaks the chain at that row.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import now_iso
from app.db.models import AuditEntry
from app.security.redaction import redact_obj

GENESIS_HASH = "0" * 64


def _row_hash(
    prev_hash: str,
    ts: str,
    actor: str,
    action: str,
    target: str | None,
    level: int | None,
    decision: str | None,
    data_json: str | None,
    task_id: str | None,
) -> str:
    payload = json.dumps(
        [prev_hash, ts, actor, action, target, level, decision, data_json, task_id],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


async def append(
    session: AsyncSession,
    action: str,
    *,
    actor: str = "user",
    target: str | None = None,
    data: dict[str, Any] | None = None,
    level: int | None = None,
    decision: str | None = None,
    task_id: str | None = None,
) -> AuditEntry:
    """Add an audit row to the session's transaction (the caller commits)."""
    last = await session.scalar(select(AuditEntry.hash).order_by(AuditEntry.id.desc()).limit(1))
    prev_hash = last or GENESIS_HASH
    ts = now_iso()
    data_json = (
        json.dumps(redact_obj(data), ensure_ascii=False, sort_keys=True) if data is not None else None
    )
    entry = AuditEntry(
        ts=ts,
        actor=actor,
        action=action,
        target=target,
        level=level,
        decision=decision,
        data_json=data_json,
        task_id=task_id,
        prev_hash=prev_hash,
        hash=_row_hash(prev_hash, ts, actor, action, target, level, decision, data_json, task_id),
    )
    session.add(entry)
    await session.flush()
    return entry


async def verify(session: AsyncSession) -> dict[str, Any]:
    """Recompute the chain. Returns {ok, checked, broken_at?}."""
    expected_prev = GENESIS_HASH
    checked = 0
    rows = await session.stream_scalars(select(AuditEntry).order_by(AuditEntry.id))
    async for row in rows:
        recomputed = _row_hash(
            row.prev_hash,
            row.ts,
            row.actor,
            row.action,
            row.target,
            row.level,
            row.decision,
            row.data_json,
            row.task_id,
        )
        if row.prev_hash != expected_prev or row.hash != recomputed:
            return {"ok": False, "checked": checked, "broken_at": row.id}
        expected_prev = row.hash
        checked += 1
    return {"ok": True, "checked": checked}


def entry_to_dict(entry: AuditEntry) -> dict[str, Any]:
    return {
        "id": entry.id,
        "ts": entry.ts,
        "actor": entry.actor,
        "action": entry.action,
        "target": entry.target,
        "decision": entry.decision,
        "data": json.loads(entry.data_json) if entry.data_json else None,
    }
