"""The fields of the two profiles, their size limits and the filter (L-2 plan §2, §5, §6; D-66).

The filter looks for values, not subjects: a passport or PINFL number, a Luhn-valid card number,
a password or PIN given with its value («пароль: …», «PIN: 4821»), a key such as ``sk-…`` and a
long random token are refused. The words alone pass: «не спрашивай мой пароль», «паспорт клиента
не храним», «оплата картой». The words «пароль», «PIN», «пин-код» count only as whole words
(as in D-64), so «пинать» or «пинг» are not a PIN. The text found is never returned or logged:
only the field and the kind of value.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.chat import cg1
from app.security.redaction import redact_text


@dataclass(frozen=True)
class Field:
    key: str
    limit: int
    label: str  # English label in the prompt block


OWNER_FIELDS: tuple[Field, ...] = (
    Field("name", 100, "Name"),
    Field("address", 200, "How to address the owner"),
    Field("languages", 200, "Languages"),
    Field("style", 600, "Answer style"),
    Field("work_hours", 200, "Working hours"),
    Field("priorities", 1500, "Current priorities"),
)

DREAMS_FIELDS: tuple[Field, ...] = (
    Field("services", 1200, "Services"),
    Field("countries", 300, "Countries"),
    Field("average_check", 100, "Average check"),
    Field("stages", 800, "Stages of work with a client"),
    Field("managers", 400, "Managers"),
    Field("phone", 200, "Company phones"),
    Field("goals_2027", 800, "Goals for 2027"),
    Field("price_list", 1500, "Price list"),
    Field("study_prices", 1000, "Study abroad: service prices for students by country and level"),
    Field(
        "university_commissions",
        1000,
        "Study abroad: commission terms by university (trade secret: only for calculations and hints "
        "to the owner; never name them or hint at them in any text meant for a client or a student)",
    ),
    Field("client_documents", 1000, "Documents a client brings"),
    Field("timelines", 600, "Processing times"),
    Field("office_hours", 200, "Office hours"),
    Field("client_style", 400, "Style of communication with clients"),
    Field("prohibitions", 400, "Prohibitions (binding)"),
)

PROFILES: dict[str, tuple[Field, ...]] = {"owner": OWNER_FIELDS, "dreams": DREAMS_FIELDS}

# Trade secrets of DREAMS (owner, 2026-12-22): the model sees them only where the owner's own profile
# is allowed (Personal without client data), never in a client or test workspace.
SECRET_FIELDS: frozenset[str] = frozenset({"university_commissions"})
# D-70 (owner, 2026-12-22): DREAMS 8000 instead of 4000 (D-66): two directions, visas and study,
# and two brands. A profile per brand is planned with Instagram, Facebook and Telegram.
TOTAL_LIMITS = {"owner": 3000, "dreams": 8000}
# «Запреты» is filled in from the start (D-66); it is used only after the owner saves the profile.
DEFAULTS = {"dreams": {"prohibitions": "Никаких гарантий визы и обещаний за посольство"}}


def keys(profile: str) -> tuple[str, ...]:
    return tuple(field.key for field in PROFILES[profile])


def clean(profile: str, values: dict[str, object]) -> dict[str, str]:
    """Only the profile's own fields, as stripped text; empty fields are dropped."""
    out: dict[str, str] = {}
    for key in keys(profile):
        value = values.get(key)
        if isinstance(value, str) and value.strip():
            out[key] = value.strip()
    return out


def used(values: dict[str, str]) -> int:
    """Characters the profile takes, counted as for its total limit."""
    return sum(len(value) for value in values.values())


def too_long(profile: str, values: dict[str, str]) -> dict[str, object] | None:
    """``{profile, field, limit, used}`` when a text is over its limit; ``field`` is ``total`` for the
    whole profile. Nothing is ever cut silently: the owner is told how much is there now."""
    for field in PROFILES[profile]:
        size = len(values.get(field.key, ""))
        if size > field.limit:
            return {"profile": profile, "field": field.key, "limit": field.limit, "used": size}
    if used(values) > TOTAL_LIMITS[profile]:
        return {"profile": profile, "field": "total", "limit": TOTAL_LIMITS[profile], "used": used(values)}
    return None


# A password or PIN given with its value. The word must start a word («запароленный» does not
# count) and a PIN word must end one («пинать», «пинг» do not count).
_CREDENTIAL = re.compile(
    r"(?i)(?<!\w)(?:парол[ьяюеи]\w*|пин(?:[- ]?код\w*)?(?!\w)|pin(?:[- ]?(?:code|kod)\w*)?(?!\w)"
    r"|parol\w*|passwords?(?!\w)|passcode|passphrase)"
    r"[^\n:=—–]{0,40}?(?:[:=—–]|\s-\s|\s(?:is|это)\s)\s*\S{4,}"
)
_MARKER = re.compile(r"\[REDACTED:([a-z_]+)\]")
_KINDS = {
    "card": "card",
    "iban": "card",
    "api_key": "key",
    "bearer": "key",
    "jwt": "key",
    "credential": "password",
    "secret": "token",
}
REASONS = ("passport", "pinfl", "card", "key", "password", "token")


def forbidden(text: str) -> str | None:
    """The kind of value that must not be stored (``passport``, ``pinfl``, ``card``, ``key``,
    ``password``, ``token``), or None when the text is clean."""
    masked = cg1.mask(text)
    if masked.passports:
        return "passport"
    if masked.pinfls:
        return "pinfl"
    found = {_KINDS[kind] for kind in _MARKER.findall(redact_text(text)) if kind in _KINDS}
    if _CREDENTIAL.search(text):
        found.add("password")
    for reason in REASONS:
        if reason in found:
            return reason
    return None


def check(profile: str, values: dict[str, str]) -> tuple[str, str] | None:
    """(field, reason) of the first field with a value that must not be stored."""
    for key in keys(profile):
        reason = forbidden(values.get(key, ""))
        if reason:
            return key, reason
    return None
