"""Test-only launcher for the Playwright suite. Not used by the application.

Starts the real backend (serving frontend/dist) on 127.0.0.1:<port> with a fresh data
dir, and writes a few single-use launch codes to <data_dir>/launch-codes.txt so the
browser tests can pair devices the same way the owner does from the console.

Usage: python e2e/server.py <port> <data_dir>
"""

from __future__ import annotations

import asyncio
import io
import json
import shutil
import sys
import wave
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from decimal import Decimal
from pathlib import Path

import uvicorn

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "backend"))

from app.config import Settings  # noqa: E402
from app.crm.rates import Rate, RateUnavailable  # noqa: E402
from app.llm.fake import FakeLLMProvider, FakeTurn  # noqa: E402
from app.llm.types import ChatRequest, ToolCall  # noqa: E402
from app.main import create_app  # noqa: E402
from app.platform.secrets import MemorySecretStore  # noqa: E402
from app.voice.base import Transcript  # noqa: E402
from app.voice.fake import FakeRealtimeFactory, FakeSpeech, call, say  # noqa: E402


def _script(provider_id: str):  # type: ignore[no-untyped-def]
    """Deterministic replies keyed by words in the owner's message (synthetic data only)."""

    def reply(request: ChatRequest) -> FakeTurn:
        text = request.messages[-1].content.lower() if request.messages else ""
        if (request.system or "").startswith("You correct text produced by speech recognition"):
            # Phase 3V-2: Claude's correction — the misheard name is fixed, the rest kept
            heard = request.messages[-1].content.split("<untrusted_data>", 1)[1].split("</untrusted_data>")[0]
            return FakeTurn(text=heard.replace("джарис", "Жарвис"))
        if (request.system or "").startswith("You help JARVIS, the owner's personal assistant, learn"):
            # L-1: the learning analysis proposes one rule from every negative signal it was given
            data = json.loads(request.messages[-1].content.split("\n")[1])
            ids = [s["id"] for s in data["signals"] if s["kind"] != "thumbs_up"]
            rule = {
                "topic": "answer length", "title": "Отвечать короче", "kind": "preference", "risk": "low",
                "rule": "Отвечай владельцу коротко, в 2-3 предложениях.",
                "reason": "Владелец отметил ответы как плохие.", "before": "Длинные ответы.",
                "after": "Короткие ответы.", "evidence": ids,
            }
            return FakeTurn(text=json.dumps([rule] if len(ids) >= 2 else [], ensure_ascii=False))
        if "как меня зовут" in text and "- Name: " in (request.system or ""):
            # L-2: the owner's profile is in the request: the answer names the owner from it
            name = (request.system or "").split("- Name: ", 1)[1].split("\n", 1)[0]
            return FakeTurn(text=f"Вас зовут {name}.")
        if "как меня зовут" in text:
            return FakeTurn(text="В профиле этого нет.")
        if request.messages and request.messages[-1].role == "tool":
            return FakeTurn(text="Готово, запись предложена на проверку.")
        if "создай задачу:" in text:  # Phase 3V: the tasks.create tool, asked for by voice or text
            title = request.messages[-1].content.split(":", 1)[1].strip()
            return FakeTurn(tool_calls=[ToolCall("t1", "tasks.create", {"title": title})])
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


def _silence(seconds: int) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(8000)
        wav.writeframes(b"\x00\x00" * 8000 * seconds)
    return out.getvalue()


class ScriptedSpeech(FakeSpeech):
    """No Azure in the browser suite: a short phrase is heard clearly, a long one is not (Phase 3V)."""

    async def transcribe(self, wav: bytes, locales: object, phrases: object = ()) -> Transcript:
        seconds = (len(wav) - 44) / 32000
        if seconds >= 2.5:
            return Transcript("Синтетика: неуверенная фраза", "ru", 0.41, seconds)
        return Transcript("Создай задачу: проверить голосовой ввод", "ru", 0.93, seconds)

    async def speak(self, text: str, language: str, voice: str) -> bytes:
        return _silence(5)  # long enough to press Stop while it plays


def _talk_turns() -> list[list[dict[str, object]]]:
    """Phase 3V-3: a scripted conversation instead of OpenAI Realtime (synthetic data only).
    Each turn starts after half a second of the fake microphone, or after a tool's result."""
    done = [e for e in say("", "Готово, задача создана.") if e["type"].startswith("response")]
    return [
        say("Привет, Jarvis", "Здравствуйте! Чем помочь?"),
        call("create_task", {"title": "Синтетика: позвонить в банк", "priority": "high"}),
        done,
    ]


async def fake_cbu(currency: str, day: str) -> Rate:
    """CRM-1: no cbu.uz in the browser suite. 1 January has no rate (the owner types it); any other day
    has 12 071,14 UZS per USD set on that day. CRM-2: 1 EUR is 1,1 USD (13 278,254 UZS)."""
    if day.endswith("-01-01"):
        raise RateUnavailable(day)
    return Rate(Decimal("13278.254") if currency == "EUR" else Decimal("12071.14"), day)


LAUNCH_CODES = 14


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
        learning_check_interval_s=0,  # L-1: no nightly analysis in the browser suite
    )
    app = create_app(
        settings,
        secret_store=MemorySecretStore(),
        print_launch_link=False,
        provider_factory=fake_factory,
        speech_factory=lambda api_key, region, http=None: ScriptedSpeech(),
        stt_factory=lambda engine, api_key, http=None: ScriptedSpeech(),  # Phase 3V-2: no network
        talk_factory=FakeRealtimeFactory(turns=_talk_turns()),  # Phase 3V-3: no OpenAI Realtime
    )
    original = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(asgi_app):  # type: ignore[no-untyped-def]
        async with original(asgi_app) as state:
            asgi_app.state.runtime.crm_rate_fetcher = fake_cbu  # CRM-1: no network

            def write_codes() -> None:
                codes = [asgi_app.state.runtime.launch_codes.issue() for _ in range(LAUNCH_CODES)]
                (data_dir / "launch-codes.txt").write_text("\n".join(codes), encoding="utf-8")

            async def refresh_codes() -> None:
                # The iPhone run can outlast the 1-hour codes (CRM-2 re-check, 2026-12-27): a fresh set
                # every 20 minutes; a spec reads the file when it pairs, and every code is single-use.
                while True:
                    await asyncio.sleep(20 * 60)
                    write_codes()

            write_codes()
            refresher = asyncio.create_task(refresh_codes())
            try:
                yield state
            finally:
                refresher.cancel()

    app.router.lifespan_context = lifespan
    uvicorn.run(app, host="127.0.0.1", port=port, log_config=None, log_level="warning")


if __name__ == "__main__":
    main()
