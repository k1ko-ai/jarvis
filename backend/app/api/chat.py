"""Conversations, messages, runs, uploads and feedback (API_SPECIFICATION §5, D-10).

Replies stream over WebSocket; POST returns 202 with the run id. A message POSTed again
with a known ``client_msg_id`` returns the stored message and starts nothing (D-08 outbox).
"""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Annotated, Any, Literal
from urllib.parse import unquote

import structlog
from fastapi import APIRouter, Header, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agents.profiles import is_available
from app.chat import attachments as att
from app.chat import cg1, language
from app.chat import context as ctx_builder
from app.chat.runner import (
    ChatRunner,
    RunFailed,
    RunSpec,
    check_workspace_allows,
    memory_event,
    resolve_target,
)
from app.chat.summary import maybe_summarize
from app.core.clock import new_id, now_iso, to_iso, utcnow
from app.core.errors import ApiError, not_found
from app.db.models import (
    MESSAGE_ROWID,
    AgentProfile,
    Conversation,
    FeedbackEvent,
    Message,
    Project,
    Upload,
    Workspace,
)
from app.repositories.scoped import ConversationRepository, UploadRepository
from app.runtime import Runtime
from app.security.deps import Auth, DbDep, RuntimeDep, WorkspaceId
from app.security.redaction import redact
from app.services import audit
from app.services import usage as usage_svc
from app.services.providers import get_provider
from app.services.settings import get_value

log = structlog.get_logger("jarvis.chat")
router = APIRouter(tags=["chat"])

UPLOAD_TTL = timedelta(hours=24)
_RUN_FAILED_STATUS = {"provider_not_configured": 409, "provider_not_allowed": 403, "not_found": 404}


