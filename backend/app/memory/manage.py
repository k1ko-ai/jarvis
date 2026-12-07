"""Owner-facing memory operations (MEMORY_ARCHITECTURE §8): versioned edits, history, review,
status changes, soft and hard deletion, purge, summary and export. All are scoped to one
workspace and audited; the text stays encrypted at rest (D-15).

Deletion removes a fact together with its older versions (they hold earlier wordings of
the same fact): soft deletion replaces the text with "[удалено]" and drops the vector and
the full-text tokens at once, so the fact is found by neither search; the row itself is
removed after 30 days or immediately with "delete forever".
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import set_committed_value

from app.core.clock import new_id, now_iso
from app.db.models import FeedbackEvent, MemoryEmbedding, MemoryItem, Workspace
from app.memory import scan
from app.memory.service import MemoryService
from app.services import audit

DELETED_TEXT = "[удалено]"
PURGE_AFTER_DAYS = 30
EDITABLE = ("content", "kind", "category", "type", "importance", "valid_until", "project_id")
STATUS_CHANGES = {"active": ("pending_review", "outdated"), "outdated": ("active", "pending_review")}


class MemoryRejected(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


def item_out(item: MemoryItem) -> dict[str, Any]:
    return {
        "id": item.id,
        "workspace_id": item.workspace_id,
        "project_id": item.project_id,
        "content": item.content,
        "subject": item.subject,
        "type": item.type,
        "category": item.category,
        "kind": item.kind,
        "status": item.status,
        "source_type": item.source_type,
        "source_ref": item.source_ref,
        "confidence": round(item.confidence, 2),
        "importance": item.importance,
        "valid_until": item.valid_until,
        "access_count": item.access_count,
        "last_accessed_at": item.last_accessed_at,
        "supersedes_id": item.supersedes_id,
        "created_at": item.created_at,
        "updated_at": item.updated_at,
    }


async def older_versions(svc: MemoryService, session: AsyncSession, item: MemoryItem) -> list[MemoryItem]:
    chain: list[MemoryItem] = []
    seen = {item.id}
    current = item
    while current.supersedes_id and current.supersedes_id not in seen:
        previous = await svc.get(session, item.workspace_id, current.supersedes_id)
        if previous is None:
            break
        chain.append(previous)
        seen.add(previous.id)
        current = previous
    return chain


async def newer_versions(svc: MemoryService, session: AsyncSession, item: MemoryItem) -> list[MemoryItem]:
    chain: list[MemoryItem] = []
    seen = {item.id}
    current = item
    while True:
        found = await svc.list_items(
            session, item.workspace_id, MemoryItem.supersedes_id == current.id, limit=1
        )
        if not found or found[0].id in seen:
            return chain
        chain.append(found[0])
        seen.add(found[0].id)
        current = found[0]


async def history(svc: MemoryService, session: AsyncSession, item: MemoryItem) -> list[MemoryItem]:
    """Every version of the fact, newest first (the item itself included)."""
    newer = await newer_versions(svc, session, item)
    older = await older_versions(svc, session, item)
    return [*reversed(newer), item, *older]


async def edit(
    svc: MemoryService, session: AsyncSession, workspace: Workspace, item: MemoryItem, changes: dict[str, Any]
) -> MemoryItem:
    """The owner's edit is a new version; the old one becomes ``superseded`` (history)."""
    if item.status in ("deleted", "superseded"):
        raise MemoryRejected("not_editable")
    content = str(changes.get("content", item.content)).strip()
    reason = scan.rejection_reason(content)
    if reason is not None:
        await audit.append(session, "memory.rejected", data={"reason": reason, "workspace_id": workspace.id})
        raise MemoryRejected(reason)
    now = now_iso()
    new = MemoryItem(
        id=new_id(),
        workspace_id=workspace.id,
        project_id=changes.get("project_id", item.project_id),
        type=changes.get("type", item.type),
        category=changes.get("category", item.category),
        kind=changes.get("kind", item.kind),
        content="",
        confidence=1.0,
        status="active",
        source_type="user_explicit",
        source_ref=item.id,
        valid_from=now,
        valid_until=changes.get("valid_until", item.valid_until),
        importance=int(changes.get("importance", item.importance)),
        supersedes_id=item.id,
        created_at=now,
        updated_at=now,
    )
    await _store(svc, session, new, content, item.subject)
    item.status = "superseded"
    item.updated_at = now
    await audit.append(session, "memory.edit", target=new.id, level=1, data={"previous": item.id})
    return new


async def add(svc: MemoryService, session: AsyncSession, workspace: Workspace, values: dict[str, Any]) -> Any:
    """Manual add from the Memory screen: the normal pipeline (scan, dedupe) as the owner's words."""
    from app.memory.extract import Candidate

    candidate = Candidate(
        content=str(values["content"]).strip(),
        kind=values.get("kind") or "fact",
        category=values.get("category") or "personal",
        type=values.get("type") or "semantic",
        importance=int(values.get("importance") or 3),
        valid_until=values.get("valid_until"),
    )
    result = await svc.write(session, workspace, candidate, "user_explicit", "memory_screen", actor="user")
    if result.item is not None and values.get("project_id"):
        result.item.project_id = values["project_id"]
    return result


