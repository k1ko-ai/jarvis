"""One chat run: resolve the model, stream the answer, run tools, apply fallback policy,
account usage, persist the result and publish WS events (MVP_PHASE_SPECS Phase 2).

Rules enforced here:
* No silent switching: fallback only on timeout, connection error, 429 or 5xx, and only
  before any text was streamed in that round. ``never`` → error + Retry; ``ask`` → owner
  consent; ``auto`` → switch with a visible label. A switch that raises cost more than 3×
  always asks; a PII workspace may only use its allowed providers.
* Emergency Stop and Cancel stop the stream immediately; the partial answer is kept with
  status ``cancelled``.
* The honesty rule lives in the agent instructions; tool results are the only proof
  of an action.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.chat import client_reply, language
from app.chat import context as ctx_builder
from app.chat.fallback import FallbackBroker
from app.chat.tools import ToolContext, run_tool, tools_for
from app.core.clock import now_iso
from app.core.errors import ApiError
from app.db.models import (
    MESSAGE_ROWID,
    AgentProfile,
    Conversation,
    MemoryItem,
    Message,
    ModelRole,
    Provider,
    Upload,
    Workspace,
    message_rowid_of,
)
from app.learning import rules as learned_rules
from app.llm.errors import LLMError
from app.llm.types import ChatMessage, ChatRequest, ToolCall, ToolResult, Usage
from app.memory import commands as memory_commands
from app.memory import extract as memory_extract
from app.memory.service import Hit, MemoryService, WriteResult, format_block
from app.profile import store as profile_store
from app.services import providers as provider_svc
from app.services import usage as usage_svc
from app.services.llm_registry import LLMRegistry
from app.services.settings import get_user
from app.ws.hub import Hub

log = structlog.get_logger("jarvis.chat")

MAX_TOOL_ROUNDS = 5
COST_ASK_RATIO = 3.0
# Output cap per model call. Models that think before answering (e.g. Claude Sonnet 5.5, whose
# thinking is on by default and not shown) spend part of it on thinking; 2048 left long replies
# cut off or empty. Only generated tokens are billed, so a high cap does not raise the cost of
# short replies.
DEFAULT_MAX_TOKENS = 16000
TRUNCATED = "output_truncated"


@dataclass
class Target:
    provider: Provider
    model: str
    role: str  # model role whose configuration applies (fallback, params)
    params: dict[str, Any] = field(default_factory=dict)
    fallback_from: dict[str, str] | None = None  # set when this target is a fallback
    fallback_mode: str | None = None
    # Plain copies: a rollback expires ORM objects, and _finish must not lazy-load after it.
    provider_id: str = field(init=False)
    provider_name: str = field(init=False)

    def __post_init__(self) -> None:
        self.provider_id = self.provider.id
        self.provider_name = self.provider.display_name


@dataclass
class RunSpec:
    run_id: str
    conversation_id: str
    workspace_id: str
    user_message_id: str
    assistant_message_id: str
    language: str
    has_images: bool


def memory_event(result: WriteResult) -> dict[str, Any]:
    item = result.item
    assert item is not None
    return {
        "id": item.id,
        "workspace_id": item.workspace_id,
        "content": item.content,
        "kind": item.kind,
        "status": item.status,
        "source_type": item.source_type,
        "action": result.action,
    }


class RunFailed(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


async def _role(session: AsyncSession, name: str) -> ModelRole:
    role = await session.get(ModelRole, name)
    if role is None:
        raise RunFailed("provider_not_configured", f"Model role {name!r} does not exist")
    return role


async def resolve_target(
    session: AsyncSession,
    registry: LLMRegistry,
    conversation: Conversation,
    agent: AgentProfile,
    images: bool,
    client: bool = False,
) -> Target:
    """Conversation override → agent's role (``vision`` when the turn has images; ``client`` in a
    workspace marked «Ответы клиентам», D-79: never silently the owner's main model)."""
    role_name = "vision" if images else "client" if client else agent.model_role
    role = await _role(session, role_name)
    params = json.loads(role.params_json) if role.params_json else {}
    provider_id, model = role.provider_id, role.model
    if conversation.override_provider_id and conversation.override_model and not images:
        provider_id, model = conversation.override_provider_id, conversation.override_model
    if not provider_id or not model:
        raise RunFailed(
            "provider_not_configured",
            f"No model is assigned to the role '{role_name}'. Assign one in Settings → AI Providers.",
        )
    provider = await session.get(Provider, provider_id)
    if provider is None or not provider.enabled:
        raise RunFailed("provider_not_configured", f"Provider '{provider_id}' is missing or disabled.")
    if not registry.has_key(provider):
        raise RunFailed("provider_not_configured", f"Provider '{provider.display_name}' has no API key.")
    return Target(provider=provider, model=model, role=role_name, params=params)


