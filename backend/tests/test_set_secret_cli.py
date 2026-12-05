import pytest

from app.ops import set_secret
from app.platform.secrets import MemorySecretStore

SYNTHETIC_KEY = "sk-test-SYNTHETIC-0123456789abcdef"


@pytest.fixture
def store(monkeypatch: pytest.MonkeyPatch) -> MemorySecretStore:
    memory = MemorySecretStore()
    monkeypatch.setattr(set_secret, "create_secret_store", lambda *_args: memory)
    return memory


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
