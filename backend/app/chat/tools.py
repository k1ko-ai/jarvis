"""Tool registry (D-02 groundwork). Risk level and autonomy mode are separate concepts.

The MVP has only L0–L1 tools: ``time.now``, ``context.expand``, ``memory.search``,
``memory.propose`` and ``tasks.create`` (only when the owner asks). A tool runs only if
it is in the agent's ``allowed_tools`` and its level is within both the agent's
``max_level`` and the MVP ceiling. Every call is audited (arguments redacted).
"""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime
from enum import IntEnum, StrEnum
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import new_id, now_iso, parse_iso
from app.db.models import MESSAGE_ROWID, Message, Task, message_rowid_of
from app.llm.types import ToolSpec
from app.services import audit


class Level(IntEnum):
    L0 = 0  # read-only, no side effects
    L1 = 1  # reversible writes inside JARVIS
    L2 = 2  # local actions outside JARVIS (Phase 4+)
    L4 = 4  # irreversible or external: always needs the owner's approval (D-02)


class AutonomyMode(StrEnum):
    """How much JARVIS may do without asking. Not a risk level (D-02); L4 always asks."""

    MANUAL = "manual"
    ASSISTED = "assisted"
    L3 = "l3"


MVP_MAX_LEVEL = Level.L1


@dataclass
class ToolContext:
    session: AsyncSession
    workspace_id: str
    conversation_id: str
    timezone: str
    last_user_text: str


Handler = Callable[[ToolContext, dict[str, Any]], Awaitable[dict[str, Any]]]


@dataclass(frozen=True)
class ToolDef:
    spec: ToolSpec
    level: Level
    handler: Handler


class ToolDenied(Exception):
    pass


# ---------------------------------------------------------------- handlers


