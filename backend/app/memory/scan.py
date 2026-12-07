"""What must never enter memory (MEMORY_ARCHITECTURE §4 step 2, CG-1).

* Secrets: the redaction rules (provider key formats, bearer/JWT, ``password=…``, IBAN,
  Luhn-valid card numbers, high-entropy tokens) plus passwords and PINs told in words in
  ru/uz/en ("пароль от почты: …") — any match rejects the candidate.
* Client identifiers: passport numbers and PINFL, raw or already masked ([PASSPORT],
  [PINFL]); with CG-1 open they never reach memory in any form.
"""

from __future__ import annotations

import re

from app.chat import cg1
from app.security.redaction import redact_text

_MARKER = re.compile(r"\[REDACTED:([a-z_]+)\]")
# A password or PIN told in words ("пароль от почты: …", "parolim — …", "my PIN is 4821").
# The redaction rules only know ``password=…``; in memory any spelled-out credential is rejected.
_CREDENTIAL = re.compile(
    r"(?i)(?:парол[ьяюеи]\w*|пин[- ]?код\w*|\bpin\b|pin[- ]?kod\w*|parol\w*|passwords?|passcode|passphrase)"
    r"[^\n:=—–]{0,40}?(?:[:=—–]|\s-\s|\s(?:is|это|—)\s)\s*\S{4,}"
)
_CG1_MASKS = (cg1.PASSPORT_MASK, cg1.PINFL_MASK)


def secret_kinds(text: str) -> list[str]:
    """Kinds of secret found in ``text`` (empty when clean)."""
    found = set(_MARKER.findall(redact_text(text))) - {"passport", "pinfl"}
    if _CREDENTIAL.search(text):
        found.add("credential")
    return sorted(found)


def has_client_identifiers(text: str) -> bool:
    if any(mask in text for mask in _CG1_MASKS):
        return True
    return cg1.mask(text).masked


def rejection_reason(text: str) -> str | None:
    """``secret`` / ``client_identifier`` / None."""
    if has_client_identifiers(text):
        return "client_identifier"
    if secret_kinds(text):
        return "secret"
    return None
