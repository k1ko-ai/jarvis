"""Live checks against the real provider APIs (Phase 2 acceptance 10, second part).

Skipped unless the owner opts in on their own machine; CI never runs them. Each provider
is checked only if its key is in the local SecretStore (``scripts\\set-secret.ps1 <kind>``)
and a model is named for it: model ids are never hardcoded (Phase 2 spec).

    $env:JARVIS_LIVE_TESTS = '1'
    $env:JARVIS_LIVE_MODEL_OPENAI = '<model id from the Test button list>'
    .\\backend\\.venv\\Scripts\\python.exe -m pytest backend\\tests\\test_llm_live.py -v -o addopts=""

If the provider was added in Settings under another id (e.g. ``k1ko-claude``), name it with
``$env:JARVIS_LIVE_PROVIDER_ANTHROPIC = 'k1ko-claude'``: the key is stored under that id.

Each call asks for a one-word reply. The cap is 2048 tokens because thinking models spend
output tokens before the text; with a short prompt a run still costs a fraction of a cent.
The key is read from the SecretStore and never printed; assertions check it does not
appear in any output text.
"""

from __future__ import annotations

import os

import pytest

from app.config import load_settings
from app.llm.errors import LLMError
from app.llm.factory import build_provider, secret_name
from app.llm.types import ChatMessage, ChatRequest
from app.platform import get_platform
from app.platform.secrets import create_secret_store

LIVE = os.environ.get("JARVIS_LIVE_TESTS") == "1"
KINDS = ("openai", "anthropic", "google")

pytestmark = pytest.mark.skipif(not LIVE, reason="live provider tests run only with JARVIS_LIVE_TESTS=1")


def _key_and_model(kind: str) -> tuple[str, str]:
    model = os.environ.get(f"JARVIS_LIVE_MODEL_{kind.upper()}", "").strip()
    if not model:
        pytest.skip(f"JARVIS_LIVE_MODEL_{kind.upper()} is not set")
    # The key is stored under the provider's id: the kind by default, or the id the owner chose in
    # Settings → AI-провайдеры (e.g. JARVIS_LIVE_PROVIDER_ANTHROPIC=k1ko-claude).
    provider_id = os.environ.get(f"JARVIS_LIVE_PROVIDER_{kind.upper()}", "").strip() or kind
    store = create_secret_store(load_settings().secret_backend, get_platform().default_secret_backend)
    key = store.get(secret_name(provider_id))
    if not key:
        pytest.skip(f"no key stored as {secret_name(provider_id)}")
    return key, model


@pytest.mark.parametrize("kind", KINDS)
async def test_live_models_and_streaming(kind: str) -> None:
    key, model = _key_and_model(kind)
    provider = build_provider(kind, kind, key)
    try:
        models = [m.id for m in await provider.list_models()]
        assert models, "the provider listed no models"
        assert any(model == m or m.endswith("/" + model) for m in models), f"{model} is not in the list"

        request = ChatRequest(
            model=model,
            messages=(ChatMessage.user("Reply with exactly one word: pong"),),
            # Thinking models (Claude Sonnet 5.5, GPT-5) spend output tokens before the text: a tiny
            # cap returns no text at all (R2-6). Only generated tokens are billed.
            max_tokens=2048,
        )
        text = ""
        usage = None
        async for chunk in provider.stream(request):
            if chunk.kind == "text":
                text += chunk.text
            elif chunk.kind == "done":
                usage = chunk.usage
        assert text.strip(), "no text was streamed"
        assert usage is not None and usage.tokens_in > 0
        assert key not in text
    finally:
        await provider.aclose()


@pytest.mark.parametrize("kind", KINDS)
async def test_live_bad_key_is_an_auth_error_without_the_key(kind: str) -> None:
    _, model = _key_and_model(kind)
    fake_key = "jarvis-live-test-invalid-key-0000000000"
    provider = build_provider(kind, kind, fake_key)
    try:
        with pytest.raises(LLMError) as caught:
            await provider.chat(ChatRequest(model=model, messages=(ChatMessage.user("ping"),), max_tokens=8))
        assert caught.value.kind in ("auth", "bad_request")
        assert fake_key not in str(caught.value)
    finally:
        await provider.aclose()