class ConversationIn(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    project_id: str | None = None
    agent_id: str = "personal_assistant"


class Override(BaseModel):
    provider_id: str
    model: str = Field(min_length=1, max_length=200)


class ConversationPatch(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    agent_id: str | None = None
    override: Override | None = None
    archived: bool | None = None


class MessageIn(BaseModel):
    client_msg_id: str = Field(min_length=10, max_length=40, pattern=r"^[0-9A-Za-z_-]+$")
    content: str = Field(min_length=1, max_length=32_000)
    attachments: list[str] = Field(default_factory=list, max_length=10)
    mode: Literal["auto", "answer_only"] = "auto"
    # Phase 3V: "voice" when the text came from the microphone (tasks get origin = voice)
    modality: Literal["text", "voice"] = "text"


class FeedbackIn(BaseModel):
    kind: Literal["thumbs_up", "thumbs_down", "correction"]
    comment: str | None = Field(default=None, max_length=4000)
    corrected_text: str | None = Field(default=None, max_length=32_000)


class FallbackIn(BaseModel):
    decision: Literal["once", "session", "no"]


# ---------------------------------------------------------------- helpers


def conversation_out(c: Conversation) -> dict[str, Any]:
    return {
        "id": c.id,
        "workspace_id": c.workspace_id,
        "project_id": c.project_id,
        "title": c.title,
        "agent_id": c.agent_id,
        "override": {"provider_id": c.override_provider_id, "model": c.override_model}
        if c.override_provider_id
        else None,
        "has_summary": bool(c.summary),
        "archived": bool(c.archived),
        "created_at": c.created_at,
        "updated_at": c.updated_at,
    }


def message_out(m: Message, feedback: str | None = None) -> dict[str, Any]:
    return {
        "id": m.id,
        "conversation_id": m.conversation_id,
        "client_msg_id": m.client_msg_id,
        "role": m.role,
        "content": m.content,
        "status": m.status,
        "error_code": m.error_code,
        "language": m.language,
        "modality": m.modality,
        "attachments": json.loads(m.attachments_json) if m.attachments_json else [],
        "used": json.loads(m.used_json) if m.used_json and m.role == "assistant" else None,
        "flags": json.loads(m.used_json) if m.used_json and m.role == "user" else {},
        "tokens": {"in": m.tokens_in, "out": m.tokens_out} if m.role == "assistant" else None,
        "run_id": m.run_id,
        "feedback": feedback,
        "created_at": m.created_at,
    }


async def _conversation(db: AsyncSession, workspace_id: str, conversation_id: str) -> Conversation:
    conversation = await ConversationRepository(db, workspace_id).get(conversation_id)
    if conversation is None:
        raise not_found("Conversation")
    return conversation


async def _message_in_workspace(db: AsyncSession, workspace_id: str, message_id: str) -> Message:
    message = await db.get(Message, message_id)
    if message is None:
        raise not_found("Message")
    await _conversation(db, workspace_id, message.conversation_id)
    return message


async def _agent(db: AsyncSession, agent_id: str) -> AgentProfile:
    agent = await db.get(AgentProfile, agent_id)
    if agent is None or not is_available(agent):
        raise ApiError(422, "validation_error", f"Agent {agent_id!r} is not available in this phase")
    return agent


async def _cg1_active(db: AsyncSession, workspace: Workspace) -> bool:
    return cg1.enforcement_active(await get_value(db, "compliance.cg1"), bool(workspace.contains_client_pii))


def _failed(exc: RunFailed) -> ApiError:
    return ApiError(_RUN_FAILED_STATUS.get(exc.code, 422), exc.code, exc.message)


async def _preflight(
    db: AsyncSession, runtime: Runtime, conversation: Conversation, workspace: Workspace, images: bool
) -> None:
    """Fail before saving anything: no model, provider not allowed, budget exhausted, Emergency Stop."""
    if runtime.runs.blocked:
        raise ApiError(409, "kill_switch_active", "Emergency Stop is active; new runs are blocked")
    if conversation.id in runtime.active_conversations:
        raise ApiError(409, "conflict", "JARVIS is still answering in this conversation")
    agent = await _agent(db, conversation.agent_id)
    try:
        client = ctx_builder.client_mode(workspace)
        target = await resolve_target(db, runtime.llm, conversation, agent, images, client)
        await check_workspace_allows(db, workspace, target.provider)
    except RunFailed as exc:
        raise _failed(exc) from None
    await usage_svc.ensure_within_budget(db, target.provider)


async def _learn(runtime: Runtime, spec: RunSpec) -> None:
    """After a finished reply: look for something worth remembering in the owner's message
    (role ``fast``; explicit "remember" requests were already handled before the reply)."""
    async with runtime.sessionmaker() as session:
        user_message = await session.get(Message, spec.user_message_id)
        workspace = await session.get(Workspace, spec.workspace_id)
        if user_message is None or workspace is None:
            return
        flags = json.loads(user_message.used_json or "{}")
        results = await runtime.memory.learn_from_message(
            session,
            workspace,
            user_message.id,
            user_message.content,
            cg1_masked=bool(flags.get("cg1_masked")),
        )
    for result in results:
        if result.item is not None and result.action in ("created", "pending_review", "superseded"):
            await runtime.hub.broadcast({"type": "memory.written", "item": memory_event(result)})


def _reply_saved(runtime: Runtime, spec: RunSpec) -> None:
    """The reply is saved: the conversation is free and the run is no longer cancellable by id.

    Both happen at once, before any other request can see the saved reply; marking the run
    finished only after the session closed let a cancel in between still be accepted."""
    runtime.active_conversations.pop(spec.conversation_id, None)
    runtime.runs.finished(spec.run_id)


async def _execute(runtime: Runtime, spec: RunSpec) -> None:
    completed = replied = False
    try:
        async with runtime.sessionmaker() as session:
            runner = ChatRunner(
                session,
                runtime.llm,
                runtime.hub,
                runtime.fallback,
                runtime.uploads,
                spec,
                on_saved=lambda: _reply_saved(runtime, spec),
                memory=runtime.memory,
            )
            await runner.run()
            reply = await session.get(Message, spec.assistant_message_id)
            completed = reply is not None
            replied = reply is not None and reply.status == "done"
    finally:
        runtime.active_conversations.pop(spec.conversation_id, None)
        runtime.runs.finished(spec.run_id)
    if completed and not runtime.runs.blocked:
        try:
            async with runtime.sessionmaker() as session:
                await maybe_summarize(
                    session, runtime.llm, spec.conversation_id, ctx_builder.DEFAULT_CONTEXT_TOKENS
                )
        except Exception as exc:  # the summary is best effort; the reply is already saved
            log.warning("summary_error", error_type=type(exc).__name__)
    if replied and not runtime.runs.blocked:
        try:
            await _learn(runtime, spec)
        except Exception as exc:  # memory is best effort; the reply is already saved
            log.warning("memory_learn_error", error_type=type(exc).__name__)


def _start(runtime: Runtime, spec: RunSpec) -> None:
    runtime.active_conversations[spec.conversation_id] = spec.run_id
    try:
        runtime.runs.start(spec.run_id, _execute(runtime, spec))
    except ApiError:
        runtime.active_conversations.pop(spec.conversation_id, None)
        raise


def _assistant_placeholder(conversation: Conversation, run_id: str, language_code: str) -> Message:
    return Message(
        id=new_id(),
        conversation_id=conversation.id,
        client_msg_id=None,
        role="assistant",
        content="",
        status="streaming",
        language=language_code,
        agent_id=conversation.agent_id,
        run_id=run_id,
        created_at=now_iso(),
    )


# ---------------------------------------------------------------- conversations


@router.get("/conversations")
async def list_conversations(workspace_id: WorkspaceId, db: DbDep, archived: bool = False) -> dict[str, Any]:
    rows = await ConversationRepository(db, workspace_id).list(
        Conversation.archived == int(archived), order_by=Conversation.updated_at.desc(), limit=200
    )
    return {"items": [conversation_out(c) for c in rows]}


@router.post("/conversations", status_code=201)
async def create_conversation(body: ConversationIn, workspace_id: WorkspaceId, db: DbDep) -> dict[str, Any]:
    await _agent(db, body.agent_id)
    if body.project_id:
        project = await db.get(Project, body.project_id)
        if project is None or project.workspace_id != workspace_id:
            raise not_found("Project")
    now = now_iso()
    conversation = Conversation(
        id=new_id(),
        workspace_id=workspace_id,
        project_id=body.project_id,
        title=(body.title or "").strip() or None,
        agent_id=body.agent_id,
        created_at=now,
        updated_at=now,
    )
    ConversationRepository(db, workspace_id).add(conversation)
    await db.commit()
    return conversation_out(conversation)


@router.patch("/conversations/{conversation_id}")
async def update_conversation(
    conversation_id: str, body: ConversationPatch, workspace_id: WorkspaceId, db: DbDep
) -> dict[str, Any]:
    conversation = await _conversation(db, workspace_id, conversation_id)
    changes = body.model_dump(exclude_unset=True)
    if "title" in changes:
        conversation.title = (body.title or "").strip() or None
    if body.agent_id:
        await _agent(db, body.agent_id)
        conversation.agent_id = body.agent_id
    if "override" in changes:
        if body.override is None:
            conversation.override_provider_id = conversation.override_model = None
        else:
            await get_provider(db, body.override.provider_id)
            conversation.override_provider_id = body.override.provider_id
            conversation.override_model = body.override.model.strip()
    if body.archived is not None:
        conversation.archived = int(body.archived)
    conversation.updated_at = now_iso()
    await db.commit()
    return conversation_out(conversation)


@router.delete("/conversations/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: str, workspace_id: WorkspaceId, db: DbDep, runtime: RuntimeDep
) -> None:
    conversation = await _conversation(db, workspace_id, conversation_id)
    run_id = runtime.active_conversations.get(conversation.id)
    if run_id:
        runtime.runs.cancel(run_id)
    message_ids = select(Message.id).where(Message.conversation_id == conversation.id)
    uploads = (await db.scalars(select(Upload).where(Upload.message_id.in_(message_ids)))).all()
    for upload in uploads:
        runtime.uploads.delete(upload.id)
        await db.delete(upload)
    await db.execute(delete(FeedbackEvent).where(FeedbackEvent.conversation_id == conversation.id))
    await db.delete(conversation)
    await audit.append(db, "conversation.delete", target=conversation.id)
    await db.commit()


@router.get("/conversations/{conversation_id}/messages")
async def list_messages(conversation_id: str, workspace_id: WorkspaceId, db: DbDep) -> dict[str, Any]:
    await _conversation(db, workspace_id, conversation_id)
    rows = (
        await db.scalars(
            select(Message)
            .where(Message.conversation_id == conversation_id, Message.role.in_(("user", "assistant")))
            .order_by(MESSAGE_ROWID)
        )
    ).all()
    latest = dict(
        (
            await db.execute(
                select(FeedbackEvent.message_id, FeedbackEvent.kind)
                .where(FeedbackEvent.conversation_id == conversation_id)
                .order_by(FeedbackEvent.created_at)
            )
        ).all()
    )
    return {"items": [message_out(m, latest.get(m.id)) for m in rows]}


# ---------------------------------------------------------------- sending


@router.post("/conversations/{conversation_id}/messages", status_code=202)
async def post_message(
    conversation_id: str,
    body: MessageIn,
    workspace_id: WorkspaceId,
    db: DbDep,
    runtime: RuntimeDep,
    ctx: Auth,
) -> Any:
    conversation = await _conversation(db, workspace_id, conversation_id)
    existing = await db.scalar(
        select(Message).where(
            Message.conversation_id == conversation.id, Message.client_msg_id == body.client_msg_id
        )
    )
    if existing is not None:  # the phone's outbox re-sent it: nothing new happens
        reply = await db.scalar(
            select(Message).where(Message.run_id == existing.run_id, Message.role == "assistant")
        )
        return JSONResponse(
            {
                "message_id": existing.id,
                "assistant_message_id": reply.id if reply else None,
                "run_id": existing.run_id,
                "duplicate": True,
                "warnings": [],
            },
            status_code=200,
        )
    workspace = await db.get(Workspace, workspace_id)
    assert workspace is not None
    enforce = await _cg1_active(db, workspace)

    uploads: list[Upload] = []
    repo = UploadRepository(db, workspace_id)
    for upload_id in dict.fromkeys(body.attachments):
        upload = await repo.get(upload_id)
        if upload is None or upload.message_id is not None:
            raise not_found("Upload")
        if enforce and cg1.attachment_blocked(upload.mime):
            raise ApiError(
                422, "cg1_blocked", "Images and PDF files are not accepted in a workspace with client data"
            )
        uploads.append(upload)
    images = any(att.is_image(u.mime) for u in uploads)

    await _preflight(db, runtime, conversation, workspace, images)

    warnings: list[str] = []
    content = body.content.strip()
    masked = False
    if enforce:
        result = cg1.mask(content)
        content, masked = result.text, result.masked
        if masked:
            warnings.append("cg1_masked")
    last = (
        await db.execute(
            select(Message.language, Message.used_json)
            .where(Message.conversation_id == conversation.id, Message.role == "user")
            .order_by(MESSAGE_ROWID.desc())
            .limit(1)
        )
    ).first()
    previous = last.language if last else None
    previous_script = json.loads(last.used_json or "{}").get("script") if last else None
    lang = language.detect(content, previous=previous, default=workspace.language)
    script = language.script(content, previous=previous_script)

    run_id = new_id()
    user_message = Message(
        id=new_id(),
        conversation_id=conversation.id,
        client_msg_id=body.client_msg_id,
        role="user",
        content=content,
        status="done",
        language=lang,
        modality=body.modality,
        attachments_json=json.dumps(
            [{"upload_id": u.id, "name": u.name, "mime": u.mime, "size": u.size} for u in uploads]
        )
        if uploads
        else None,
        used_json=json.dumps({"cg1_enforced": enforce, "cg1_masked": masked, "script": script}),
        run_id=run_id,
        created_at=now_iso(),
    )
    db.add(user_message)
    await db.flush()
    assistant = _assistant_placeholder(conversation, run_id, lang)
    db.add(assistant)
    for upload in uploads:
        upload.message_id = user_message.id
        upload.expires_at = None
    if not conversation.title:
        conversation.title = content[:60] + ("…" if len(content) > 60 else "")
    conversation.updated_at = now_iso()
    if masked:
        await audit.append(
            db,
            "cg1.masked",
            target=conversation.id,
            data={"device_id": ctx.device_id, "message_id": user_message.id},
        )
    await db.commit()

    if masked:
        await runtime.hub.broadcast(
            {
                "type": "notification",
                "level": "warn",
                "code": "cg1_masked",
                "text": "Passport or PINFL numbers were masked before sending (CG-1).",
            }
        )
    spec = RunSpec(run_id, conversation.id, workspace_id, user_message.id, assistant.id, lang, images)
    _start(runtime, spec)
    return {
        "message_id": user_message.id,
        "assistant_message_id": assistant.id,
        "run_id": run_id,
        "duplicate": False,
        "warnings": warnings,
    }


@router.post("/messages/{message_id}/retry", status_code=202)
async def retry_message(
    message_id: str, workspace_id: WorkspaceId, db: DbDep, runtime: RuntimeDep
) -> dict[str, Any]:
    """Answer the last user message again after an error or a cancel."""
    failed = await _message_in_workspace(db, workspace_id, message_id)
    if failed.role != "assistant" or failed.status not in ("error", "cancelled"):
        raise ApiError(409, "conflict", "Only a failed or cancelled answer can be retried")
    conversation = await _conversation(db, workspace_id, failed.conversation_id)
    last_id = await db.scalar(
        select(Message.id)
        .where(Message.conversation_id == conversation.id)
        .order_by(MESSAGE_ROWID.desc())
        .limit(1)
    )
    if last_id != failed.id:
        raise ApiError(409, "conflict", "Only the latest answer can be retried")
    user_message = await db.scalar(
        select(Message).where(Message.run_id == failed.run_id, Message.role == "user")
    )
    if user_message is None:
        raise not_found("Message")
    workspace = await db.get(Workspace, workspace_id)
    assert workspace is not None
    images = any(att.is_image(a["mime"]) for a in json.loads(user_message.attachments_json or "[]"))
    await _preflight(db, runtime, conversation, workspace, images)
    run_id = new_id()
    user_message.run_id = run_id
    await db.delete(failed)
    assistant = _assistant_placeholder(conversation, run_id, user_message.language or workspace.language)
    db.add(assistant)
    await db.commit()
    _start(
        runtime,
        RunSpec(
            run_id,
            conversation.id,
            workspace_id,
            user_message.id,
            assistant.id,
            assistant.language or "ru",
            images,
        ),
    )
    return {"message_id": user_message.id, "assistant_message_id": assistant.id, "run_id": run_id}


# ---------------------------------------------------------------- runs


@router.post("/runs/{run_id}/cancel", status_code=202)
async def cancel_run(run_id: str, _ctx: Auth, runtime: RuntimeDep) -> dict[str, Any]:
    runtime.fallback.answer(run_id, "no")
    if not runtime.runs.cancel(run_id):
        raise ApiError(404, "run_not_found", "No running reply with this id")
    return {"cancelled": True}


@router.post("/runs/{run_id}/fallback")
async def answer_fallback(
    run_id: str, body: FallbackIn, ctx: Auth, runtime: RuntimeDep, db: DbDep
) -> dict[str, Any]:
    if not runtime.fallback.answer(run_id, body.decision):
        raise ApiError(404, "run_not_found", "No pending fallback question for this run")
    await audit.append(
        db,
        "provider.fallback_decision",
        target=run_id,
        data={"decision": body.decision, "device_id": ctx.device_id},
    )
    await db.commit()
    return {"decision": body.decision}


# ---------------------------------------------------------------- feedback


@router.post("/messages/{message_id}/feedback", status_code=201)
async def post_feedback(
    message_id: str, body: FeedbackIn, workspace_id: WorkspaceId, db: DbDep
) -> dict[str, Any]:
    message = await _message_in_workspace(db, workspace_id, message_id)
    if message.role != "assistant" or message.status not in ("done", "cancelled"):
        raise ApiError(409, "conflict", "Only a finished answer can be rated")
    if body.kind == "correction" and not (body.corrected_text or "").strip():
        raise ApiError(422, "validation_error", "corrected_text is required for a correction")
    text = body.corrected_text if body.kind == "correction" else body.comment
    if text and body.kind == "correction" and body.comment:
        text = f"{body.corrected_text}\n\n---\n{body.comment}"
    event = FeedbackEvent(
        id=new_id(),
        workspace_id=workspace_id,
        kind=body.kind,
        message_id=message.id,
        conversation_id=message.conversation_id,
        content=redact(text.strip()) if text and text.strip() else None,
        agent_id=message.agent_id,
        provider_id=message.provider_id,
        model=message.model,
        model_role=message.model_role,
        created_at=now_iso(),
    )
    db.add(event)
    await db.commit()
    return {
        "id": event.id,
        "kind": event.kind,
        "message_id": event.message_id,
        "provider_id": event.provider_id,
        "model": event.model,
        "model_role": event.model_role,
        "agent_id": event.agent_id,
        "created_at": event.created_at,
    }


# ---------------------------------------------------------------- uploads


@router.post("/uploads", status_code=201)
async def upload(
    request: Request,
    workspace_id: WorkspaceId,
    db: DbDep,
    runtime: RuntimeDep,
    x_file_name: Annotated[str, Header(min_length=1, max_length=400)],
    content_length: Annotated[int | None, Header()] = None,
) -> dict[str, Any]:
    """Raw file body; the name travels percent-encoded in ``X-File-Name`` (no multipart dependency)."""
    if content_length is not None and content_length > att.MAX_BYTES:
        raise ApiError(413, "unsupported_attachment", "The file is larger than 20 MB")
    data = await request.body()
    try:
        checked = att.check(unquote(x_file_name), data)
    except att.AttachmentError as exc:
        raise ApiError(422, exc.code, exc.message) from None
    workspace = await db.get(Workspace, workspace_id)
    assert workspace is not None
    if await _cg1_active(db, workspace) and cg1.attachment_blocked(checked.mime):
        raise ApiError(
            422, "cg1_blocked", "Images and PDF files are not accepted in a workspace with client data"
        )
    if not att.is_image(checked.mime):
        try:
            att.extract_text(checked.mime, data)  # reject unreadable documents now, not mid-chat
        except att.AttachmentError as exc:
            raise ApiError(422, exc.code, exc.message) from None
    item = Upload(
        id=new_id(),
        workspace_id=workspace_id,
        name=checked.name,
        mime=checked.mime,
        size=checked.size,
        sha256=checked.sha256,
        created_at=now_iso(),
        expires_at=to_iso(utcnow() + UPLOAD_TTL),
    )
    runtime.uploads.save(item.id, data)
    UploadRepository(db, workspace_id).add(item)
    await db.commit()
    return {"upload_id": item.id, "name": item.name, "size": item.size, "mime": item.mime}


@router.delete("/uploads/{upload_id}", status_code=204)
async def delete_upload(upload_id: str, workspace_id: WorkspaceId, db: DbDep, runtime: RuntimeDep) -> None:
    repo = UploadRepository(db, workspace_id)
    item = await repo.get(upload_id)
    if item is None or item.message_id is not None:
        raise not_found("Upload")
    runtime.uploads.delete(item.id)
    await repo.delete(item)
    await db.commit()


async def purge_expired_uploads(runtime: Runtime) -> int:
    async with runtime.sessionmaker() as session:
        expired = (
            await session.scalars(
                select(Upload).where(Upload.message_id.is_(None), Upload.expires_at < now_iso())
            )
        ).all()
        for item in expired:
            runtime.uploads.delete(item.id)
            await session.delete(item)
        await session.commit()
        return len(expired)