async def _store(
    svc: MemoryService, session: AsyncSession, item: MemoryItem, content: str, subject: str | None
) -> None:
    _, store = svc._require()
    svc._seal(item, content, subject)
    session.add(item)
    await session.flush()
    set_committed_value(item, "content", content)
    set_committed_value(item, "subject", subject)
    item._jarvis_plain = True  # type: ignore[attr-defined]
    await svc._index(session, item, content)
    vector = await svc._embed_passage(content)
    if vector is not None and svc.embedder is not None:
        await store.upsert(session, item.id, svc.embedder.name, vector)
        item.embedding_model = svc.embedder.name


async def set_status(
    session: AsyncSession, item: MemoryItem, status: str, *, actor: str = "user", via: str = "memory_screen"
) -> None:
    if item.status not in STATUS_CHANGES.get(status, ()):
        raise MemoryRejected("status_change_not_allowed")
    previous = item.status
    item.status = status
    item.updated_at = now_iso()
    if status == "outdated":
        # Feedback for the learning loop; the memory text itself never leaves the encrypted row.
        session.add(
            FeedbackEvent(
                id=new_id(),
                workspace_id=item.workspace_id,
                kind="correction",
                message_id=None,
                conversation_id=None,
                content=f"memory:{item.id} outdated",
                agent_id=None,
                provider_id=None,
                model=None,
                model_role=None,
                created_at=now_iso(),
            )
        )
    await audit.append(
        session,
        "memory.status",
        actor=actor,
        target=item.id,
        level=1,
        data={"from": previous, "to": status, "via": via},
    )


async def soft_delete(
    svc: MemoryService, session: AsyncSession, item: MemoryItem, *, actor: str = "user"
) -> int:
    """Delete the fact and its older versions: text replaced, vector and index tokens dropped."""
    victims = [item, *await older_versions(svc, session, item)]
    now = now_iso()
    for victim in victims:
        svc._seal(victim, DELETED_TEXT, None)
        victim.status = "deleted"
        victim.embedding_model = None
        victim.updated_at = now
        await session.execute(delete(MemoryEmbedding).where(MemoryEmbedding.item_id == victim.id))
        await session.execute(text("DELETE FROM memory_fts WHERE item_id = :id"), {"id": victim.id})
    await session.flush()
    for victim in victims:
        set_committed_value(victim, "content", DELETED_TEXT)
        set_committed_value(victim, "subject", None)
    await audit.append(
        session,
        "memory.delete",
        actor=actor,
        target=item.id,
        level=1,
        data={"items": len(victims), "hard": False},
    )
    return len(victims)


async def hard_delete(
    svc: MemoryService, session: AsyncSession, item: MemoryItem, *, actor: str = "user"
) -> int:
    """Remove the rows for good (the fact and its older versions)."""
    victims = [item, *await older_versions(svc, session, item)]
    for victim in victims:
        await session.delete(victim)
    await session.flush()
    await audit.append(
        session,
        "memory.delete",
        actor=actor,
        target=item.id,
        level=1,
        data={"items": len(victims), "hard": True},
    )
    return len(victims)


async def purge_deleted(session: AsyncSession, days: int = PURGE_AFTER_DAYS) -> int:
    """Rows soft-deleted more than ``days`` ago are removed (their text is already gone)."""
    cutoff = (datetime.now(UTC) - timedelta(days=days)).isoformat().replace("+00:00", "Z")
    ids = (
        await session.scalars(
            select(MemoryItem.id).where(MemoryItem.status == "deleted", MemoryItem.updated_at < cutoff)
        )
    ).all()
    if ids:
        await session.execute(delete(MemoryItem).where(MemoryItem.id.in_(ids)))
        await audit.append(session, "memory.purge", actor="jarvis", data={"items": len(ids)})
    return len(ids)


async def summary(svc: MemoryService, session: AsyncSession, workspace_id: str) -> dict[str, Any]:
    rows = (
        await session.execute(
            select(MemoryItem.status, func.count(), func.max(MemoryItem.created_at))
            .where(MemoryItem.workspace_id == workspace_id)
            .group_by(MemoryItem.status)
        )
    ).all()
    counts = {status: count for status, count, _ in rows}
    last = max((latest for _, _, latest in rows if latest), default=None)
    return {
        **svc.status(),
        "counts": {
            s: counts.get(s, 0) for s in ("active", "pending_review", "outdated", "superseded", "deleted")
        },
        "last_written_at": last,
    }


async def export(
    svc: MemoryService, session: AsyncSession, workspace: Workspace, fmt: str
) -> tuple[str, str]:
    """(body, media type) of every non-deleted item of the workspace, decrypted."""
    items = await svc.list_items(
        session,
        workspace.id,
        MemoryItem.status.in_(("active", "pending_review", "outdated", "superseded")),
        order_by=MemoryItem.created_at,
    )
    await audit.append(
        session, "memory.export", data={"format": fmt, "items": len(items), "workspace_id": workspace.id}
    )
    if fmt == "json":
        body = {
            "workspace": {"id": workspace.id, "name": workspace.name},
            "exported_at": now_iso(),
            "items": [item_out(i) for i in items],
        }
        return json.dumps(body, ensure_ascii=False, indent=2), "application/json"
    lines = [f"# JARVIS memory — {workspace.name}", "", f"Exported {now_iso()}", ""]
    for status in ("active", "pending_review", "outdated", "superseded"):
        group = [i for i in items if i.status == status]
        if not group:
            continue
        lines += [f"## {status}", ""]
        for i in group:
            lines.append(
                f"- **{i.kind}** ({i.category}, {i.created_at[:10]}, {i.source_type}, "
                f"conf {i.confidence:.1f}): {i.content}"
            )
        lines.append("")
    return "\n".join(lines), "text/markdown"
