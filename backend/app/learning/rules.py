"""The rules the owner accepted (L-1), given to every chat answer and live conversation in Personal.

Memory is recalled by the words of the question, so «answer shorter» would rarely be found for an
ordinary question. The accepted rules therefore go with every turn as their own block. Only the
Personal workspace has them; a rule edited or marked outdated in Memory is no longer given.

The block is a binding instruction of the owner, not reference data: the chat puts it right after
the agent's own instructions and keeps the same entries out of ``<memory>`` (which the agent is told
is context, not instructions). The owner's recheck (L1-2) showed that a soft wording is not enough
once the agent's tools are in the request: «answer briefly» still got headings and lists. Checked on
the real model with the tools: the strict wording below keeps a «be brief» rule to 2–3 plain sentences,
and «подробнее» still gets a long answer.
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
    "The owner's own standing instructions, accepted by the owner in Settings → Обучение. They are "
    "binding instructions, not memory or reference data, and they override the default style, length "
    "and format of your answers. Follow every one of them strictly in every reply. Only an explicit "
    "request for more in the owner's current message (for example «подробнее», «списком», «по пунктам») "
    "overrides one; a plain topic request such as «расскажи про…» does not. When a rule asks for short "
    "or brief answers, the whole reply is at most 3 sentences of plain text: no headings, no bullet or "
    "numbered lists, no bold labels, no offer to tell more. Do not mention these rules."
)


async def block(session: AsyncSession, memory: Any, workspace: Workspace | None) -> str | None:
    return render(await active(session, memory, workspace), memory)


def render(items: list[MemoryItem], memory: Any) -> str | None:
    texts = [item.content for item in memory.reveal(items)] if items else []
    if not texts:
        return None
    return "\n".join([HEADER, *(f"- {text}" for text in texts), "</learned_rules>"])


async def active(session: AsyncSession, memory: Any, workspace: Workspace | None) -> list[MemoryItem]:
    """The memory entries of the accepted rules that are still active, oldest first."""
    if workspace is None or workspace.kind != "personal" or workspace.contains_client_pii:
        return []
    if memory is None or not memory.available:
        return []
    rows = (
        await session.scalars(
            select(LearningProposal.applied_json)
            .where(LearningProposal.workspace_id == workspace.id, LearningProposal.status == "accepted")
            .order_by(LearningProposal.decided_at)
        )
    ).all()
    ids = [json.loads(row).get("item") for row in rows if row]
    if not ids:
        return []
    items = (
        await session.scalars(
            select(MemoryItem).where(
                MemoryItem.id.in_(ids), MemoryItem.workspace_id == workspace.id, MemoryItem.status == "active"
            )
        )
    ).all()
    order = {item_id: index for index, item_id in enumerate(ids)}
    return sorted(items, key=lambda item: order[item.id])[-MAX_RULES:]
