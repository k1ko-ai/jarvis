"""Typed non-secret configuration for the Phase 0 backend.

Precedence (highest first): environment variables ``JARVIS_*`` -> ``[app]`` table of
the TOML file -> defaults. Relative paths are resolved against the repository root,
so the backend behaves the same no matter which folder it is started from.
"""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Literal

from pydantic import Field, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/config.py -> parents[2] is the repository root (jarvis/)
REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG_FILE = REPO_ROOT / "config" / "config.toml"

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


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

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper_log_level(cls, value: object) -> object:
        return value.upper() if isinstance(value, str) else value

    @field_validator("data_dir", mode="after")
    @classmethod
    def _absolute_data_dir(cls, value: Path) -> Path:
        return resolve_repo_path(value)

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: object,
        env_settings: object,
        dotenv_settings: object,
        file_secret_settings: object,
    ) -> tuple[object, ...]:
        """Let environment variables override values loaded from TOML."""
        return (env_settings, init_settings, dotenv_settings, file_secret_settings)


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

    try:
        return Settings(**values)  # type: ignore[arg-type]
    except ValidationError as exc:
        raise ValueError(f"Invalid JARVIS configuration: {exc}") from exc
