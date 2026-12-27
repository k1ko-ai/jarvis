"""Workspaces (the scope for projects, tasks and, later, memory and chat)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.clock import new_id, now_iso
from app.core.errors import ApiError, not_found
from app.db.models import Workspace
from app.security.deps import Auth, DbDep
from app.services import audit

router = APIRouter(prefix="/workspaces", tags=["workspaces"])

Color = Field(default=None, pattern=r"^#[0-9A-Fa-f]{6}$")


class WorkspaceIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["company", "brand", "project_group"] = "company"
    color: str | None = Color
    language: Literal["ru", "en", "uz"] = "ru"
    currency: str = Field(default="UZS", pattern=r"^[A-Z]{3}$")
    contains_client_pii: bool = False
    client_chat: bool = False  # UZ-1: «Ответы клиентам»


class WorkspacePatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    color: str | None = Color
    language: Literal["ru", "en", "uz"] | None = None
    currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    contains_client_pii: bool | None = None
    client_chat: bool | None = None


def out(ws: Workspace) -> dict[str, object]:
    return {
        "id": ws.id,
        "name": ws.name,
        "kind": ws.kind,
        "color": ws.color,
        "language": ws.language,
        "currency": ws.currency,
        "contains_client_pii": bool(ws.contains_client_pii),
        "client_chat": bool(ws.client_chat),
        "archived": bool(ws.archived),
        "created_at": ws.created_at,
    }


async def _flush_unique(db: DbDep) -> None:
    """Flush now so a duplicate name becomes a 409, not a 500 at a later autoflush."""
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise ApiError(409, "conflict", "A workspace with this name already exists") from None


@router.get("")
async def list_workspaces(_ctx: Auth, db: DbDep, include_archived: bool = False) -> dict[str, object]:
    query = select(Workspace).order_by(Workspace.kind != "personal", Workspace.created_at)
    if not include_archived:
        query = query.where(Workspace.archived == 0)
    return {"items": [out(w) for w in (await db.scalars(query)).all()]}


@router.post("", status_code=201)
async def create_workspace(body: WorkspaceIn, _ctx: Auth, db: DbDep) -> dict[str, object]:
    ws = Workspace(
        id=new_id(),
        name=body.name.strip(),
        kind=body.kind,
        color=body.color or "#5B8DEF",
        language=body.language,
        currency=body.currency,
        contains_client_pii=int(body.contains_client_pii),
        client_chat=int(body.client_chat),
        archived=0,
        created_at=now_iso(),
    )
    db.add(ws)
    await _flush_unique(db)
    await audit.append(
        db,
        "workspace.create",
        target=ws.id,
        data={"name": ws.name, "contains_client_pii": body.contains_client_pii},
    )
    await db.commit()
    return out(ws)


@router.patch("/{workspace_id}")
async def update_workspace(
    workspace_id: str, body: WorkspacePatch, _ctx: Auth, db: DbDep
) -> dict[str, object]:
    ws = await db.get(Workspace, workspace_id)
    if ws is None:
        raise not_found("Workspace")
    changes = body.model_dump(exclude_none=True)
    if "name" in changes:
        ws.name = changes["name"].strip()
    for key in ("color", "language", "currency"):
        if key in changes:
            setattr(ws, key, changes[key])
    if "contains_client_pii" in changes:
        ws.contains_client_pii = int(changes["contains_client_pii"])
    if "client_chat" in changes:
        if ws.kind == "personal" and changes["client_chat"]:
            raise ApiError(409, "conflict", "Personal cannot answer clients")
        ws.client_chat = int(changes["client_chat"])
    await _flush_unique(db)
    if changes:
        await audit.append(db, "workspace.update", target=ws.id, data={"changes": changes})
    await db.commit()
    return out(ws)


@router.post("/{workspace_id}/archive")
async def archive_workspace(
    workspace_id: str, _ctx: Auth, db: DbDep, archived: bool = True
) -> dict[str, object]:
    ws = await db.get(Workspace, workspace_id)
    if ws is None:
        raise not_found("Workspace")
    if ws.kind == "personal" and archived:
        raise ApiError(409, "conflict", "The Personal workspace cannot be archived")
    ws.archived = int(archived)
    await audit.append(db, "workspace.archive" if archived else "workspace.unarchive", target=ws.id)
    await db.commit()
    return out(ws)
