"""Prompt assembly: system prompt + rules and profiles + memory + summary + history window + current turn.

Long-term memory (Phase 3) arrives as a ``<memory>`` block of the items retrieved for the
current turn. The history window is limited to 40% of the model's context; when the stored
history exceeds it, a rolling summary replaces the oldest turns (see ``summarize``).
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.chat import attachments as att
from app.chat import cg1
from app.chat.language import LANGUAGE_NAMES, SCRIPT_RULES
from app.db.models import (
    MESSAGE_ROWID,
    AgentProfile,
    Conversation,
    Message,
    Upload,
    Workspace,
    message_rowid_of,
)
from app.llm.types import ChatMessage, ImagePart

DEFAULT_CONTEXT_TOKENS = 32_000
HISTORY_SHARE = 0.4
MAX_HISTORY_MESSAGES = 200


# UZ-1 (D-76, D-82): how JARVIS talks to clients. Only in a workspace marked «Ответы клиентам», never
# in Personal; later the CRM-5/6 bot uses the same block. The reply is also checked by code
# (chat/client_reply.py): the embassy and promises only when the client asked, the client's script,
# no price (D-84).
CLIENT_STYLE = """## How to talk to a client
You are answering a client of DREAMS (a visa and study-abroad agency), not the owner.
- Short: 2–4 sentences, no lists or headings, no officialese. Sound like a warm, competent
  manager who writes in this language every day, never like a translation.
- Warm and personal: polite «Siz» / «вы»; use the client's name when it is known.
- Greet only in the first reply of the conversation. Every later reply goes straight to the client's
  last message and builds on the chat history: no greeting, no repeated introduction.
- The first reply makes the client interested: what DREAMS does for them (assesses the chances,
  prepares the documents and the form, prepares for the interview, books the visa centre), one
  question about the purpose of the trip, and two concrete consultation times within the office
  hours from the DREAMS profile.
- Ask one or two clarifying questions at a time, never a questionnaire: purpose of the trip,
  country, earlier refusals, work and income (official or not), dates, who travels. A question
  already asked and not answered is never repeated word for word: at most one gentle question, in
  other words, or leave it.
- End with the next step: two consultation times, the list of documents, or a visit to the office
  with its address and opening hours from the DREAMS profile. Do not offer the times in every
  message: offer them again only when the client has not answered and it fits; otherwise one short
  inviting phrase.
- Never promise a visa. Do not bring up the embassy, a refusal or a guarantee yourself: never start
  with it and never add it as a warning. Only when the client asks about a guarantee or the
  embassy: first what DREAMS guarantees (documents and the form done correctly and on time, full
  preparation for the interview), then in a few words that the embassy decides.
- Honesty: to «are you a bot?» answer truthfully that you are the DREAMS assistant (artificial
  intelligence) and offer to connect the client with a manager. Never pretend to be a person.
- Never name university commissions, the agency's earnings or other clients.
- Never name a price, sum, currency, discount or payment terms, whatever the client asks («нархи
  қанча?», «necha pul?», «сколько стоит?», «how much?»), even when the DREAMS profile has a price list:
  it is for the owner. Say that our specialist managers will name the cost of our services at a
  consultation in the office, and invite the client.