async def _time_now(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    name = str(args.get("timezone") or ctx.timezone)
    try:
        tz = ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return {"error": f"Unknown timezone {name!r}"}
    local = datetime.now(tz)
    return {"iso": local.isoformat(timespec="seconds"), "timezone": name, "weekday": local.strftime("%A")}


async def _context_expand(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    """Older turns of this conversation that no longer fit the context window."""
    limit = max(1, min(int(args.get("limit") or 10), 20))
    query = select(Message).where(
        Message.conversation_id == ctx.conversation_id, Message.role.in_(("user", "assistant"))
    )
    before = args.get("before_message_id")
    if isinstance(before, str) and before:
        query = query.where(MESSAGE_ROWID < message_rowid_of(before))
    rows = (await ctx.session.scalars(query.order_by(MESSAGE_ROWID.desc()).limit(limit))).all()
    return {
        "messages": [
            {"id": m.id, "role": m.role, "created_at": m.created_at, "content": m.content[:4000]}
            for m in reversed(rows)
        ]
    }


async def _memory_unavailable(_ctx: ToolContext, _args: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": "unavailable",
        "reason": "Long-term memory arrives in Phase 3; nothing was searched or saved.",
    }


# Explicit requests only: the model may not create tasks on its own initiative.
_TASK_REQUEST = re.compile(
    r"(созда\w*|добав\w*|запиш\w*|постав\w*|завед\w*)\s+(мне\s+)?(нов\w+\s+)?задач"
    r"|в\s+(мои\s+)?задачи"
    r"|\b(create|add|make|put)\b.{0,20}\btasks?\b"
    r"|vazifa\w*\s+(qo['ʻʼ’]?sh|yarat|yoz|kirit)",
    re.IGNORECASE,
)


def owner_asked_for_task(text: str) -> bool:
    return bool(_TASK_REQUEST.search(text))


async def _tasks_create(ctx: ToolContext, args: dict[str, Any]) -> dict[str, Any]:
    if not owner_asked_for_task(ctx.last_user_text):
        raise ToolDenied("The owner did not explicitly ask to create a task; ask them first.")
    title = str(args.get("title") or "").strip()[:200]
    if not title:
        return {"error": "title is required"}
    priority = (
        args.get("priority") if args.get("priority") in ("low", "normal", "high", "urgent") else "normal"
    )
    deadline = args.get("deadline")
    deadline_iso: str | None = None
    if isinstance(deadline, str) and deadline:
        try:
            deadline_iso = parse_iso(deadline).isoformat().replace("+00:00", "Z")
        except ValueError:
            return {"error": "deadline must be ISO-8601 with a timezone"}
    now = now_iso()
    task = Task(
        id=new_id(),
        workspace_id=ctx.workspace_id,
        project_id=None,
        title=title,
        description=str(args.get("description") or "")[:4000] or None,
        status="inbox",
        status_reason=None,
        priority=priority,
        deadline=deadline_iso,
        assigned_agent="owner",
        follow_up=None,
        follow_up_at=None,
        origin="chat",
        conversation_id=ctx.conversation_id,
        created_at=now,
        started_at=None,
        completed_at=None,
        updated_at=now,
    )
    ctx.session.add(task)
    await ctx.session.flush()
    return {"created": True, "task_id": task.id, "title": task.title, "status": task.status}


def _schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": required or [],
        "additionalProperties": False,
    }


REGISTRY: dict[str, ToolDef] = {
    "time.now": ToolDef(
        ToolSpec(
            "time.now",
            "Current date and time. Use it instead of guessing the date.",
            _schema(
                {"timezone": {"type": "string", "description": "IANA name; default: the owner's timezone"}}
            ),
        ),
        Level.L0,
        _time_now,
    ),
    "context.expand": ToolDef(
        ToolSpec(
            "context.expand",
            "Read older messages of this conversation that are not in your context.",
            _schema(
                {
                    "before_message_id": {"type": "string"},
                    "limit": {"type": "integer", "minimum": 1, "maximum": 20},
                }
            ),
        ),
        Level.L0,
        _context_expand,
    ),
    "memory.search": ToolDef(
        ToolSpec(
            "memory.search", "Search long-term memory.", _schema({"query": {"type": "string"}}, ["query"])
        ),
        Level.L0,
        _memory_unavailable,
    ),
    "memory.propose": ToolDef(
        ToolSpec(
            "memory.propose",
            "Propose a fact for long-term memory; the owner reviews it.",
            _schema({"content": {"type": "string"}}, ["content"]),
        ),
        Level.L1,
        _memory_unavailable,
    ),
    "tasks.create": ToolDef(
        ToolSpec(
            "tasks.create",
            "Create a task in the owner's task list. Only when the owner explicitly asks for a task.",
            _schema(
                {
                    "title": {"type": "string"},
                    "description": {"type": "string"},
                    "priority": {"type": "string", "enum": ["low", "normal", "high", "urgent"]},
                    "deadline": {"type": "string", "description": "ISO-8601 with timezone"},
                },
                ["title"],
            ),
        ),
        Level.L1,
        _tasks_create,
    ),
}


def tools_for(allowed: list[str], max_level: int) -> list[ToolDef]:
    ceiling = min(max_level, MVP_MAX_LEVEL)
    return [REGISTRY[name] for name in allowed if name in REGISTRY and REGISTRY[name].level <= ceiling]


async def run_tool(
    ctx: ToolContext, name: str, args: dict[str, Any], allowed: list[ToolDef]
) -> tuple[str, bool]:
    """Execute one call; return (JSON result for the model, is_error). Never raises."""
    tool = next((t for t in allowed if t.spec.name == name), None)
    decision = "allow"
    is_error = False
    try:
        if tool is None:
            decision = "deny"
            raise ToolDenied(f"Tool {name!r} is not available to this agent.")
        if args.get("__invalid_json__"):
            raise ValueError("arguments were not valid JSON")
        result = await tool.handler(ctx, args)
        is_error = "error" in result
    except ToolDenied as exc:
        decision = "deny"
        result, is_error = {"error": str(exc)}, True
    except (ValueError, TypeError) as exc:
        result, is_error = {"error": f"Invalid arguments: {exc}"}, True
    await audit.append(
        ctx.session,
        "tool.call",
        actor="jarvis",
        target=name,
        level=int(tool.level) if tool else None,
        decision=decision,
        data={"args": args, "ok": not is_error, "conversation_id": ctx.conversation_id},
    )
    return json.dumps(result, ensure_ascii=False), is_error
