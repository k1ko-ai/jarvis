"""CG-1 defensive measures (MVP_PHASE_SPECS Phase 2). Not a compliance approval.

While setting ``compliance.cg1`` is not ``resolved`` (default ``open``), in a
workspace with ``contains_client_pii = 1``:
* image and PDF attachments are rejected with a clear message;
* Uzbek passport numbers and 14-digit PINFL are detected, the owner is warned and the
  values are masked before anything is stored or sent to a provider;
* such data is never written to memory (Phase 3 reads the ``cg1_masked`` flag).

Tests use synthetic numbers only.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Uzbek biometric passport / ID card: two Latin letters + 7 digits (AA1234567, "AB 1234567").
# Case-insensitive on purpose: a false positive only masks text, a miss leaks a number.
PASSPORT_RE = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{2})[ \t-]?(\d{7})(?!\d)")
# PINFL (personal identification number): 14 digits, optionally grouped by spaces or dashes.
PINFL_RE = re.compile(r"(?<!\d)(\d(?:[ \t-]?\d){13})(?!\d)")

PASSPORT_MASK = "[PASSPORT]"
PINFL_MASK = "[PINFL]"
BLOCKED_MIME_PREFIXES = ("image/",)
BLOCKED_MIMES = ("application/pdf",)


@dataclass(frozen=True)
class MaskResult:
    text: str
    passports: int
    pinfls: int

    @property
    def masked(self) -> bool:
        return bool(self.passports or self.pinfls)


def mask(text: str) -> MaskResult:
    pinfl_count = 0

    def _pinfl(match: re.Match[str]) -> str:
        nonlocal pinfl_count
        if len(re.sub(r"\D", "", match.group(1))) != 14:
            return match.group(0)
        pinfl_count += 1
        return PINFL_MASK

    after_pinfl = PINFL_RE.sub(_pinfl, text)
    after_passport, passport_count = PASSPORT_RE.subn(PASSPORT_MASK, after_pinfl)
    return MaskResult(after_passport, passport_count, pinfl_count)


def enforcement_active(cg1_status: str | None, contains_client_pii: bool) -> bool:
    return contains_client_pii and (cg1_status or "open") != "resolved"


def attachment_blocked(mime: str) -> bool:
    return mime in BLOCKED_MIMES or mime.startswith(BLOCKED_MIME_PREFIXES)
