"""What the phone may keep for offline use (Phase 3M part 2, SECURITY_ARCHITECTURE §2c).

One read-only snapshot per sync, so the phone never has to decide what is allowed: workspaces
marked ``contains_client_pii`` are left out entirely (not even their names), and so are
attachments, usage, audit entries, secrets and settings. The phone encrypts what it gets with a
key derived from the PIN (AES-256-GCM) before anything touches its storage.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from sqlalchemy import select

from app.api.tasks import out as task_out
from app.core.clock import now_iso
from app.db.models import MESSAGE_ROWID, Conversation, MemoryItem, Message, Task, Workspace
from app.repositories.scoped import ConversationRepository, TaskRepository
from app.security.deps import Auth, DbDep, RuntimeDep

router = APIRouter(prefix="/offline", tags=["offline"])

CONVERSATIONS = 20  # per workspace, most recent first
MESSAGES = 200  # per conversation, the latest ones
TASKS = 500
MEMORY = 500


async def _conversations(db: DbDep, workspace_id: str) -> list[dict[str, Any]]:
    rows = await ConversationRepository(db, workspace_id).list(
        Conversation.archived == 0, order_by=Conversation.updated_at.desc(), limit=CONVERSATIONS
    )
    result = []
    for conversation in rows:
        messages = (
            await db.scalars(
                select(Message)
                .where(Message.conversation_id == conversation.id, Message.role.in_(("user", "assistant")))
                .order_by(MESSAGE_ROWID.desc())
                .limit(MESSAGES)
            )
        ).all()
        result.append(
            {
                "id": conversation.id,
                "title": conversation.title,
                "updated_at": conversation.updated_at,
                "messages": [
                    {
                        "id": m.id,
                        "client_msg_id": m.client_msg_id,
                        "role": m.role,
                        "content": m.content,
                        "status": m.status,
                        "created_at": m.created_at,
                    }
                    for m in reversed(messages)
                ],
            }
        )
    return result


async def _memory(db: DbDep, runtime: RuntimeDep, workspace_id: str) -> list[dict[str, Any]] | None:
    """Active entries only, read-only on the phone; None when memory is locked on the laptop."""
    memory = runtime.memory
    if not memory.available:
        return None
    items = await memory.list_items(
        db, workspace_id, MemoryItem.status == "active", order_by=MemoryItem.created_at.desc(), limit=MEMORY
    )
    return [
        {"id": i.id, "content": i.content, "kind": i.kind, "category": i.category, "created_at": i.created_at}
        for i in items
    ]


@router.get("/snapshot")
async def snapshot(_ctx: Auth, db: DbDep, runtime: RuntimeDep) -> dict[str, Any]:
    workspaces = (
        await db.scalars(
            select(Workspace)
            .where(Workspace.archived == 0, Workspace.contains_client_pii == 0)
            .order_by(Workspace.created_at)
        )
    ).all()
    result = []
    for ws in workspaces:
        tasks = await TaskRepository(db, ws.id).list(order_by=(Task.created_at.desc(),), limit=TASKS)
        result.append(
            {
                "id": ws.id,
                "name": ws.name,
                "kind": ws.kind,
                "color": ws.color,
                "conversations": await _conversations(db, ws.id),
                "tasks": [task_out(t) for t in tasks],
                "memory": await _memory(db, runtime, ws.id),
            }
        )
    return {"generated_at": now_iso(), "workspaces": result}
