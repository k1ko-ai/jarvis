"""Test-only launcher for the Playwright suite. Not used by the application.

Starts the real backend (serving frontend/dist) on 127.0.0.1:<port> with a fresh data
dir, and writes a few single-use launch codes to <data_dir>/launch-codes.txt so the
browser tests can pair devices the same way the owner does from the console.

Usage: python e2e/server.py <port> <data_dir>
"""

from __future__ import annotations

import shutil
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "backend"))

from app.config import Settings  # noqa: E402
from app.llm.fake import FakeLLMProvider, FakeTurn  # noqa: E402
from app.llm.types import ChatRequest, ToolCall  # noqa: E402
from app.main import create_app  # noqa: E402
from app.platform.secrets import MemorySecretStore  # noqa: E402


def _script(provider_id: str):  # type: ignore[no-untyped-def]
    """Deterministic replies keyed by words in the owner's message (synthetic data only)."""

    def reply(request: ChatRequest) -> FakeTurn:
        text = request.messages[-1].content.lower() if request.messages else ""
        if request.messages and request.messages[-1].role == "tool":
            return FakeTurn(text="Готово, запись предложена на проверку.")
        if "предложи в память:" in text:  # Phase 3: the memory.propose tool -> an entry for review
            content = request.messages[-1].content.split(":", 1)[1].strip()
            return FakeTurn(tool_calls=[ToolCall("p1", "memory.propose", {"content": content})])
        if "fail" in text and provider_id != "backup":
            return FakeTurn(error="server_error")
        if "story cut" in text:  # the output cap ran out mid-word (R2-6)
            return FakeTurn(text="Начало рассказа. Меня зовут М", finish_reason="length")
        if "story empty" in text:  # thinking used up the whole output cap
            return FakeTurn(text="", finish_reason="length")
        if "slow" in text:
            return FakeTurn(text="Long answer, word by word. " * 200, chunk_delay_s=0.05)
        if provider_id == "backup":
            return FakeTurn(text="Backup model answer.")
        return FakeTurn(text="**Готово.** Это синтетический ответ.\n\n- первый пункт\n- второй пункт")

    return reply


def fake_factory(*, kind: str, provider_id: str, api_key: str | None, **_: object) -> FakeLLMProvider:
    """No network and no real keys in the browser suite: every provider is a FakeLLMProvider."""
    return FakeLLMProvider(provider_id, script=_script(provider_id), models=("fake-small", "fake-large"))


def main() -> None:
    port = int(sys.argv[1])
    data_dir = Path(sys.argv[2]).resolve()
    shutil.rmtree(data_dir, ignore_errors=True)
    data_dir.mkdir(parents=True)
    settings = Settings(
        env="test", port=port, data_dir=data_dir, frontend_dist=REPO / "frontend" / "dist",
        secret_backend="memory", log_level="WARNING",
        memory_embedder="off",  # no model download in browser tests: memory uses full-text search
        # All servers start at once and the iPhone project runs last, minutes later: its launch
        # codes must still be valid then (the 5-minute limit itself is tested in pytest).
        launch_code_ttl_s=3600,
    )
    app = create_app(
        settings, secret_store=MemorySecretStore(), print_launch_link=False, provider_factory=fake_factory
    )
    original = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(asgi_app):  # type: ignore[no-untyped-def]
        async with original(asgi_app) as state:
            codes = [asgi_app.state.runtime.launch_codes.issue() for _ in range(6)]
            (data_dir / "launch-codes.txt").write_text("\n".join(codes), encoding="utf-8")
            yield state

    app.router.lifespan_context = lifespan
    uvicorn.run(app, host="127.0.0.1", port=port, log_config=None, log_level="warning")


if __name__ == "__main__":
    main()