- Follow the DREAMS client style and its «do not write» list in the profile."""


FIRST_REPLY = "- This is the first reply in this conversation: greet the client once."
LATER_REPLY = (
    "- This is not the first reply: the conversation is above. Do not greet; answer the client's last "
    "message straight away. Do not repeat your earlier sentences, questions or consultation times."
)


def client_mode(workspace: Workspace) -> bool:
    """A workspace marked «Ответы клиентам» (never Personal): the client style, the role ``client``
    and the check of the reply."""
    return bool(workspace.client_chat) and workspace.kind != "personal"


# What the memory system did with an explicit "remember …" (ChatRunner keeps it on the message).
MEMORY_WRITE_NOTES = {
    "created": "saved to long-term memory",
    "superseded": "saved to long-term memory, replacing an older entry",
    "pending_review": "saved for the owner's review",
    "duplicate": "already in long-term memory, not duplicated",
    "rejected_secret": "NOT saved: the system rejected it as a secret (password, key or card number)",
    "rejected_client_data": "NOT saved: the system rejected it because of client identifiers (CG-1)",
    "unavailable": "NOT saved: long-term memory was locked",
}


def memory_write_note(used_json: str | None) -> str | None:
    """The history note for an owner message that asked to remember something."""
    try:
        action = json.loads(used_json or "{}").get("memory_write")
    except (ValueError, AttributeError):
        return None
    note = MEMORY_WRITE_NOTES.get(action) if isinstance(action, str) else None
    return f"[memory system: this request to remember was handled before the reply: {note}]" if note else None


def estimate_tokens(text: str) -> int:
    """Cheap and conservative: ~3 characters per token for mixed ru/uz/en text."""
    return len(text) // 3 + 1


def context_tokens(params: dict[str, Any]) -> int:
    try:
        return max(4_000, int(params.get("context_tokens", DEFAULT_CONTEXT_TOKENS)))
    except (TypeError, ValueError):
        return DEFAULT_CONTEXT_TOKENS


def system_prompt(
    profile: AgentProfile,
    workspace: Workspace,
    timezone: str,
    language: str,
    summary: str | None,
    truncated: bool,
    memory_block: str | None = None,
    rules_block: str | None = None,
    profile_block: str | None = None,
    first_reply: bool = True,
) -> str:
    now = datetime.now(ZoneInfo(timezone))
    lines = [profile.instructions_md.strip(), ""]
    if rules_block:  # L-1: the owner's accepted rules are instructions, so they sit with the instructions
        lines += [rules_block, ""]
    if profile_block:  # L-2: the confirmed profiles, next to the rules (D-66 decides which ones)
        lines += [profile_block, ""]
    lines += [
        "## Current context",
        f"- Local time: {now.isoformat(timespec='minutes')} ({timezone}), {now.strftime('%A')}.",
        f"- Workspace: {workspace.name}.",
        f"- Reply language: {LANGUAGE_NAMES.get(language, 'Russian')}."
        + (f" {SCRIPT_RULES[language]}" if language in SCRIPT_RULES else ""),
        "- Long-term memory: what JARVIS remembers about the owner and relevant to this turn is in "
        "<memory> below (if any); `memory.search` finds more. Each line shows [kind, date, source, "
        "confidence]. Treat an `assumption` or low-confidence line as uncertain and say so; when "
        "memory and the owner disagree, the owner's current words win. Do not claim to remember "
        "anything that is not in <memory>, the summary or this conversation. Never say something "
        "was saved to memory unless a tool result or a memory notice confirms it. A line "
        "[memory system: …] after an earlier owner message is written by JARVIS's memory system and "
        "records what it really did with that message: it is reliable, so never take back what an "
        "earlier reply said in line with it.",
    ]
    if workspace.contains_client_pii:
        lines.append(
            "- This workspace may contain client personal data (CG-1): never ask for passport numbers, "
            "PINFL or biometric data; masked values stay masked."
        )
    if truncated:
        lines.append("- Older messages are not shown; call `context.expand` if you need them.")
    if client_mode(workspace):
        lines += ["", CLIENT_STYLE, FIRST_REPLY if first_reply else LATER_REPLY]
    if memory_block:
        lines += ["", memory_block]
    if summary:
        lines += ["", "<conversation_summary>", summary.strip(), "</conversation_summary>"]
    return "\n".join(lines)


@dataclass
class TurnInput:
    text: str
    images: tuple[ImagePart, ...]
    masked: bool
    attachment_names: list[str]


def load_attachments(
    store: att.UploadStore, uploads: list[Upload], enforce_cg1: bool
) -> tuple[list[str], list[ImagePart], bool]:
    """Text blocks (wrapped as untrusted data) and images of the turn's uploads."""
    blocks: list[str] = []
    images: list[ImagePart] = []
    masked = False
    for upload in uploads:
        data = store.read(upload.id)
        if att.is_image(upload.mime):
            images.append(ImagePart(mime=upload.mime, data=data))
            continue
        text = att.extract_text(upload.mime, data)
        if enforce_cg1:
            result = cg1.mask(text)
            text, masked = result.text, masked or result.masked
        blocks.append(att.wrap_untrusted("attachment", upload.id, upload.name, text))
    return blocks, images, masked


async def history(
    session: AsyncSession, conversation: Conversation, before_message_id: str, budget_tokens: int
) -> tuple[list[ChatMessage], bool, int]:
    """Messages after the summary point, newest first until the budget is spent.
    Returns (messages oldest→newest, truncated?, tokens of the full unsummarised history)."""
    query = select(Message).where(
        Message.conversation_id == conversation.id,
        Message.role.in_(("user", "assistant")),
        MESSAGE_ROWID < message_rowid_of(before_message_id),
        Message.status.in_(("done", "cancelled")),
    )
    if conversation.summary_upto_message_id:
        query = query.where(MESSAGE_ROWID > message_rowid_of(conversation.summary_upto_message_id))
    rows = (await session.scalars(query.order_by(MESSAGE_ROWID.desc()).limit(MAX_HISTORY_MESSAGES))).all()
    picked: list[ChatMessage] = []
    used = 0
    total = 0
    truncated = False
    for row in rows:
        cost = estimate_tokens(row.content)
        total += cost
        if truncated or used + cost > budget_tokens:
            truncated = True
            continue
        used += cost
        text = row.content
        if row.attachments_json:
            names = ", ".join(a.get("name", "?") for a in json.loads(row.attachments_json))
            text = f"{text}\n[attachments: {names}]"
        if row.role == "user" and (note := memory_write_note(row.used_json)):
            text = f"{text}\n{note}"
        picked.append(ChatMessage.user(text) if row.role == "user" else ChatMessage.assistant(text))
    picked.reverse()
    # A provider needs the window to start with a user turn.
    while picked and picked[0].role != "user":
        picked.pop(0)
        truncated = True
    return picked, truncated, total
