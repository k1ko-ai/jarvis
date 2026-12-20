"""Typed non-secret configuration for the backend.

Precedence (highest first): environment variables ``JARVIS_*`` -> ``[app]`` table of
the TOML file -> defaults. Relative paths are resolved against the repository root,
so the backend behaves the same no matter which folder it is started from.
"""

from __future__ import annotations

import os
import re
import tomllib
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, ValidationError, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

# backend/app/config.py -> parents[2] is the repository root (jarvis/)
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_FILE = REPO_ROOT / "config" / "config.toml"

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
StrList = Annotated[list[str], NoDecode]

LOOPBACK_HOST = "127.0.0.1"

# Defaults cover the local browser, the Vite dev server and the Tauri 2 webview.
# The phone's tailnet origin is added through config in Phase 3M, never hardcoded.
DEFAULT_ALLOWED_ORIGINS = [
    "http://127.0.0.1:*",
    "http://localhost:*",
    "tauri://localhost",
    "http://tauri.localhost",
]
DEFAULT_ALLOWED_HOSTS = ["127.0.0.1:*", "localhost:*"]

# The laptop's name in the owner's tailnet, as `tailscale serve` publishes it (Phase 3M).
TAILNET_HOST_RE = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)*\.ts\.net$"
)


def resolve_repo_path(path: Path) -> Path:
    """Return an absolute path; relative paths are taken from the repository root."""
    expanded = Path(os.path.expandvars(str(path))).expanduser()
    return expanded if expanded.is_absolute() else (REPO_ROOT / expanded).resolve()


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="JARVIS_", extra="ignore")

    env: Literal["dev", "test", "prod"] = "dev"
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    log_level: LogLevel = "INFO"
    data_dir: Path = Path(".jarvis-data")
    frontend_dist: Path = Path("frontend/dist")

    # Network and auth (D-07). Lists accept JSON or comma-separated values in env vars.
    allow_non_loopback: bool = False
    allowed_origins: StrList = Field(default_factory=lambda: list(DEFAULT_ALLOWED_ORIGINS))
    allowed_hosts: StrList = Field(default_factory=lambda: list(DEFAULT_ALLOWED_HOSTS))
    # Phase 3M: the laptop's tailnet name (e.g. zenbook.tail1234.ts.net). Set = the phone can reach
    # JARVIS through `tailscale serve` (HTTPS inside the tailnet only); empty = phone access off.
    tailnet_host: str | None = None
    launch_url_base: str | None = None  # where the launch link points; default http://127.0.0.1:<port>
    launch_code_ttl_s: int = Field(default=300, ge=10, le=3600)
    session_ttl_hours: int = Field(default=12, ge=1, le=168)
    secret_backend: Literal["auto", "keyring", "env", "memory"] = "auto"  # noqa: S105 (backend name)
    # Provider/model availability check (Phase 2): at startup, then every N seconds; 0 disables.
    llm_check_interval_s: int = Field(default=3600, ge=0)
    # After a check failed for a passing reason (no network yet, provider outage): try again soon.
    llm_retry_interval_s: int = Field(default=60, ge=1)
    # Phase 3 memory search: local multilingual-e5-small (D-14), or "off" for full-text only.
    memory_embedder: Literal["e5-small", "off"] = "e5-small"
    # Phase 3 backups (D-17): the daily backup is checked at startup and then every N seconds;
    # 0 disables the automatic daily backup (manual backups still work).
    backup_check_interval_s: int = Field(default=3600, ge=0)
    # L-1: how often the nightly learning analysis checks whether it is due (0 = never, tests)
    learning_check_interval_s: int = Field(default=600, ge=0)
    # Phase 3V voice (decision B4): the longest phrase, and the largest upload it can make
    # (16 kHz mono 16-bit WAV = 32 000 bytes a second, plus the header).
    voice_max_seconds: int = Field(default=60, ge=1, le=600)
    voice_max_bytes: int = Field(default=2_000_000, ge=1000)
    # Phase 3V-3 live conversation (D-32): the longest conversation, and the silence that ends it
    talk_max_seconds: float = Field(default=600, gt=0, le=3600)
    talk_silence_seconds: float = Field(default=30, gt=0, le=600)

    @field_validator("allowed_origins", "allowed_hosts", mode="before")
    @classmethod
    def _split_list(cls, value: object) -> object:
        if isinstance(value, str):
            text = value.strip()
            if text.startswith("["):
                import json

                return json.loads(text)
            return [item.strip() for item in text.split(",") if item.strip()]
        return value

    @field_validator("tailnet_host", mode="before")
    @classmethod
    def _check_tailnet_host(cls, value: object) -> object:
        if value is None:
            return None
        if not isinstance(value, str):
            raise ValueError("tailnet_host must be a host name")
        text = value.strip().lower().rstrip(".")
        if not text:
            return None
        if not TAILNET_HOST_RE.fullmatch(text):
            raise ValueError(
                "tailnet_host must be the laptop's MagicDNS name ending in .ts.net, "
                "without https:// or a port (e.g. zenbook.tail1234.ts.net)"
            )
        return text

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper_log_level(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value

    @field_validator("data_dir", "frontend_dist", mode="after")
    @classmethod
    def _absolute_paths(cls, value: Path) -> Path:
        return resolve_repo_path(value)

    @property
    def database_path(self) -> Path:
        return self.data_dir / "jarvis.db"

    def effective_allowed_origins(self) -> list[str]:
        extra = [f"https://{self.tailnet_host}"] if self.tailnet_host else []
        return [*self.allowed_origins, *extra]

    def effective_allowed_hosts(self) -> list[str]:
        extra = [self.tailnet_host, f"{self.tailnet_host}:443"] if self.tailnet_host else []
        return [*self.allowed_hosts, *extra]

    def pairing_url_base(self) -> str:
        """Where a pairing link points: the tailnet address when phone access is set up."""
        return f"https://{self.tailnet_host}" if self.tailnet_host else self.effective_launch_url_base()

    def effective_launch_url_base(self) -> str:
        return (self.launch_url_base or f"http://{LOOPBACK_HOST}:{self.port}").rstrip("/")


def check_bind_host(settings: Settings) -> str | None:
    """Return a warning if binding is allowed off loopback, raise if it is not allowed.

    The backend binds to 127.0.0.1 only (D-07); remote access goes through
    ``tailscale serve``. ``JARVIS_ALLOW_NON_LOOPBACK=1`` exists for Replit dev only.
    """
    if settings.host == LOOPBACK_HOST:
        return None
    if not settings.allow_non_loopback:
        raise ValueError(
            f"refusing to bind to {settings.host!r}: JARVIS binds to {LOOPBACK_HOST} only. "
            "Set JARVIS_ALLOW_NON_LOOPBACK=1 only for Replit development."
        )
    return f"binding to non-loopback host {settings.host!r} because JARVIS_ALLOW_NON_LOOPBACK=1"


def config_file_path() -> Path:
    raw = os.getenv("JARVIS_CONFIG_FILE")
    return resolve_repo_path(Path(raw)) if raw else DEFAULT_CONFIG_FILE


def load_settings() -> Settings:
    """Load [app] settings from the optional TOML file, then environment."""
    config_path = config_file_path()
    values: dict[str, object] = {}

    if config_path.is_file():
        try:
            with config_path.open("rb") as config_file:
                document = tomllib.load(config_file)
        except tomllib.TOMLDecodeError as exc:
            raise ValueError(f"Invalid JARVIS config file {config_path}: {exc}") from exc
        app_section = document.get("app", {})
        if not isinstance(app_section, dict):
            raise ValueError(f"Invalid JARVIS config file {config_path}: [app] must be a table")
        values.update(app_section)

    # Environment variables override the file. Drop overridden keys explicitly rather than
    # relying on source ordering, which changed between pydantic-settings releases.
    env_keys = {key.upper() for key in os.environ}
    values = {key: value for key, value in values.items() if f"JARVIS_{key.upper()}" not in env_keys}

    try:
        return Settings(**values)  # type: ignore[arg-type]
    except ValidationError as exc:
        raise ValueError(f"Invalid JARVIS configuration: {exc}") from exc
