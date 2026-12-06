"""What must never enter memory (MEMORY_ARCHITECTURE §4 step 2, CG-1).

* Secrets: the redaction rules (provider key formats, bearer/JWT, ``password=…``, IBAN,
  Luhn-valid card numbers, high-entropy tokens) — any match rejects the candidate.
* Client identifiers: passport numbers and PINFL, raw or already masked ([PASSPORT],
  [PINFL]); with CG-1 open they never reach memory in any form.
"""

from __future__ import annotations

import re

from app.chat import cg1
from app.security.redaction import redact_text

_MARKER = re.compile(r"\[REDACTED:([a-z_]+)\]")
_CG1_MASKS = (cg1.PASSPORT_MASK, cg1.PINFL_MASK)


def secret_kinds(text: str) -> list[str]:
    """Kinds of secret found in ``text`` (empty when clean)."""
    redacted = redact_text(text)
    if redacted == text:
        return []
    found = _MARKER.findall(redacted)
    return sorted(set(found) - {"passport", "pinfl"})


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
