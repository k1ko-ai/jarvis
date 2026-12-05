from pathlib import Path

import pytest

from app.config import REPO_ROOT, Settings, load_settings


def test_settings_defaults_are_local_and_non_secret() -> None:
    settings = Settings()

    assert settings.env == "dev"
    assert settings.host == "127.0.0.1"
    assert settings.port == 8000
    assert settings.log_level == "INFO"
    assert settings.data_dir == REPO_ROOT / ".jarvis-data"


def test_missing_config_file_falls_back_to_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("JARVIS_CONFIG_FILE", str(tmp_path / "absent.toml"))

    assert load_settings().port == 8000


def test_toml_config_loads_and_environment_overrides(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_path = tmp_path / "config.toml"
    config_path.write_text(
        '[app]\nenv = "test"\nhost = "127.0.0.1"\nport = 8001\nlog_level = "debug"\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("JARVIS_CONFIG_FILE", str(config_path))
    monkeypatch.setenv("JARVIS_PORT", "8002")

    settings = load_settings()

    assert settings.env == "test"
    assert settings.port == 8002
    assert settings.log_level == "DEBUG"


def test_relative_data_dir_is_resolved_from_repo_root(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JARVIS_DATA_DIR", "some-data")

    assert Settings().data_dir == REPO_ROOT / "some-data"


@pytest.mark.parametrize(
    "content",
    [
        "[app]\nport = 70000\n",
        '[app]\nlog_level = "LOUD"\n',
        '[app]\nenv = "staging"\n',
        "app = 5\n",
        "[app\nbroken",
    ],
)
def test_invalid_config_gives_clear_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, content: str
) -> None:
    config_path = tmp_path / "config.toml"
    config_path.write_text(content, encoding="utf-8")
    monkeypatch.setenv("JARVIS_CONFIG_FILE", str(config_path))

    with pytest.raises(ValueError, match="JARVIS"):
        load_settings()
