"""Manual tasks (workspace-scoped): CRUD, validated status changes, dashboard views."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Query
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.clock import new_id, now_iso, parse_iso, to_iso
from app.core.errors import ApiError, not_found
from app.db.models import Task
from app.repositories.scoped import ProjectRepository, TaskRepository
from app.security.deps import DbDep, WorkspaceId
from app.services import audit
from app.services.settings import get_user
from app.services.tasks import MANUAL_TRANSITIONS, STATUSES, apply_status, check_transition, view_filter

router = APIRouter(prefix="/tasks", tags=["tasks"])

Priority = Literal["low", "normal", "high", "urgent"]
Status = Literal[
    "inbox",
    "planned",
    "in_progress",
    "waiting",
    "needs_approval",
    "blocked",
    "completed",
    "failed",
    "cancelled",
]
View = Literal["today", "overdue", "waiting", "blocked", "upcoming"]


def _normalize_time(value: str | None) -> str | None:
    if value is None or value == "":
        return None
    try:
        return to_iso(parse_iso(value))
    except ValueError:
        raise ValueError("must be an ISO-8601 timestamp with timezone") from None


class TaskIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=10000)
    priority: Priority = "normal"
    deadline: str | None = None
    project_id: str | None = None
    follow_up: str | None = Field(default=None, max_length=2000)
    follow_up_at: str | None = None
    # Phase 3M: made by the phone for a task created offline; a repeat returns the stored task.
    client_task_id: str | None = Field(
        default=None, min_length=10, max_length=40, pattern=r"^[0-9A-Za-z_-]+$"
    )

    _times = field_validator("deadline", "follow_up_at")(_normalize_time)


class TaskPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=10000)
    priority: Priority | None = None
    deadline: str | None = None
    project_id: str | None = None
    follow_up: str | None = Field(default=None, max_length=2000)
    follow_up_at: str | None = None
    status: Status | None = None
    status_reason: str | None = Field(default=None, max_length=500)

    _times = field_validator("deadline", "follow_up_at")(_normalize_time)


def out(task: Task) -> dict[str, object]:
    return {
        "id": task.id,
        "workspace_id": task.workspace_id,
        "project_id": task.project_id,
        "title": task.title,
        "description": task.description,
        "status": task.status,
        "status_reason": task.status_reason,
        "priority": task.priority,
        "deadline": task.deadline,
        "follow_up": task.follow_up,
        "follow_up_at": task.follow_up_at,
        "origin": task.origin,
        "client_task_id": task.client_task_id,
        "created_at": task.created_at,
        "updated_at": task.updated_at,
        "started_at": task.started_at,
        "completed_at": task.completed_at,
        "allowed_status": sorted(MANUAL_TRANSITIONS[task.status]),
    }


async def _check_project(db: DbDep, workspace_id: str, project_id: str | None) -> None:
    if project_id and await ProjectRepository(db, workspace_id).get(project_id) is None:
        raise ApiError(422, "validation_error", "Project not found in this workspace")


@router.get("")
async def list_tasks(
    workspace_id: WorkspaceId,
    db: DbDep,
    view: View | None = None,
    status: list[Status] | None = Query(default=None),
    priority: Priority | None = None,
    project_id: str | None = None,
    limit: int = Query(default=200, ge=1, le=500),
) -> dict[str, object]:
    repo = TaskRepository(db, workspace_id)
    conditions = []
    order_by: tuple[object, ...] = (Task.created_at.desc(),)
    if view:
        user = await get_user(db)
        condition, order_by = view_filter(view, user.timezone)
        conditions.append(condition)
    if status:
        conditions.append(Task.status.in_(status))
    if priority:
        conditions.append(Task.priority == priority)
    if project_id:
        conditions.append(Task.project_id == project_id)
    tasks = await repo.list(*conditions, order_by=order_by, limit=limit)
    return {"items": [out(t) for t in tasks]}


async def _by_client_id(db: DbDep, workspace_id: str, client_task_id: str) -> Task | None:
    found: Task | None = await db.scalar(
        select(Task).where(Task.workspace_id == workspace_id, Task.client_task_id == client_task_id)
    )
    return found


@router.post("", status_code=201)
async def create_task(body: TaskIn, workspace_id: WorkspaceId, db: DbDep) -> Any:
    if body.client_task_id:
        existing = await _by_client_id(db, workspace_id, body.client_task_id)
        if existing is not None:  # the phone's outbox re-sent it: nothing new is created
            return JSONResponse(out(existing), status_code=200)
    await _check_project(db, workspace_id, body.project_id)
    now = now_iso()
    task = Task(
        id=new_id(),
        workspace_id=workspace_id,
        project_id=body.project_id,
        title=body.title.strip(),
        description=body.description,
        status="inbox",
        priority=body.priority,
        deadline=body.deadline,
        follow_up=body.follow_up,
        follow_up_at=body.follow_up_at,
        origin="manual",
        assigned_agent="owner",
        client_task_id=body.client_task_id,
        created_at=now,
        updated_at=now,
    )
    TaskRepository(db, workspace_id).add(task)
    try:
        await db.commit()
    except IntegrityError:  # the same task arrived twice at once: return the one that won
        await db.rollback()
        existing = await _by_client_id(db, workspace_id, body.client_task_id or "")
        if existing is None:
            raise
        return JSONResponse(out(existing), status_code=200)
    return out(task)


@router.get("/{task_id}")
async def get_task(task_id: str, workspace_id: WorkspaceId, db: DbDep) -> dict[str, object]:
    task = await TaskRepository(db, workspace_id).get(task_id)
    if task is None:
        raise not_found("Task")
    return out(task)


@router.patch("/{task_id}")
async def update_task(
    task_id: str, body: TaskPatch, workspace_id: WorkspaceId, db: DbDep
) -> dict[str, object]:
    task = await TaskRepository(db, workspace_id).get(task_id)
    if task is None:
        raise not_found("Task")
    changes = body.model_dump(exclude_unset=True)
    if "project_id" in changes:
        await _check_project(db, workspace_id, changes["project_id"])
    new_status = changes.pop("status", None)
    reason = changes.pop("status_reason", None)
    deadline_after = changes["deadline"] if "deadline" in changes else task.deadline
    if new_status and new_status != task.status:
        check_transition(task, new_status, deadline_after)
    for key, value in changes.items():
        if key == "title":
            if not value:
                raise ApiError(422, "validation_error", "Title cannot be empty")
            value = value.strip()
        setattr(task, key, value)
    now = now_iso()
    if new_status and new_status != task.status:
        old = task.status
        apply_status(task, new_status, now)
        task.status_reason = reason
        await audit.append(
            db,
            "task.status",
            target=task.id,
            data={"from": old, "to": new_status, "workspace_id": workspace_id},
        )
    elif "status_reason" in body.model_fields_set:
        task.status_reason = reason
    task.updated_at = now
    await db.commit()
    return out(task)


@router.delete("/{task_id}", status_code=204)
async def delete_task(task_id: str, workspace_id: WorkspaceId, db: DbDep) -> None:
    repo = TaskRepository(db, workspace_id)
    task = await repo.get(task_id)
    if task is None:
        raise not_found("Task")
    await audit.append(db, "task.delete", target=task.id, data={"status": task.status})
    await repo.delete(task)
    await db.commit()


__all__ = ["STATUSES", "router"]
