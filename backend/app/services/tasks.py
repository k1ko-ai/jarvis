"""Manual task list (Phase 1): status transitions and dashboard views.

Transitions follow TASK_ENGINE §3, with the manual-task rules from §3b (D-09):
``needs_approval`` and ``failed`` are set only by the Execution Core (Phase 4+),
``completed`` and ``cancelled`` are terminal.
"""

from __future__ import annotations

from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import and_, case, or_

from app.core.clock import to_iso, utcnow
from app.core.errors import ApiError
from app.db.models import Task

STATUSES = (
    "inbox",
    "planned",
    "in_progress",
    "waiting",
    "needs_approval",
    "blocked",
    "completed",
    "failed",
    "cancelled",
)
PRIORITIES = ("low", "normal", "high", "urgent")
TERMINAL = frozenset({"completed", "cancelled"})
SYSTEM_ONLY = frozenset({"needs_approval", "failed"})

MANUAL_TRANSITIONS: dict[str, frozenset[str]] = {
    "inbox": frozenset({"planned", "in_progress", "waiting", "blocked", "completed", "cancelled"}),
    "planned": frozenset({"in_progress", "waiting", "blocked", "completed", "cancelled"}),
    "in_progress": frozenset({"planned", "waiting", "blocked", "completed", "cancelled"}),
    "waiting": frozenset({"in_progress", "planned", "cancelled"}),
    "blocked": frozenset({"planned", "in_progress", "cancelled"}),
    "needs_approval": frozenset({"cancelled"}),
    "failed": frozenset({"planned", "cancelled"}),
    "completed": frozenset(),
    "cancelled": frozenset(),
}

_PRIORITY_RANK = case({"urgent": 0, "high": 1, "normal": 2, "low": 3}, value=Task.priority, else_=4)


def check_transition(task: Task, new_status: str, deadline_after: str | None) -> None:
    current = task.status
    if new_status == current:
        return
    if new_status not in STATUSES:
        raise ApiError(422, "validation_error", f"Unknown status: {new_status}")
    if new_status in SYSTEM_ONLY:
        raise ApiError(
            409,
            "invalid_transition",
            f"Status '{new_status}' is set by JARVIS, not manually",
            {"from": current, "to": new_status},
        )
    if new_status not in MANUAL_TRANSITIONS[current]:
        raise ApiError(
            409,
            "invalid_transition",
            f"Cannot move a task from '{current}' to '{new_status}'",
            {"from": current, "to": new_status, "allowed": sorted(MANUAL_TRANSITIONS[current])},
        )
    if current == "inbox" and new_status == "planned" and not deadline_after:
        raise ApiError(
            409,
            "invalid_transition",
            "Set a deadline before planning a task",
            {"from": current, "to": new_status},
        )


def apply_status(task: Task, new_status: str, now_iso: str) -> None:
    task.status = new_status
    if new_status == "in_progress" and task.started_at is None:
        task.started_at = now_iso
    if new_status == "completed":
        task.completed_at = now_iso


def day_bounds(timezone: str, now: datetime | None = None) -> tuple[str, str]:
    """Start of today and start of tomorrow in the owner's timezone, as UTC ISO strings."""
    zone = ZoneInfo(timezone)
    local_now = (now or utcnow()).astimezone(zone)
    start = datetime.combine(local_now.date(), time.min, tzinfo=zone)
    return to_iso(start), to_iso(start + timedelta(days=1))


OPEN = Task.status.not_in(("completed", "cancelled"))
OPEN_NOT_FAILED = Task.status.not_in(("completed", "cancelled", "failed"))


def view_filter(view: str, timezone: str, now: datetime | None = None):  # type: ignore[no-untyped-def]
    """SQL conditions and ordering for the named views (TASK_ENGINE §3a)."""
    now_dt = now or utcnow()
    _today_start, tomorrow_start = day_bounds(timezone, now_dt)
    if view == "today":
        return (
            and_(OPEN_NOT_FAILED, or_(Task.deadline < tomorrow_start, Task.priority.in_(("high", "urgent")))),
            (_PRIORITY_RANK, Task.deadline.is_(None), Task.deadline),
        )
    if view == "overdue":
        return (
            and_(OPEN_NOT_FAILED, Task.deadline.is_not(None), Task.deadline < to_iso(now_dt)),
            (Task.deadline,),
        )
    if view == "waiting":
        return Task.status.in_(("waiting", "needs_approval")), (Task.updated_at.desc(),)
    if view == "blocked":
        return Task.status == "blocked", (Task.updated_at.desc(),)
    if view == "upcoming":
        horizon = to_iso(now_dt + timedelta(days=7))
        return (
            and_(OPEN_NOT_FAILED, Task.deadline >= to_iso(now_dt), Task.deadline < horizon),
            (Task.deadline,),
        )
    raise ApiError(422, "validation_error", f"Unknown view: {view}")
