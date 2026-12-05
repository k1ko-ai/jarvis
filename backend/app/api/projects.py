"""Projects (workspace-scoped through X-Workspace-Id)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.clock import new_id, now_iso
from app.core.errors import ApiError, not_found
from app.db.models import Project, Task
from app.repositories.scoped import ProjectRepository, TaskRepository
from app.security.deps import DbDep, WorkspaceId

router = APIRouter(prefix="/projects", tags=["projects"])

ProjectStatus = Literal["active", "paused", "done", "archived"]


class ProjectIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=4000)
    status: ProjectStatus = "active"


class ProjectPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=4000)
    status: ProjectStatus | None = None


def out(project: Project, open_tasks: int = 0) -> dict[str, object]:
    return {
        "id": project.id,
        "workspace_id": project.workspace_id,
        "name": project.name,
        "description": project.description,
        "status": project.status,
        "created_at": project.created_at,
        "open_tasks": open_tasks,
    }


async def _flush_unique(db: DbDep) -> None:
    """Flush now so a duplicate name becomes a 409, not a 500 at a later autoflush."""
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise ApiError(409, "conflict", "A project with this name already exists here") from None


@router.get("")
async def list_projects(
    workspace_id: WorkspaceId, db: DbDep, status: ProjectStatus | None = None
) -> dict[str, object]:
    repo = ProjectRepository(db, workspace_id)
    conditions = [Project.status == status] if status else []
    projects = await repo.list(*conditions, order_by=Project.created_at.desc())
    counts = dict(
        (
            await db.execute(
                select(Task.project_id, func.count())
                .where(Task.workspace_id == workspace_id, Task.status.not_in(("completed", "cancelled")))
                .group_by(Task.project_id)
            )
        ).all()
    )
    return {"items": [out(p, counts.get(p.id, 0)) for p in projects]}


@router.post("", status_code=201)
async def create_project(body: ProjectIn, workspace_id: WorkspaceId, db: DbDep) -> dict[str, object]:
    project = Project(
        id=new_id(),
        workspace_id=workspace_id,
        name=body.name.strip(),
        description=body.description,
        status=body.status,
        created_at=now_iso(),
    )
    ProjectRepository(db, workspace_id).add(project)
    await _flush_unique(db)
    await db.commit()
    return out(project)


@router.patch("/{project_id}")
async def update_project(
    project_id: str, body: ProjectPatch, workspace_id: WorkspaceId, db: DbDep
) -> dict[str, object]:
    project = await ProjectRepository(db, workspace_id).get(project_id)
    if project is None:
        raise not_found("Project")
    changes = body.model_dump(exclude_unset=True)
    if changes.get("name"):
        project.name = changes["name"].strip()
    if "description" in changes:
        project.description = changes["description"]
    if changes.get("status"):
        project.status = changes["status"]
    await _flush_unique(db)
    await db.commit()
    return out(project)


@router.delete("/{project_id}", status_code=204)
async def delete_project(project_id: str, workspace_id: WorkspaceId, db: DbDep) -> None:
    repo = ProjectRepository(db, workspace_id)
    project = await repo.get(project_id)
    if project is None:
        raise not_found("Project")
    tasks = await TaskRepository(db, workspace_id).list(Task.project_id == project_id, limit=1)
    if tasks:
        raise ApiError(409, "conflict", "The project still has tasks; move or delete them first")
    await repo.delete(project)
    await db.commit()
