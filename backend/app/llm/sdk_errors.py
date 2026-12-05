"""Error mapping for the Stainless-generated SDKs (openai, anthropic) and raw httpx2.

Only the exception type and the HTTP status are used; response bodies are never
copied into messages or logs (they may echo the prompt).
"""

from __future__ import annotations

from typing import Any

import httpx2

from app.llm.errors import ErrorKind, LLMError, kind_for_status

# Error types carried inside an SSE stream (status 200) by Anthropic and others.
_STREAM_ERROR_KINDS: dict[str, ErrorKind] = {
    "overloaded_error": "server_error",
    "api_error": "server_error",
    "rate_limit_error": "rate_limited",
    "authentication_error": "auth",
    "permission_error": "auth",
    "not_found_error": "model_not_found",
    "invalid_request_error": "bad_request",
    "request_too_large": "bad_request",
}


def _stream_error_kind(body: Any) -> ErrorKind:
    error = body.get("error") if isinstance(body, dict) else None
    error_type = error.get("type") if isinstance(error, dict) else None
    return _STREAM_ERROR_KINDS.get(str(error_type), "unknown")


def map_sdk_error(sdk: Any, exc: BaseException, provider: str) -> LLMError:
    """``sdk`` is the ``openai`` or ``anthropic`` module (same exception hierarchy)."""
    if isinstance(exc, LLMError):
        return exc
    if isinstance(exc, sdk.APITimeoutError):  # subclass of APIConnectionError: check first
        return LLMError("timeout", provider)
    if isinstance(exc, sdk.APIConnectionError):
        return LLMError("connection", provider)
    if isinstance(exc, sdk.APIStatusError):
        status = int(exc.status_code)
        if status < 400:  # error event inside a 200 stream
            return LLMError(_stream_error_kind(exc.body), provider)
        return LLMError(kind_for_status(status), provider, status)
    return map_transport_error(exc, provider)


def map_transport_error(exc: BaseException, provider: str) -> LLMError:
    if isinstance(exc, httpx2.TimeoutException):
        return LLMError("timeout", provider)
    if isinstance(exc, httpx2.TransportError):
        return LLMError("connection", provider)
    if isinstance(exc, httpx2.HTTPStatusError):
        status = exc.response.status_code
        return LLMError(kind_for_status(status), provider, status)
    return LLMError("unknown", provider)
