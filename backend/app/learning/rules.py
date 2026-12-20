"""The rules the owner accepted (L-1), given to every chat answer and live conversation in Personal.

Memory is recalled by the words of the question, so «answer shorter» would rarely be found for an
ordinary question. The accepted rules therefore go with every turn as their own block. Only the
Personal workspace has them; a rule edited or marked outdated in Memory is no longer given.
"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import LearningProposal, MemoryItem, Workspace

MAX_RULES = 20

HEADER = (
    "<learned_rules>\n"
    "Rules the owner accepted from their own feedback (Settings → Обучение). Follow them unless "
    "the owner's current words say otherwise; do not mention them."
)


async def block(session: AsyncSession, memory: Any, workspace: Workspace | None) -> str | None:
    if workspace is None or workspace.kind != "personal" or workspace.contains_client_pii:
        return None
    if memory is None or not memory.available:
        return None
    rows = (
        await session.scalars(
            select(LearningProposal.applied_json)
            .where(LearningProposal.workspace_id == workspace.id, LearningProposal.status == "accepted")
            .order_by(LearningProposal.decided_at)
        )
    ).all()
    ids = [json.loads(row).get("item") for row in rows if row]
    if not ids:
        return None
    items = (
        await session.scalars(
            select(MemoryItem).where(
                MemoryItem.id.in_(ids), MemoryItem.workspace_id == workspace.id, MemoryItem.status == "active"
            )
        )
    ).all()
    texts = [item.content for item in memory.reveal(items)][-MAX_RULES:]
    if not texts:
        return None
    return "\n".join([HEADER, *(f"- {text}" for text in texts), "</learned_rules>"])
