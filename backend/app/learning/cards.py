"""The owner's decisions on learning cards (L-1): «Принять», «Отклонить», «Откатить».

«Принять» writes the rule into the memory of the Personal workspace through the normal memory
pipeline (secret scan, near-duplicates, versions) as the owner's own words, active at once:
the owner's button is the review. «Откатить» takes the rule out of use (``outdated``) and, if it
had replaced an older memory entry, brings that one back. Each decision is in the Journal
(``learning.accept`` / ``learning.reject`` / ``learning.rollback``) with the card, the signals it
came from and the memory entry; the rule's text stays encrypted and the Journal shows it to
the owner by reading the card (``titles``).
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import now_iso
from app.core.errors import ApiError
from app.db.models import LearningProposal, MemoryItem, Workspace
from app.memory.extract import Candidate
from app.memory.service import MemoryService
from app.services import audit


def body(memory: MemoryService, proposal: LearningProposal) -> dict[str, Any]:
    if memory.cipher is None:
        return {}
    data = json.loads(memory.cipher.decrypt_text(proposal.body_enc, proposal.id) or "{}")
    return data if isinstance(data, dict) else {}


def proposal_out(memory: MemoryService, proposal: LearningProposal) -> dict[str, Any]:
    text = body(memory, proposal)
    applied = json.loads(proposal.applied_json) if proposal.applied_json else None
    return {
        "id": proposal.id,
        "kind": proposal.kind,
        "status": proposal.status,
        "title": text.get("title", ""),
        "rule": text.get("rule", ""),
        "reason": text.get("reason", ""),
        "before": text.get("before", ""),
        "after": text.get("after", ""),
        "risk": proposal.risk,
        "evidence": json.loads(proposal.evidence_json),
        "memory_item_id": applied.get("item") if applied else None,
        "created_at": proposal.created_at,
        "decided_at": proposal.decided_at,
        "expires_at": proposal.expires_at,
    }


def _journal(proposal: LearningProposal, **extra: Any) -> dict[str, Any]:
    evidence = json.loads(proposal.evidence_json)
    return {
        "proposal": proposal.id,
        "workspace_id": proposal.workspace_id,
        "signals": [{"id": e["id"], "kind": e["kind"], "message_id": e["message_id"]} for e in evidence],
        **extra,
    }


async def get(session: AsyncSession, proposal_id: str) -> LearningProposal:
    proposal = await session.get(LearningProposal, proposal_id)
    if proposal is None:
        raise ApiError(404, "not_found", "No such learning card")
    return proposal


def _require_status(proposal: LearningProposal, *allowed: str) -> None:
    if proposal.status not in allowed:
        raise ApiError(409, "conflict", f"The card is {proposal.status}", {"status": proposal.status})


async def accept(session: AsyncSession, memory: MemoryService, proposal: LearningProposal) -> dict[str, Any]:
    _require_status(proposal, "pending")
    workspace = await session.get(Workspace, proposal.workspace_id)
    if workspace is None or workspace.kind != "personal" or workspace.contains_client_pii:
        raise ApiError(409, "conflict", "Learning applies only to the Personal workspace")
    text = body(memory, proposal)
    candidate = Candidate(
        content=str(text.get("rule", "")),
        kind=str(text.get("kind") or "preference"),
        category="operational",
        type="semantic",
        subject=str(text.get("title", ""))[:80].lower() or None,
        confidence=1.0,
        importance=4,
    )
    result = await memory.write(
        session, workspace, candidate, "user_explicit", f"learning:{proposal.id}", actor="user"
    )
    if result.item is None:
        raise ApiError(409, "learning_not_applied", "The rule could not be saved", {"reason": result.action})
    created = result.action in ("created", "superseded", "pending_review")
    if result.item.status == "pending_review":
        result.item.status = "active"  # the owner's «Принять» is the review
    applied = {"item": result.item.id, "created": created, "replaced": result.replaced_id}
    proposal.applied_json = json.dumps(applied)
    proposal.status = "accepted"
    proposal.decided_at = now_iso()
    await audit.append(
        session,
        "learning.accept",
        target=proposal.id,
        level=1,
        data=_journal(proposal, memory_item=result.item.id, replaced=result.replaced_id, new=created),
    )
    return applied


async def reject(session: AsyncSession, proposal: LearningProposal) -> None:
    _require_status(proposal, "pending")
    proposal.status = "rejected"
    proposal.decided_at = now_iso()
    await audit.append(session, "learning.reject", target=proposal.id, level=1, data=_journal(proposal))


async def rollback(session: AsyncSession, memory: MemoryService, proposal: LearningProposal) -> None:
    _require_status(proposal, "accepted")
    applied = json.loads(proposal.applied_json or "{}")
    item = await session.get(MemoryItem, applied.get("item") or "")
    restored = None
    if applied.get("created") and item is not None:
        if item.status != "active":
            raise ApiError(
                409, "conflict", "The rule was changed in Memory; change it there", {"status": item.status}
            )
        item.status = "outdated"
        item.updated_at = now_iso()
        replaced = await session.get(MemoryItem, applied.get("replaced") or "")
        if replaced is not None and replaced.status == "superseded":
            replaced.status = "active"
            replaced.updated_at = now_iso()
            restored = replaced.id
    proposal.status = "rolled_back"
    proposal.decided_at = now_iso()
    await audit.append(
        session,
        "learning.rollback",
        target=proposal.id,
        level=1,
        data=_journal(proposal, memory_item=applied.get("item"), restored=restored),
    )


async def titles(session: AsyncSession, memory: MemoryService, ids: list[str]) -> dict[str, str]:
    """The rules' titles for the Journal (decrypted here; the audit log itself holds no rule text)."""
    if not ids or memory.cipher is None:
        return {}
    rows = (await session.scalars(select(LearningProposal).where(LearningProposal.id.in_(ids)))).all()
    return {row.id: str(body(memory, row).get("title", "")) for row in rows}
