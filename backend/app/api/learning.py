"""L-1 learning: the cards, the owner's decisions, «Разобрать сейчас» and the learning settings.

Only the Personal workspace learns, so these routes take no ``X-Workspace-Id``.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from app.core.errors import ApiError
from app.db.models import LearningProposal, LearningRun
from app.learning import cards, engine
from app.memory.service import MemoryService
from app.security.deps import Auth, DbDep, RuntimeDep
from app.services import audit
from app.services.settings import set_value

router = APIRouter(prefix="/learning", tags=["learning"])

LISTS = {"pending": ("pending",), "decided": ("accepted", "rolled_back", "rejected", "expired")}


class LearningSettingsIn(BaseModel):
    enabled: bool | None = None
    hour: int | None = Field(default=None, ge=0, le=23)
    monthly_limit_usd: float | None = Field(default=None, ge=0, le=100)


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


def run_out(run: LearningRun | None) -> dict[str, Any] | None:
    if run is None:
        return None
    return {
        "id": run.id,
        "trigger": run.trigger,
        "status": run.status,
        "started_at": run.started_at,
        "finished_at": run.finished_at,
        "signals": run.signals,
        "proposals": run.proposals,
        "cost_usd": round(run.cost_usd, 4),
        "error_code": run.error_code,
    }


async def _status(db: Any) -> dict[str, Any]:
    await engine.expire_old(db)
    await db.commit()
    settings = await engine.read_settings(db)
    last = await db.scalar(select(LearningRun).order_by(LearningRun.started_at.desc()).limit(1))
    workspace = await engine.personal_workspace(db)
    pending = await db.scalar(
        select(func.count()).where(
            LearningProposal.status == "pending",
            LearningProposal.workspace_id == (workspace.id if workspace else ""),
        )
    )
    return {
        "enabled": bool(settings["enabled"]),
        "hour": int(settings["hour"]),
        "limit": await engine.limit_state(db),
        "pending": int(pending or 0),
        "last_run": run_out(last),
    }


@router.get("/status")
async def get_status(_ctx: Auth, db: DbDep) -> dict[str, Any]:
    return await _status(db)


@router.put("/settings")
async def put_settings(body: LearningSettingsIn, ctx: Auth, db: DbDep) -> dict[str, Any]:
    changes = body.model_dump(exclude_none=True)
    for key, value in changes.items():
        await set_value(db, f"learning.{key}", value)
    if changes:
        keys = sorted(f"learning.{k}" for k in changes)
        await audit.append(db, "settings.update", data={"keys": keys, "device_id": ctx.device_id})
    await db.commit()
    return await _status(db)


@router.get("/proposals")
async def list_proposals(
    _ctx: Auth, runtime: RuntimeDep, db: DbDep, status: Literal["pending", "decided"] = "pending"
) -> dict[str, Any]:
    memory = _memory(runtime)
    await engine.expire_old(db)
    await db.commit()
    workspace = await engine.personal_workspace(db)
    if workspace is None:
        return {"items": []}
    order = LearningProposal.created_at if status == "pending" else LearningProposal.decided_at
    rows = (
        await db.scalars(
            select(LearningProposal)
            .where(LearningProposal.workspace_id == workspace.id, LearningProposal.status.in_(LISTS[status]))
            .order_by(order.desc())
            .limit(200)
        )
    ).all()
    return {"items": [cards.proposal_out(memory, row) for row in rows]}


@router.post("/proposals/{proposal_id}/accept")
async def accept(proposal_id: str, _ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    memory = _memory(runtime)
    proposal = await cards.get(db, proposal_id)
    await cards.accept(db, memory, proposal)
    await db.commit()
    return cards.proposal_out(memory, proposal)


@router.post("/proposals/{proposal_id}/reject")
async def reject(proposal_id: str, _ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    memory = _memory(runtime)
    proposal = await cards.get(db, proposal_id)
    await cards.reject(db, proposal)
    await db.commit()
    return cards.proposal_out(memory, proposal)


@router.post("/proposals/{proposal_id}/rollback")
async def rollback(proposal_id: str, _ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    memory = _memory(runtime)
    proposal = await cards.get(db, proposal_id)
    await cards.rollback(db, memory, proposal)
    await db.commit()
    return cards.proposal_out(memory, proposal)


@router.post("/run")
async def run_now(_ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    """«Разобрать сейчас». A spent learning limit is an answer («limit_reached»), not an error."""
    _memory(runtime)
    if runtime.learning_lock.locked():
        raise ApiError(409, "conflict", "The analysis is already running")
    await db.commit()  # the analysis writes from its own session: do not hold this one's write lock
    run = await engine.run_analysis(runtime, "manual")
    return {"run": run_out(run), **{k: v for k, v in (await _status(db)).items() if k != "last_run"}}
