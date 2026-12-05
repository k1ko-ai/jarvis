from pathlib import Path

from app.config import Settings


def test_settings_defaults_are_local_and_non_secret(monkeypatch) -> None:
    for name in (
        "JARVIS_ENV",
        "JARVIS_HOST",
        "JARVIS_PORT",
        "JARVIS_LOG_LEVEL",
        "JARVIS_DATA_DIR",
    ):
        monkeypatch.delenv(name, raising=False)
    settings = Settings()

    assert settings.host == "127.0.0.1"
    assert settings.port == 8000
    assert settings.env == "dev"


def test_toml_config_loads_and_environment_overrides(tmp_path: Path, monkeypatch) -> None:
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        '[app]\nenv = "test"\nhost = "127.0.0.1"\nport = 8001\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("JARVIS_CONFIG_FILE", str(config_path))
    monkeypatch.setenv("JARVIS_PORT", "8002")

    from app.config import load_settings

    settings = load_settings()

    assert settings.env == "test"
    assert settings.port == 8002
