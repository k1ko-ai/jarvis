"""Provider errors, normalized. Adapters raise only :class:`LLMError`.

The message is safe to show and to log: it never contains the provider's response
body, the request or the key, only the kind and the HTTP status.

Fallback (MVP_PHASE_SPECS Phase 2) is allowed only for timeout, connection error,
429 and 5xx — never for 400, auth errors or content refusals.
"""

from __future__ import annotations

from typing import Literal

ErrorKind = Literal[
    "timeout",
    "connection",
    "rate_limited",
    "server_error",
    "auth",
    "bad_request",
    "refused",
    "model_not_found",
    "unsupported",
    "unknown",
]

FALLBACK_KINDS: frozenset[str] = frozenset({"timeout", "connection", "rate_limited", "server_error"})

# Error codes of the public API (API_SPECIFICATION §16, D-10).
API_CODES: dict[str, str] = {
    "timeout": "provider_timeout",
    "connection": "provider_unavailable",
    "rate_limited": "rate_limited",
    "server_error": "provider_unavailable",
    "auth": "provider_auth",
    "bad_request": "provider_error",
    "refused": "provider_refused",
    "model_not_found": "model_unavailable",
    "unsupported": "provider_error",
    "unknown": "provider_error",
}

_MESSAGES: dict[str, str] = {
    "timeout": "The provider did not answer in time",
    "connection": "Could not connect to the provider",
    "rate_limited": "The provider's rate limit or quota was reached",
    "server_error": "The provider had an internal error",
    "auth": "The provider rejected the API key",
    "bad_request": "The provider rejected the request",
    "refused": "The model declined to answer",
    "model_not_found": "The model is not available for this key",
    "unsupported": "This provider does not support the operation",
    "unknown": "Unexpected provider error",
}


class LLMError(Exception):
    def __init__(self, kind: ErrorKind, provider: str, status: int | None = None) -> None:
        self.kind: ErrorKind = kind
        self.provider = provider
        self.status = status
        suffix = f" (HTTP {status})" if status else ""
        self.message = f"{_MESSAGES[kind]}{suffix}"
        super().__init__(self.message)

    @property
    def fallback_eligible(self) -> bool:
        return self.kind in FALLBACK_KINDS

    @property
    def api_code(self) -> str:
        return API_CODES[self.kind]


def kind_for_status(status: int) -> ErrorKind:
    """Map an HTTP status to an error kind (shared by every adapter)."""
    if status in (401, 403):
        return "auth"
    if status == 404:
        return "model_not_found"
    if status in (408, 504):
        return "timeout"
    if status in (402, 429):  # 402: provider-side spend limit — a quota, like 429
        return "rate_limited"
    if status >= 500:
        return "server_error"
    if 400 <= status < 500:
        return "bad_request"
    return "unknown"
