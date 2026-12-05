"""Typed non-secret configuration for the Phase 0 backend."""

from __future__ import annotations

import os
import tomllib
from pathlib import Path

from pydantic import Field, ValidationError
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="JARVIS_", extra="ignore")

    env: str = "dev"
    host: str = "127.0.0.1"
    port: int = Field(default=8000, ge=1, le=65535)
    log_level: str = "INFO"
    data_dir: Path = Path("../.jarvis-data")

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


def load_settings() -> Settings:
    """Load [app] settings from the optional TOML file, then environment."""
    config_path = Path(os.getenv("JARVIS_CONFIG_FILE", "../config/config.toml"))
    values: dict[str, object] = {}

    if config_path.is_file():
        with config_path.open("rb") as config_file:
            document = tomllib.load(config_file)
        app_section = document.get("app", {})
        if not isinstance(app_section, dict):
            raise ValueError("[app] in config TOML must be a table")
        values.update(app_section)

    try:
        return Settings(**values)
    except ValidationError as exc:
        raise ValueError(f"Invalid JARVIS configuration: {exc}") from exc
