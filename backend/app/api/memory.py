"""Memory (API_SPECIFICATION §7, MEMORY_ARCHITECTURE §8). Every route is workspace-scoped."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel, Field

from app.core.errors import ApiError, not_found
from app.db.models import MemoryItem, Workspace
from app.memory import manage
from app.memory.service import MemoryService
from app.security.deps import DbDep, RuntimeDep, WorkspaceId

router = APIRouter(prefix="/memory", tags=["memory"])

Kind = Literal["fact", "preference", "assumption", "instruction", "event", "decision"]
Category = Literal["personal", "business", "project", "operational", "knowledge"]
MemType = Literal["episodic", "semantic", "procedural"]
Status = Literal["active", "pending_review", "outdated", "superseded", "deleted"]
SourceType = Literal["user_explicit", "user_implicit", "task_result", "document", "web", "feedback"]

_REJECTED = {
    "secret": "This looks like a secret (password, key or card number); it is not stored in memory",
    "client_identifier": "Client identifiers (passport, PINFL) are never stored in memory",
    "not_editable": "Deleted or replaced entries cannot be edited",
    "status_change_not_allowed": "This status change is not allowed",
}


class MemoryIn(BaseModel):
    content: str = Field(min_length=3, max_length=2000)
    kind: Kind = "fact"
    category: Category = "personal"
    type: MemType = "semantic"
    importance: int = Field(default=3, ge=1, le=5)
    project_id: str | None = None
    valid_until: str | None = None


class MemoryPatch(BaseModel):
    content: str | None = Field(default=None, min_length=3, max_length=2000)
    kind: Kind | None = None
    category: Category | None = None
    type: MemType | None = None
    importance: int | None = Field(default=None, ge=1, le=5)
    project_id: str | None = None
    valid_until: str | None = None


class StatusIn(BaseModel):
    status: Literal["active", "outdated"]
    via: Literal["memory_screen", "chat"] = "memory_screen"


class ForgetIn(BaseModel):
    query: str = Field(min_length=1, max_length=500)


def _memory(runtime: Any) -> MemoryService:
    memory: MemoryService = runtime.memory
    if not memory.available:
        raise ApiError(
            503,
            "memory_locked",
            "Memory is locked: its encryption key is missing or does not match. Restore it from a backup.",
            {"reason": memory.lock_reason},
        )
    return memory


def _rejected(exc: manage.MemoryRejected) -> ApiError:
    return ApiError(422, f"memory_{exc.reason}", _REJECTED.get(exc.reason, exc.reason))


async def _item(memory: MemoryService, db: DbDep, workspace_id: str, item_id: str) -> MemoryItem:
    item = await memory.get(db, workspace_id, item_id)
    if item is None:
        raise not_found("Memory item")
    return item


async def _workspace(db: DbDep, workspace_id: str) -> Workspace:
    workspace = await db.get(Workspace, workspace_id)
    assert workspace is not None  # WorkspaceId already checked it exists
    return workspace


@router.get("/summary")
async def memory_summary(workspace_id: WorkspaceId, db: DbDep, runtime: RuntimeDep) -> dict[str, Any]:
    """Dashboard widget: counts per status and whether memory works (also when locked)."""
    return await manage.summary(runtime.memory, db, workspace_id)


@router.get("")
async def list_memory(
    workspace_id: WorkspaceId,
    db: DbDep,
    runtime: RuntimeDep,
    q: str | None = None,
    status: Status | None = None,
    kind: Kind | None = None,
    category: Category | None = None,
    type: MemType | None = None,
    source_type: SourceType | None = None,
    project_id: str | None = None,
    since: str | None = None,
    until: str | None = None,
) -> dict[str, Any]:
    memory = _memory(runtime)
    conditions: list[Any] = []
    statuses: tuple[str, ...] = (status,) if status else ("active", "pending_review", "outdated")
    conditions.append(MemoryItem.status.in_(statuses))
    for column, value in (
        (MemoryItem.kind, kind),
        (MemoryItem.category, category),
        (MemoryItem.type, type),
        (MemoryItem.source_type, source_type),
        (MemoryItem.project_id, project_id),
    ):
        if value:
            conditions.append(column == value)
    if since:
        conditions.append(MemoryItem.created_at >= since)
    if until:
        conditions.append(MemoryItem.created_at <= until)
    if q and q.strip():
        hits = await memory.search(
            db, workspace_id, q, limit=50, budget_tokens=100_000, touch=False, statuses=statuses
        )
        ids = [h.item.id for h in hits]
        rows = {
            i.id: i for i in await memory.list_items(db, workspace_id, MemoryItem.id.in_(ids), *conditions)
        }
        items = [rows[i] for i in ids if i in rows]
        # Word search on the decrypted text as well: the meaning search can miss exact words.
        needle = q.strip().lower()
        for item in await memory.list_items(
            db, workspace_id, *conditions, order_by=MemoryItem.created_at.desc(), limit=2000
        ):
            if item.id not in rows and needle in item.content.lower():
                items.append(item)
    else:
        items = await memory.list_items(
            db, workspace_id, *conditions, order_by=MemoryItem.created_at.desc(), limit=500
        )
    return {"items": [manage.item_out(i) for i in items], "status": memory.status()}


@router.post("", status_code=201)
async def add_memory(
    body: MemoryIn, workspace_id: WorkspaceId, db: DbDep, runtime: RuntimeDep
) -> dict[str, Any]:
    memory = _memory(runtime)
    result = await manage.add(memory, db, await _workspace(db, workspace_id), body.model_dump())
    await db.commit()
    if result.action == "rejected_secret":
        raise _rejected(manage.MemoryRejected("secret"))
    if result.action == "rejected_client_data":
        raise _rejected(manage.MemoryRejected("client_identifier"))
    return {"action": result.action, "item": manage.item_out(result.item) if result.item else None}


@router.get("/review")
async def review_queue(workspace_id: WorkspaceId, db: DbDep, runtime: RuntimeDep) -> dict[str, Any]:
    """Pending entries; a pending entry that would replace another shows it as ``conflicts_with``."""
    memory = _memory(runtime)
    pending = await memory.list_items(
        db, workspace_id, MemoryItem.status == "pending_review", order_by=MemoryItem.created_at.desc()
    )
    out = []
    for item in pending:
        other = await memory.get(db, workspace_id, item.supersedes_id) if item.supersedes_id else None
        out.append({**manage.item_out(item), "conflicts_with": manage.item_out(other) if other else None})
    return {"items": out}


@router.post("/forget")
async def forget_candidates(
    body: ForgetIn, workspace_id: WorkspaceId, db: DbDep, runtime: RuntimeDep
) -> dict[str, Any]:
    """Candidates for "forget …": nothing is deleted here; the owner confirms each one."""
    memory = _memory(runtime)
    hits = await memory.search(
        db,
        workspace_id,
        body.query,
        limit=20,
        budget_tokens=100_000,
        touch=False,
        statuses=("active", "pending_review", "outdated"),
    )
    return {"items": [manage.item_out(h.item) for h in hits]}


@router.get("/export")
async def export_memory(
    workspace_id: WorkspaceId,
    db: DbDep,
    runtime: RuntimeDep,
    format: Literal["json", "md"] = "json",
) -> Response:
    memory = _memory(runtime)
    body, media = await manage.export(memory, db, await _workspace(db, workspace_id), format)
    await db.commit()
    filename = f"jarvis-memory.{format}"
    return Response(
        body.encode("utf-8"),
        media_type=f"{media}; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"', "Cache-Control": "no-store"},
    )


@router.get("/{item_id}")
async def get_memory(
    item_id: str, workspace_id: WorkspaceId, db: DbDep, runtime: RuntimeDep
) -> dict[str, Any]:
    memory = _memory(runtime)
    item = await _item(memory, db, workspace_id, item_id)
    versions = await manage.history(memory, db, item)
    return {**manage.item_out(item), "versions": [manage.item_out(v) for v in versions]}


@router.patch("/{item_id}")
async def edit_memory(
    item_id: str, body: MemoryPatch, workspace_id: WorkspaceId, db: DbDep, runtime: RuntimeDep
) -> dict[str, Any]:
    memory = _memory(runtime)
    item = await _item(memory, db, workspace_id, item_id)
    try:
        new = await manage.edit(
            memory, db, await _workspace(db, workspace_id), item, body.model_dump(exclude_unset=True)
        )
    except manage.MemoryRejected as exc:
        await db.commit()  # keep the audit record of a rejected secret
        raise _rejected(exc) from None
    await db.commit()
    return manage.item_out(new)


@router.post("/{item_id}/status")
async def change_status(
    item_id: str, body: StatusIn, workspace_id: WorkspaceId, db: DbDep, runtime: RuntimeDep
) -> dict[str, Any]:
    memory = _memory(runtime)
    item = await _item(memory, db, workspace_id, item_id)
    try:
        await manage.set_status(db, item, body.status, via=body.via)
    except manage.MemoryRejected as exc:
        raise _rejected(exc) from None
    await db.commit()
    return manage.item_out(item)


@router.delete("/{item_id}")
async def delete_memory(
    item_id: str, workspace_id: WorkspaceId, db: DbDep, runtime: RuntimeDep, hard: bool = False
) -> dict[str, Any]:
    memory = _memory(runtime)
    item = await _item(memory, db, workspace_id, item_id)
    removed = (
        await manage.hard_delete(memory, db, item) if hard else await manage.soft_delete(memory, db, item)
    )
    await db.commit()
    return {"deleted": removed, "hard": hard}
