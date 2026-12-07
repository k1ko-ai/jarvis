"""Redact secrets and personal identifiers from text and nested objects.

Every match is replaced by ``[REDACTED:<type>]``. Used by the logging pipeline on
every event; later phases reuse it for audit records and LLM traffic.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Callable
from typing import Any

__all__ = ["is_sensitive_key", "redact", "redact_obj", "redact_text"]


def _marker(label: str) -> str:
    return f"[REDACTED:{label}]"


def _luhn_ok(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2 == 1:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def _iban_ok(candidate: str) -> bool:
    compact = candidate.replace(" ", "").upper()
    if not 15 <= len(compact) <= 34:
        return False
    rearranged = compact[4:] + compact[:4]
    numeric = "".join(str(int(char, 36)) for char in rearranged)
    return int(numeric) % 97 == 1


def _shannon_entropy(value: str) -> float:
    counts = Counter(value)
    length = len(value)
    return -sum((count / length) * math.log2(count / length) for count in counts.values())


def _replace_card(match: re.Match[str]) -> str:
    digits = re.sub(r"[ -]", "", match.group(0))
    return _marker("card") if 13 <= len(digits) <= 19 and _luhn_ok(digits) else match.group(0)


def _replace_iban(match: re.Match[str]) -> str:
    return _marker("iban") if _iban_ok(match.group(0)) else match.group(0)


def _replace_credential(match: re.Match[str]) -> str:
    # Keep the key name so logs stay readable: "password=[REDACTED:credential]".
    return f"{match.group(1)}{match.group(2)}{_marker('credential')}"


def _replace_high_entropy(match: re.Match[str]) -> str:
    token = match.group(0)
    has_letter = any(char.isalpha() for char in token)
    has_digit = any(char.isdigit() for char in token)
    if has_letter and has_digit and _shannon_entropy(token) >= 4.0:
        return _marker("secret")
    return token


_Replacement = str | Callable[[re.Match[str]], str]

# Order matters: specific provider formats first, generic high-entropy last.
_RULES: tuple[tuple[re.Pattern[str], _Replacement], ...] = (
    (re.compile(r"\bsk-ant-[A-Za-z0-9_-]{12,}"), _marker("api_key")),
    (re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{12,}"), _marker("api_key")),
    (re.compile(r"\bAIza[A-Za-z0-9_-]{20,}"), _marker("api_key")),
    (re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]+", re.IGNORECASE), _marker("bearer")),
    (re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+"), _marker("jwt")),
    (
        re.compile(
            r"(?i)\b(password|passwd|secret|api[_-]?key|access[_-]?token|client[_-]?secret)"
            r"(\"?\s*[=:]\s*\"?)(?!\[REDACTED)([^\s,;\"']+)"
        ),
        _replace_credential,
    ),
    (re.compile(r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]){11,30}\b"), _replace_iban),
    (re.compile(r"\b[A-Z]{2}\d{7}\b"), _marker("passport")),
    (re.compile(r"\b\d{14}\b"), _marker("pinfl")),
    (re.compile(r"\b\d(?:[ -]?\d){12,18}\b"), _replace_card),
    (re.compile(r"(?<![A-Za-z0-9+/_=-])[A-Za-z0-9+/_=-]{32,}"), _replace_high_entropy),
)

# JARVIS's own backup file names (app/ops/backup.py) are logged on purpose. Their date-time digits
# pass the card check and the whole name looks like a high-entropy token, so they are kept as
# they are. The shape carries only digits and a fixed word: it cannot hide a secret.
_SAFE_NAMES = re.compile(
    r"(?<![A-Za-z0-9_-])(?:jarvis-\d{8}-\d{6}-(?:daily|manual|pre_restore)\.jbak(?:\.status\.json)?"
    r"|pre-migration-\d{8}-\d{6}-[0-9a-z_]{1,64}\.db)(?![A-Za-z0-9_-])"
)

_SENSITIVE_KEYS = frozenset(
    {
        "password",
        "passwd",
        "pwd",
        "pin",
        "secret",
        "token",
        "api_key",
        "apikey",
        "access_token",
        "refresh_token",
        "session_token",
        "authorization",
        "credential",
        "credentials",
        "private_key",
        "client_secret",
    }
)
_SENSITIVE_SUFFIXES = ("_password", "_secret", "_api_key", "_token")


def is_sensitive_key(key: object) -> bool:
    """True for mapping keys whose string values must never be logged."""
    if not isinstance(key, str):
        return False
    normalized = key.strip().lower().replace("-", "_")
    return normalized in _SENSITIVE_KEYS or normalized.endswith(_SENSITIVE_SUFFIXES)


def redact_text(text: str) -> str:
    """Return ``text`` with every recognised value replaced by a typed marker."""
    parts: list[str] = []
    start = 0
    for safe in _SAFE_NAMES.finditer(text):
        parts += [_apply_rules(text[start : safe.start()]), safe.group(0)]
        start = safe.end()
    parts.append(_apply_rules(text[start:]))
    return "".join(parts)


def _apply_rules(text: str) -> str:
    result = text
    for pattern, replacement in _RULES:
        result = pattern.sub(replacement, result)
    return result


def redact(text: str) -> str:
    """Spec name (PHASE_0_SPEC 0.5); same as :func:`redact_text`."""
    return redact_text(text)


def redact_obj(value: Any) -> Any:
    """Recursively redact strings in mappings, lists, tuples and sets.

    String values stored under sensitive keys (``password``, ``token`` ...) are
    replaced entirely, even when they do not look like a known secret format.
    """
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        return {
            key: _marker("credential")
            if is_sensitive_key(key) and isinstance(item, str | bytes)
            else redact_obj(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact_obj(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_obj(item) for item in value)
    if isinstance(value, set | frozenset):
        return [redact_obj(item) for item in value]
    return value
