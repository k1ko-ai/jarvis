import sqlite3
from pathlib import Path

import pytest

from app.db.engine import upgrade_database
from app.ops import set_secret
from app.platform.secrets import MemorySecretStore
from tests.conftest import make_settings

SYNTHETIC_KEY = "sk-test-SYNTHETIC-0123456789abcdef"


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch, data_dir: Path) -> MemorySecretStore:
    memory = MemorySecretStore()
    monkeypatch.setattr(set_secret, "create_secret_store", lambda *_args: memory)
    # Never the owner's config: the CLI writes its Journal into the database of these settings.
    monkeypatch.setattr(set_secret, "load_settings", lambda: make_settings(data_dir))
    return memory


def _journal(data_dir: Path) -> list[tuple[str, str, str, str]]:
    with sqlite3.connect(data_dir / "jarvis.db") as connection:
        return connection.execute(
            "select actor, action, target, data_json from audit_log where action like 'secret.%' order by id"
        ).fetchall()


def test_stores_value_from_hidden_prompt_without_printing_it(
    store: MemorySecretStore, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(set_secret.getpass, "getpass", lambda _prompt: f"  {SYNTHETIC_KEY}\n")

    assert set_secret.main(["provider.openai.api_key"]) == 0

    assert store.get("provider.openai.api_key") == SYNTHETIC_KEY
    out = capsys.readouterr()
    assert SYNTHETIC_KEY not in out.out + out.err


def test_rejects_empty_value_and_bad_name(store: MemorySecretStore, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(set_secret.getpass, "getpass", lambda _prompt: "   ")
    assert set_secret.main(["provider.openai.api_key"]) == 1
    assert set_secret.main(["Bad Name"]) == 2
    assert store.names() == []


def test_delete(store: MemorySecretStore) -> None:
    store.set("provider.google.api_key", SYNTHETIC_KEY)
    assert set_secret.main(["provider.google.api_key", "--delete"]) == 0
    assert store.get("provider.google.api_key") is None


def test_the_script_writes_each_change_to_the_journal_without_the_value(
    store: MemorySecretStore, monkeypatch: pytest.MonkeyPatch, data_dir: Path
) -> None:
    """D-65: set-secret.ps1 changes are in the Journal: the name and «script», never the value."""
    data_dir.mkdir(parents=True)
    upgrade_database(data_dir / "jarvis.db")
    monkeypatch.setattr(set_secret.getpass, "getpass", lambda _prompt: SYNTHETIC_KEY)
    assert set_secret.main(["provider.openai.api_key"]) == 0
    assert set_secret.main(["provider.openai.api_key", "--delete"]) == 0
    assert set_secret.main(["provider.openai.api_key", "--delete"]) == 0  # nothing to delete: no entry
    assert _journal(data_dir) == [
        ("user", "secret.set", "provider.openai.api_key", '{"source": "script"}'),
        ("user", "secret.delete", "provider.openai.api_key", '{"source": "script"}'),
    ]
    with sqlite3.connect(data_dir / "jarvis.db") as connection:
        assert SYNTHETIC_KEY not in "\n".join(connection.iterdump())


def test_before_the_first_start_there_is_no_journal_and_the_key_is_still_stored(
    store: MemorySecretStore,
    monkeypatch: pytest.MonkeyPatch,
    data_dir: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(set_secret.getpass, "getpass", lambda _prompt: SYNTHETIC_KEY)
    assert set_secret.main(["provider.openai.api_key"]) == 0
    assert store.get("provider.openai.api_key") == SYNTHETIC_KEY
    assert "Journal is not created yet" in capsys.readouterr().out
    assert not (data_dir / "jarvis.db").exists()


def test_a_test_build_cannot_change_the_owner_keys_from_the_script(
    monkeypatch: pytest.MonkeyPatch, data_dir: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The shared Credential Manager (a stand-in here): a copy of the data is not the owner's JARVIS."""
    shared = MemorySecretStore()
    shared.backend = "keyring"  # type: ignore[misc]
    shared.set("provider.openai.api_key", "sk-owner-SYNTHETIC")
    monkeypatch.setattr(set_secret, "create_secret_store", lambda *_args: shared)
    monkeypatch.setattr(set_secret, "load_settings", lambda: make_settings(data_dir))
    monkeypatch.setattr(set_secret.getpass, "getpass", lambda _prompt: SYNTHETIC_KEY)
    assert set_secret.main(["provider.openai.api_key"]) == 1
    assert set_secret.main(["provider.openai.api_key", "--delete"]) == 1
    assert shared.get("provider.openai.api_key") == "sk-owner-SYNTHETIC"
    assert "test build" in capsys.readouterr().err
