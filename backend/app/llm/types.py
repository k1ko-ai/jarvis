"""Provider-neutral types of the LLM gateway (MVP_PHASE_SPECS Phase 2).

Nothing outside ``app/llm/`` ever sees a provider SDK object: adapters translate
these types to and from their wire format. Tool names are JARVIS names such as
``time.now``; adapters map them to whatever characters a provider allows.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

FinishReason = Literal["stop", "tool_calls", "length", "refused", "cancelled", "other"]


@dataclass(frozen=True)
class ImagePart:
    mime: str  # image/png, image/jpeg, image/webp
    data: bytes


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]  # JSON Schema of the arguments object


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]
    # Adapter-private data that must travel back with the call on the next turn
    # (e.g. Gemini thought signatures). Opaque outside the adapter that set it.
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolResult:
    call_id: str
    name: str
    content: str
    is_error: bool = False


@dataclass(frozen=True)
class ChatMessage:
    role: Literal["user", "assistant", "tool"]
    content: str = ""
    images: tuple[ImagePart, ...] = ()  # user messages only
    tool_calls: tuple[ToolCall, ...] = ()  # assistant messages only
    tool_result: ToolResult | None = None  # tool messages only

    @staticmethod
    def user(text: str, images: tuple[ImagePart, ...] = ()) -> ChatMessage:
        return ChatMessage(role="user", content=text, images=images)

    @staticmethod
    def assistant(text: str = "", tool_calls: tuple[ToolCall, ...] = ()) -> ChatMessage:
        return ChatMessage(role="assistant", content=text, tool_calls=tool_calls)

    @staticmethod
    def tool(result: ToolResult) -> ChatMessage:
        return ChatMessage(role="tool", content=result.content, tool_result=result)


@dataclass(frozen=True)
class ChatRequest:
    model: str
    messages: tuple[ChatMessage, ...]
    system: str | None = None
    tools: tuple[ToolSpec, ...] = ()
    max_tokens: int = 2048
    temperature: float | None = None


@dataclass
class Usage:
    tokens_in: int = 0
    tokens_out: int = 0


@dataclass(frozen=True)
class ChatChunk:
    """One streaming event. Tool calls arrive whole (adapters assemble partial JSON)."""

    kind: Literal["text", "tool_call", "done"]
    text: str = ""
    tool_call: ToolCall | None = None
    usage: Usage | None = None  # on "done"
    finish_reason: FinishReason | None = None  # on "done"


@dataclass
class ChatResponse:
    text: str
    tool_calls: list[ToolCall]
    usage: Usage
    finish_reason: FinishReason
    model: str


@dataclass(frozen=True)
class ModelInfo:
    id: str
    display_name: str | None = None


@dataclass(frozen=True)
class Capabilities:
    streaming: bool = True
    tools: bool = True
    vision: bool = True
    embeddings: bool = False
