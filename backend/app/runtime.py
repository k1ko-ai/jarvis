"""Process-wide runtime state, created once per app in the lifespan."""

from __future__ import annotations

import time
from dataclasses import dataclass, field

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from app.config import Settings
from app.core.runs import RunRegistry
from app.llm.factory import build_provider
from app.platform.secrets import SecretStore
from app.security.auth import Clock, LaunchCodes, PinThrottle, SessionStore
from app.services.llm_registry import LLMRegistry, ProviderFactory
from app.ws.hub import Hub


@dataclass
class Runtime:
    settings: Settings
    engine: AsyncEngine
    sessionmaker: async_sessionmaker[AsyncSession]
    secrets: SecretStore
    clock: Clock = time.monotonic
    provider_factory: ProviderFactory = build_provider
    launch_codes: LaunchCodes = field(init=False)
    sessions: SessionStore = field(init=False)
    pin_throttle: PinThrottle = field(init=False)
    llm: LLMRegistry = field(init=False)
    hub: Hub = field(default_factory=Hub)
    runs: RunRegistry = field(default_factory=RunRegistry)
    kill_switch_active: bool = False
    kill_switch_since: str | None = None
    auto_lock_minutes: int = 15
    started: float = field(default_factory=time.monotonic)

    def __post_init__(self) -> None:
        self.launch_codes = LaunchCodes(self.settings.launch_code_ttl_s, self.clock)
        self.sessions = SessionStore(self.settings.session_ttl_hours * 3600, self.clock)
        self.pin_throttle = PinThrottle(clock=self.clock)
        self.llm = LLMRegistry(self.secrets, self.provider_factory)
