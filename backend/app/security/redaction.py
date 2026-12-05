"""Redact common secret and personal-identifier patterns from text and objects."""

from __future__ import annotations

import re
from typing import Any

_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bsk-(?:proj-|ant-)?[A-Za-z0-9_-]{12,}\b"), "api_key"),
    (re.compile(r"\bAIza[A-Za-z0-9_-]{20,}\b"), "api_key"),
    (re.compile(r"\bBearer\s+[A-Za-z0-9._~+/=-]+", re.IGNORECASE), "bearer"),
    (
        re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b"),
        "jwt",
    ),
    (
        re.compile(r"(?i)(password|secret|api_key)(\s*[=:]\s*)([^\s,;]+)"),
        "credential",
    ),
    (re.compile(r"\b[A-Z]{2}\d{7}\b"), "passport"),
    (re.compile(r"\b\d{14}\b"), "pinfl"),
    (re.compile(r"\b[A-Z]{2}\d{2}(?: ?\d){18,30}\b"), "iban"),
)


def redact_text(text: str) -> str:
    """Return text with recognized values replaced by typed markers."""
    result = text
    for pattern, label in _PATTERNS:
        result = pattern.sub(f"[REDACTED:{label}]", result)
    return result


def redact_obj(value: Any) -> Any:
    """Recursively redact strings in mappings and sequences."""
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        return {key: redact_obj(item) for key, item in value.items()}
    if isinstance(value, list):
        return [redact_obj(item) for item in value]
    if isinstance(value, tuple):
        return tuple(redact_obj(item) for item in value)
    return value