async def check_workspace_allows(session: AsyncSession, workspace: Workspace, provider: Provider) -> None:
    if not workspace.contains_client_pii:
        return
    if provider.id not in await provider_svc.allowed_provider_ids(session, workspace.id):
        raise RunFailed(
            "provider_not_allowed",
            f"Provider '{provider.display_name}' is not allowed for this workspace with client data. "
            "Allow it in Settings → Workspaces.",
        )


def _price_level(provider: Provider, model: str) -> float | None:
    price = usage_svc.model_price(provider, model)
    return None if price is None else (price["in"] + price["out"]) / 2


def cost_ratio(primary: Target, provider: Provider, model: str) -> float | None:
    """How much more the fallback costs; None when a price is unknown."""
    base = _price_level(primary.provider, primary.model)
    other = _price_level(provider, model)
    if base is None or other is None:
        return None
    if base == 0:
        return float("inf") if other > 0 else 1.0
    return other / base


class ChatRunner:
    def __init__(
        self,
        session: AsyncSession,
        registry: LLMRegistry,
        hub: Hub,
        broker: FallbackBroker,
        store: Any,
        spec: RunSpec,
        on_saved: Callable[[], object] | None = None,
        memory: MemoryService | None = None,
    ) -> None:
        self.session = session
        self.registry = registry
        self.hub = hub
        self.broker = broker
        self.store = store
        self.spec = spec
        # Called once the reply is saved, before chat.done: the conversation is free again
        # by the time the client hears the reply finished.
        self.on_saved = on_saved
        self.memory = memory
        self.memory_used: list[str] = []  # ids of memory items put into the prompt
        # "forget" / "outdated" candidates the owner confirms one by one under the reply
        self.memory_candidates: dict[str, Any] | None = None
        self.text: list[str] = []
        self.tools_used: list[dict[str, Any]] = []
        self.tool_calls: list[dict[str, Any]] = []
        self.usage = Usage()
        self.target: Target | None = None
        self._round_text: list[str] = []
        self._agent_id: str | None = None
        self.truncated = False  # the last model call stopped at max_tokens
        # «Ответы клиентам» (D-82): the reply is held back and checked before the client sees it
        self.client = False
        self.client_check: dict[str, Any] | None = None

    async def emit(self, event: dict[str, Any]) -> None:
        await self.hub.broadcast(
            {**event, "run_id": self.spec.run_id, "conversation_id": self.spec.conversation_id}
        )

    # ------------------------------------------------------------ entry point

    async def run(self) -> None:
        await self.emit({"type": "assistant.status", "status": "thinking"})
        status, error = "done", None
        try:
            await self._run()
        except asyncio.CancelledError:
            status = "cancelled"
            if self.client and not self.text:
                self.text.extend(self._round_text)  # a stopped reply keeps its part, as elsewhere
        except RunFailed as exc:
            status, error = "error", {"code": exc.code, "message": exc.message}
        except ApiError as exc:
            status, error = "error", {"code": exc.code, "message": exc.message}
        except LLMError as exc:
            status, error = "error", {"code": exc.api_code, "message": exc.message}
        except Exception as exc:
            log.error("run_failed", run_id=self.spec.run_id, error_type=type(exc).__name__)
            status, error = "error", {"code": "internal_error", "message": "Internal error"}
        if status == "done" and self.truncated:
            # Never save a cut-off reply as complete: with no text it is a failure the owner can
            # retry; with text it stays, marked as cut off by the length limit.
            log.warning("reply_truncated", run_id=self.spec.run_id, has_text=bool("".join(self.text).strip()))
            if not "".join(self.text).strip():
                status = "error"
            error = {"code": TRUNCATED, "message": "The reply reached the length limit"}
        # Persisting must survive the cancellation that may have brought us here, and a
        # second cancel (Emergency Stop, then shutdown) must not orphan it: wait for it anyway.
        finish = asyncio.ensure_future(self._finish(status, error))
        try:
            await asyncio.shield(finish)
        except asyncio.CancelledError:
            await asyncio.wait([finish])
            raise

    async def _finish(self, status: str, error: dict[str, str] | None) -> None:
        with contextlib.suppress(Exception):
            await self.session.rollback()
        message = await self.session.get(Message, self.spec.assistant_message_id)
        if message is not None:
            message.content = "".join(self.text)
            message.status = status
            message.error_code = error["code"] if error else None
            message.tokens_in = self.usage.tokens_in
            message.tokens_out = self.usage.tokens_out
            message.tool_calls_json = (
                json.dumps(self.tool_calls, ensure_ascii=False) if self.tool_calls else None
            )
            if self.target is not None:
                message.provider_id = self.target.provider_id
                message.model = self.target.model
                message.model_role = self.target.role
                message.used_json = json.dumps(self._used(), ensure_ascii=False)
            conversation = await self.session.get(Conversation, self.spec.conversation_id)
            if conversation is not None:
                conversation.updated_at = now_iso()
            await self.session.commit()
        if self.on_saved is not None:
            self.on_saved()
        await self.emit(
            {
                "type": "chat.done",
                "message_id": self.spec.assistant_message_id,
                "status": status,
                "usage": {"in": self.usage.tokens_in, "out": self.usage.tokens_out},
                **({"error": error} if error else {}),
            }
        )
        await self.emit({"type": "assistant.status", "status": "idle"})

    def _used(self) -> dict[str, Any]:
        assert self.target is not None
        used: dict[str, Any] = {
            "agent": self._agent_id,
            "provider": self.target.provider_id,
            "provider_name": self.target.provider_name,
            "model": self.target.model,
            "role": self.target.role,
            "tools": self.tools_used,
            "memory": self.memory_used,
        }
        if self.memory_candidates is not None:
            used["memory_candidates"] = self.memory_candidates
        if self.client_check is not None:
            used["client_check"] = self.client_check
        if self.target.fallback_from:
            used["fallback"] = {"from": self.target.fallback_from, "mode": self.target.fallback_mode}
        return used

    # ------------------------------------------------------------ main loop

    async def _run(self) -> None:
        session = self.session
        conversation = await session.get(Conversation, self.spec.conversation_id)
        workspace = await session.get(Workspace, self.spec.workspace_id)
        user_message = await session.get(Message, self.spec.user_message_id)
        if conversation is None or workspace is None or user_message is None:
            raise RunFailed("not_found", "Conversation not found")
        agent = await session.get(AgentProfile, conversation.agent_id)
        if agent is None:
            raise RunFailed("not_found", "Agent profile not found")
        self._agent_id = agent.id
        owner = await get_user(session)

        client = ctx_builder.client_mode(workspace)
        target = await resolve_target(
            session, self.registry, conversation, agent, self.spec.has_images, client
        )
        await check_workspace_allows(session, workspace, target.provider)
        await self._check_budget(target)
        self.target = target
        self.client = client

        uploads = []
        if user_message.attachments_json:
            ids = [a["upload_id"] for a in json.loads(user_message.attachments_json)]
            uploads = list((await session.scalars(select(Upload).where(Upload.id.in_(ids)))).all())
        enforce = bool(json.loads(user_message.used_json or "{}").get("cg1_enforced"))
        blocks, images, _ = ctx_builder.load_attachments(self.store, uploads, enforce)

        flags = json.loads(user_message.used_json or "{}")
        notice = await self._explicit_memory(workspace, user_message, flags)
        if notice is None:
            notice = await self._memory_command(workspace.id, user_message)
        rules, rule_ids = await self._learned_rules(workspace)
        profile_block = await self._profiles(workspace)
        memory_block = await self._recall(workspace.id, user_message.content, exclude=rule_ids)
        if notice:
            memory_block = "\n".join(part for part in (memory_block, notice) if part)

        window = int(ctx_builder.context_tokens(target.params) * ctx_builder.HISTORY_SHARE)
        past, truncated, _total = await ctx_builder.history(session, conversation, user_message.id, window)
        turn_text = user_message.content + ("\n\n" + "\n\n".join(blocks) if blocks else "")
        messages: list[ChatMessage] = [*past, ChatMessage.user(turn_text, tuple(images))]
        # the last reply in this conversation: a reply to a client must not greet or repeat it (D-83)
        previous = next((m.content for m in reversed(past) if m.role == "assistant" and m.content), None)
        first_reply = previous is None and not conversation.summary
        system = ctx_builder.system_prompt(
            agent,
            workspace,
            owner.timezone,
            language.reply_key(self.spec.language, flags.get("script")),
            conversation.summary,
            truncated,
            memory_block,
            rules,
            profile_block,
            first_reply=first_reply,
        )
        tools = tools_for(json.loads(agent.allowed_tools_json), agent.max_level)
        tool_ctx = ToolContext(
            session,
            workspace.id,
            conversation.id,
            owner.timezone,
            user_message.content,
            memory=self.memory,
            workspace=workspace,
            on_memory_written=self._memory_written,
            modality=user_message.modality,
        )

        for _round in range(MAX_TOOL_ROUNDS + 1):
            request = ChatRequest(
                model=self.target.model,
                messages=tuple(messages),
                system=system,
                tools=tuple(t.spec for t in tools) if _round < MAX_TOOL_ROUNDS else (),
                max_tokens=int(self.target.params.get("max_tokens", DEFAULT_MAX_TOKENS)),
                temperature=self.target.params.get("temperature"),
            )
            round_text, calls = await self._call_with_fallback(request, workspace)
            if not calls:
                if self.client:
                    later = None if first_reply else previous or ""
                    await self._client_reply(
                        round_text, request, workspace, user_message.content, flags, later
                    )
                return
            if self.client:
                await self._show(round_text)
            messages.append(ChatMessage.assistant(round_text, tuple(calls)))
            for call in calls:
                await self.emit({"type": "chat.tool", "tool": call.name, "status": "running", "summary": ""})
                result, is_error = await run_tool(tool_ctx, call.name, call.arguments, tools)
                await session.commit()  # tool side effects (e.g. a task) are durable before we go on
                self.tools_used.append({"name": call.name, "ok": not is_error})
                self.tool_calls.append(
                    {"id": call.id, "name": call.name, "arguments": call.arguments, "ok": not is_error}
                )
                await self.emit(
                    {
                        "type": "chat.tool",
                        "tool": call.name,
                        "status": "error" if is_error else "done",
                        "summary": "",
                    }
                )
                messages.append(ChatMessage.tool(ToolResult(call.id, call.name, result, is_error)))

    # ------------------------------------------------------------ memory

    async def _memory_written(self, result: WriteResult) -> None:
        if result.item is not None and result.action in ("created", "pending_review", "superseded"):
            await self.hub.broadcast({"type": "memory.written", "item": memory_event(result)})

    async def _explicit_memory(
        self, workspace: Workspace, user_message: Message, flags: dict[str, Any]
    ) -> str | None:
        """An explicit "remember …" is written before the reply, so the reply can say what happened.

        The outcome is also kept on the owner's message (``memory_write``): later turns see it in
        the history, so the model does not take back a true statement about it (F-3)."""
        if self.memory is None:
            return None
        content = memory_extract.explicit_request(user_message.content)
        if content is None:
            return None
        if flags.get("cg1_masked"):
            await self._record_memory_write(user_message, flags, "rejected_client_data")
            return (
                "<memory_notice>The owner asked to remember something, but the message contained client "
                "identifiers (masked): NOT saved (CG-1). Tell the owner.</memory_notice>"
            )
        result = await self.memory.write(
            self.session,
            workspace,
            memory_extract.Candidate(content=content),
            "user_explicit",
            user_message.id,
            actor="user",
        )
        await self._record_memory_write(user_message, flags, result.action)
        await self._memory_written(result)
        outcome = {
            "created": "saved to long-term memory just now, in answer to this message (it was not "
            "there before): confirm that you have saved it; do not say it was already saved",
            "superseded": "saved just now; it replaces an older entry, which is kept as history",
            "duplicate": "already in memory (not duplicated)",
            "pending_review": "saved for the owner's review",
            "rejected_secret": "NOT saved: it looks like a secret (password, key or card number); "
            "suggest keeping it in the secret store instead",
            "rejected_client_data": "NOT saved: it contains client identifiers (CG-1)",
            "unavailable": "NOT saved: long-term memory is locked (its encryption key is missing); "
            "the owner can see this in Settings",
        }[result.action]
        what = "" if result.action.startswith("rejected") else f': "{content}"'
        notice = f"The owner asked to remember something{what}. Result: {outcome}."
        return f"<memory_notice>{notice}</memory_notice>"

    async def _record_memory_write(self, user_message: Message, flags: dict[str, Any], action: str) -> None:
        flags["memory_write"] = action
        user_message.used_json = json.dumps(flags, ensure_ascii=False)
        await self.session.commit()

    async def _previously_used(self, workspace_id: str, user_message: Message) -> list[MemoryItem]:
        """Memory entries the previous reply in this conversation was given."""
        assert self.memory is not None
        used_json = await self.session.scalar(
            select(Message.used_json)
            .where(
                Message.conversation_id == user_message.conversation_id,
                Message.role == "assistant",
                MESSAGE_ROWID < message_rowid_of(user_message.id),
            )
            .order_by(MESSAGE_ROWID.desc())
            .limit(1)
        )
        ids = json.loads(used_json or "{}").get("memory") or []
        items = [await self.memory.get(self.session, workspace_id, i) for i in ids]
        return [i for i in items if i is not None and i.status in ("active", "pending_review")]

    async def _memory_command(self, workspace_id: str, user_message: Message) -> str | None:
        """ "forget", "what do you remember" and "outdated" (MEMORY_ARCHITECTURE §9)."""
        text = user_message.content
        forget, recall, outdated = (
            memory_commands.forget_request(text),
            memory_commands.recall_request(text),
            memory_commands.outdated_request(text),
        )
        if forget is None and recall is None and outdated is None:
            return None
        if self.memory is None or not self.memory.available:
            return (
                "<memory_notice>Long-term memory is locked (its encryption key is missing); "
                "tell the owner.</memory_notice>"
            )
        session, memory = self.session, self.memory
        statuses = ("active", "pending_review", "outdated")
        if recall is not None:
            if recall:
                items = [
                    h.item for h in await memory.search(session, workspace_id, recall, limit=15, touch=False)
                ]
            else:
                items = await memory.list_items(
                    session,
                    workspace_id,
                    MemoryItem.status == "active",
                    order_by=MemoryItem.updated_at.desc(),
                    limit=20,
                )
            listing = format_block([Hit(i, 0.0) for i in items]) if items else "(nothing)"
            about = f'about "{recall}"' if recall else "in general (latest entries)"
            return (
                f"<memory_notice>The owner asks what JARVIS remembers {about}. Answer only from this list, "
                "giving each entry's kind, date and source; say which are assumptions. If the list is empty, "
                f"say that nothing is remembered about it.</memory_notice>\n{listing}"
            )
        action = "forget" if forget is not None else "outdated"
        topic = forget if forget is not None else outdated
        if topic:
            hits = await memory.search(session, workspace_id, topic, limit=10, touch=False, statuses=statuses)
            items = [h.item for h in hits]
        else:
            items = await self._previously_used(workspace_id, user_message)
        self.memory_candidates = {
            "action": action,
            "query": topic,
            # ids only: the text stays in the encrypted memory rows, the card reads it through the API
            "ids": [i.id for i in items],
        }
        verb = "forget" if action == "forget" else "mark as outdated"
        button = "Delete" if action == "forget" else "Mark outdated"
        if not items:
            return (
                f"<memory_notice>The owner asked to {verb} something, but no matching memory entry was "
                "found: nothing to change. Say so.</memory_notice>"
            )
        lines = "\n".join(f"- {i.content}" for i in items)
        return (
            f"<memory_notice>The owner asked to {verb}: {topic or 'what the previous reply used'}. "
            f"{len(items)} matching entries are shown to the owner under this reply, each with a "
            f"{button} button. NOTHING has been changed yet and nothing changes until the owner presses "
            f"the button: do not claim otherwise. Entries:\n{lines}</memory_notice>"
        )

    async def _learned_rules(self, workspace: Workspace) -> tuple[str | None, set[str]]:
        """L-1: the rules the owner accepted go with every answer in Personal, with their memory ids."""
        try:
            items = await learned_rules.active(self.session, self.memory, workspace)
            return learned_rules.render(items, self.memory), {item.id for item in items}
        except Exception as exc:  # a failed read must never block the reply
            log.warning("learned_rules_failed", error_type=type(exc).__name__)
            return None, set()

    async def _profiles(self, workspace: Workspace) -> str | None:
        """L-2: the confirmed profiles; the owner's own only in Personal (D-66)."""
        try:
            return await profile_store.block(self.session, self.memory, workspace)
        except Exception as exc:  # a failed read must never block the reply
            log.warning("profile_read_failed", error_type=type(exc).__name__)
            return None

    async def _recall(self, workspace_id: str, query: str, exclude: set[str] | None = None) -> str | None:
        if self.memory is None:
            return None
        try:
            hits = await self.memory.search(self.session, workspace_id, query)
            await self.session.commit()
        except Exception as exc:  # a failed search must never block the reply
            log.warning("memory_recall_failed", error_type=type(exc).__name__)
            with contextlib.suppress(Exception):
                await self.session.rollback()
            return None
        # An accepted rule is already given as an instruction; as a memory line it would read as data.
        hits = [hit for hit in hits if hit.item.id not in (exclude or set())]
        self.memory_used = [hit.item.id for hit in hits]
        return format_block(hits) if hits else None

    async def _check_budget(self, target: Target) -> None:
        warnings = await usage_svc.ensure_within_budget(self.session, target.provider)
        for budget in warnings:
            await self.emit(
                {
                    "type": "notification",
                    "level": "warn",
                    "code": "budget_warning",
                    "text": f"AI budget {budget.scope}: {round((budget.ratio or 0) * 100)}% used this month",
                }
            )

    async def _show(self, text: str) -> None:
        if text:
            self.text.append(text)
            await self.emit({"type": "chat.delta", "text": text})

    async def _client_reply(
        self,
        text: str,
        request: ChatRequest,
        workspace: Workspace,
        client_text: str,
        flags: dict[str, Any],
        previous: str | None = None,
    ) -> None:
        """D-82, D-83, D-84: a reply to a client that brings up the embassy unasked, names a price, leaves
        the client's script, or (a later reply) greets again or repeats the previous reply is written once
        more; what a second such reply still has of the embassy, the greeting, the repeats or the price is
        taken out (instead of a price: the managers name the cost at the consultation)."""
        lang, script = self.spec.language, flags.get("script")
        found = client_reply.problems(text, client_text, lang, script, previous)
        if found and not self.truncated:
            self.client_check = {"rejected": found}
            log.info("client_reply_rejected", run_id=self.spec.run_id, problems=found)
            retry = ChatRequest(
                model=self.target.model if self.target else request.model,
                messages=request.messages,
                system=f"{request.system}\n\n{client_reply.retry_note(found)}",
                tools=request.tools,
                max_tokens=request.max_tokens,
                temperature=request.temperature,
            )
            again, calls = await self._call_with_fallback(retry, workspace)
            if again.strip() and not calls:
                text = again
            still = client_reply.problems(text, client_text, lang, script, previous)
            if "embassy" in still:
                text = client_reply.without_unasked(text)
                self.client_check["trimmed"] = True
            if previous is not None and ("greeting" in still or "repeat" in still):
                text = client_reply.without_repeats(text, previous)
                self.client_check["trimmed"] = True
            if "price" in client_reply.problems(text, client_text, lang, script, previous):
                text = client_reply.without_prices(text, lang, script)
                self.client_check["trimmed"] = True
        await self._show(text)

    async def _call_with_fallback(
        self, request: ChatRequest, workspace: Workspace
    ) -> tuple[str, list[ToolCall]]:
        assert self.target is not None
        try:
            return await self._stream_once(request)
        except LLMError as exc:
            if self._round_text or not exc.fallback_eligible:
                raise
            alternative = await self._fallback_target(exc, workspace)
            if alternative is None:
                raise
            self.target = alternative
            await self._check_budget(alternative)
            return await self._stream_once(
                ChatRequest(
                    model=alternative.model,
                    messages=request.messages,
                    system=request.system,
                    tools=request.tools,
                    max_tokens=request.max_tokens,
                    temperature=request.temperature,
                )
            )

    async def _stream_once(self, request: ChatRequest) -> tuple[str, list[ToolCall]]:
        assert self.target is not None
        target = self.target
        self._round_text = []
        adapter = self.registry.get(target.provider)
        # Each SQLite transaction holds the write lock (BEGIN IMMEDIATE): none stays open while streaming.
        await self.session.commit()
        started = time.perf_counter()
        calls: list[ToolCall] = []
        usage = Usage()
        ok = False
        error_code: str | None = "cancelled"
        try:
            async for chunk in adapter.stream(request):
                if chunk.kind == "text" and chunk.text:
                    self._round_text.append(chunk.text)
                    if not self.client:  # a reply to a client is shown after its check (D-82)
                        self.text.append(chunk.text)
                        await self.emit({"type": "chat.delta", "text": chunk.text})
                elif chunk.kind == "tool_call" and chunk.tool_call is not None:
                    calls.append(chunk.tool_call)
                elif chunk.kind == "done":
                    usage = chunk.usage or usage
                    self.truncated = chunk.finish_reason == "length"
                    if chunk.finish_reason == "refused" and not self._round_text:
                        refusal = "The model declined to answer this request."
                        self.text.append(refusal)
                        await self.emit({"type": "chat.delta", "text": refusal})
            ok, error_code = True, None
            await provider_svc.mark_answered(self.session, target.provider)
        except LLMError as exc:
            error_code = exc.api_code
            raise
        finally:
            self.usage.tokens_in += usage.tokens_in
            self.usage.tokens_out += usage.tokens_out
            await usage_svc.record(
                self.session,
                target.provider,
                model=target.model,
                role=target.role,
                tokens_in=usage.tokens_in,
                tokens_out=usage.tokens_out,
                latency_ms=int((time.perf_counter() - started) * 1000),
                ok=ok,
                error_code=error_code,
                fallback=target.fallback_from is not None,
                run_id=self.spec.run_id,
                agent_id=self._agent_id,
                conversation_id=self.spec.conversation_id,
                workspace_id=self.spec.workspace_id,
            )
            with contextlib.suppress(Exception):
                await self.session.commit()
        return "".join(self._round_text), calls

    async def _fallback_target(self, error: LLMError, workspace: Workspace) -> Target | None:
        assert self.target is not None
        primary = self.target
        role = await _role(self.session, primary.role)
        if role.fallback_policy == "never" or not role.fallback_provider_id or not role.fallback_model:
            return None
        provider = await self.session.get(Provider, role.fallback_provider_id)
        if provider is None or not provider.enabled or not self.registry.has_key(provider):
            return None
        try:
            await check_workspace_allows(self.session, workspace, provider)
        except RunFailed:
            return None  # hard override: never fall back to a provider the PII workspace does not allow
        ratio = cost_ratio(primary, provider, role.fallback_model)
        must_ask = role.fallback_policy == "ask" or (ratio is not None and ratio > COST_ASK_RATIO)
        if role.fallback_policy == "ask" and self.broker.has_session_consent(self.spec.conversation_id):
            must_ask = ratio is not None and ratio > COST_ASK_RATIO
        mode = "auto"
        if must_ask:
            await self.session.commit()  # release the DB lock while the owner decides
            decision = await self.broker.ask(
                self.spec.run_id,
                self.spec.conversation_id,
                {
                    "conversation_id": self.spec.conversation_id,
                    "from": {"provider_id": primary.provider_id, "model": primary.model},
                    "to": {"provider_id": provider.id, "model": role.fallback_model},
                    "reason": error.kind,
                    "error": error.api_code,
                    "cost_ratio": None if ratio is None else round(ratio, 2),
                },
            )
            if decision == "no":
                raise RunFailed("fallback_declined", f"{error.message}. Switching provider was declined.")
            mode = f"consent_{decision}"
        await self.emit(
            {
                "type": "chat.fallback_used",
                "to": {"provider_id": provider.id, "model": role.fallback_model},
                "mode": mode,
            }
        )
        return Target(
            provider=provider,
            model=role.fallback_model,
            role=primary.role,
            params=primary.params,
            fallback_from={
                "provider_id": primary.provider_id,
                "model": primary.model,
                "error": error.api_code,
            },
            fallback_mode=mode,
        )
