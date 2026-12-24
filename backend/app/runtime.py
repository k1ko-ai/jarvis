"""Process-wide runtime state, created once per app in the lifespan."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.chat.attachments import UploadStore
from app.chat.fallback import FallbackBroker
from app.config import Settings
from app.core.runs import RunRegistry
from app.crm.rates import RateFetcher, fetch_cbu
from app.llm.factory import build_provider
from app.memory.service import MemoryService
from app.platform.secrets import SecretStore
from app.security.auth import Clock, LaunchCodes, PairingCodes, PinThrottle, SessionStore
from app.services.llm_registry import LLMRegistry, ProviderFactory
from app.voice.azure import build_speech
from app.voice.base import SpeechFactory, SttFactory
from app.voice.engines import build_stt
from app.voice.talk import Paused, TalkSession, UpstreamFactory, connect_openai
from app.ws.hub import Hub

PAIRING_CODE_TTL_S = 300  # "Add device": 5 minutes, single use (SECURITY_ARCHITECTURE §2a)


@dataclass
class Runtime:
    settings: Settings
    engine: AsyncEngine
    sessionmaker: async_sessionmaker[AsyncSession]
    secrets: SecretStore
    clock: Clock = time.monotonic
    provider_factory: ProviderFactory = build_provider
    speech_factory: SpeechFactory = build_speech  # Phase 3V: tests pass a fake
    stt_factory: SttFactory = build_stt  # Phase 3V-2: OpenAI and ElevenLabs recognisers
    talk_factory: UpstreamFactory = connect_openai  # Phase 3V-3: OpenAI Realtime; tests pass a fake
    crm_rate_fetcher: RateFetcher = fetch_cbu  # CRM-1: the CBU rate; tests pass a fake, never the network
    # F-29: conversations paused by leaving the app, by conversation id (memory only, 30 minutes)
    talk_paused: dict[str, Paused] = field(default_factory=dict)
    # F-29 (5th check): conversations still open, and an event set once each has finished (and paused)
    talk_live: dict[int, tuple[TalkSession, asyncio.Event]] = field(default_factory=dict)
    launch_codes: LaunchCodes = field(init=False)
    pairing_codes: PairingCodes = field(init=False)
    sessions: SessionStore = field(init=False)
    pin_throttle: PinThrottle = field(init=False)
    llm: LLMRegistry = field(init=False)
    fallback: FallbackBroker = field(init=False)
    uploads: UploadStore = field(init=False)
    hub: Hub = field(default_factory=Hub)
    runs: RunRegistry = field(default_factory=RunRegistry)
    kill_switch_active: bool = False
    kill_switch_since: str | None = None
    auto_lock_minutes: int = 15
    started: float = field(default_factory=time.monotonic)
    # conversation id → run id of its in-flight reply (one reply at a time per conversation)
    active_conversations: dict[str, str] = field(default_factory=dict)
    memory: MemoryService = field(init=False)
    # Phase 3 backups: one backup at a time; what happened to a restore at this start
    backup_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    restore_state: dict[str, Any] | None = None
    # L-1: one learning analysis at a time (nightly or «Разобрать сейчас»)
    learning_lock: asyncio.Lock = field(default_factory=asyncio.Lock)

    def __post_init__(self) -> None:
        self.launch_codes = LaunchCodes(self.settings.launch_code_ttl_s, self.clock)
        self.pairing_codes = PairingCodes(PAIRING_CODE_TTL_S, self.clock)
        self.sessions = SessionStore(self.settings.session_ttl_hours * 3600, self.clock)
        self.pin_throttle = PinThrottle(clock=self.clock)
        self.llm = LLMRegistry(self.secrets, self.provider_factory)
        self.fallback = FallbackBroker(self.hub)
        self.uploads = UploadStore(self.settings.data_dir)
        # Replaced in the app lifespan once the vector store and embedder are known.
        self.memory = MemoryService(None, None, self.llm, lock_reason="starting")
