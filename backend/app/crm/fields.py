"""CRM-1 lists, phone normalisation and money helpers (D-74)."""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from app.core.errors import ApiError
from app.profile import fields as pf

BRANDS = ("dreams", "goforvisa")
DIRECTIONS = ("visa", "study", "other")
SOURCES = ("telegram", "instagram", "facebook", "site", "referral", "call", "office", "other")
LANGUAGES = ("ru", "uz", "en")
STAGES = tuple(range(1, 10))
OUTCOMES = ("visa", "refusal")
# D-74 (3): the reasons a case is lost, kept as codes for the «where we lose sales» report
CLOSE_REASONS = ("expensive", "competitor", "embassy_refusal", "changed_mind", "no_answer", "other")
PAYMENT_KINDS = ("service", "consular_fee")
CURRENCIES = ("USD", "UZS")
EXPONENT = {"USD": 2, "UZS": 0}  # USD in cents, UZS in whole sums

NAME_LIMIT = 120
NOTE_LIMIT = 1000
COMMENT_LIMIT = 300
SHORT_LIMIT = 80

DEFAULT_COUNTRY_CODE = "998"  # Uzbekistan: «90 123 45 67» is +998 90 123 45 67


def normalize_phone(raw: str) -> str:
    """One form for one number: «+998 90 123-45-67», «998901234567» and «90 123 45 67» → +998901234567."""
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 9:
        digits = DEFAULT_COUNTRY_CODE + digits
    if not 10 <= len(digits) <= 15:
        raise ApiError(422, "crm_phone_invalid", "Enter the phone with its country code", {"field": "phone"})
    return "+" + digits


def format_phone(normalized: str) -> str:
    d = normalized.lstrip("+")
    if d.startswith("998") and len(d) == 12:
        return f"+998 {d[3:5]} {d[5:8]}-{d[8:10]}-{d[10:12]}"
    return normalized


def check_text(field: str, value: str | None, limit: int, *, required: bool = False) -> str | None:
    """Trimmed text within its limit, with no document numbers, cards, passwords or keys (CG-1)."""
    text = (value or "").strip()
    if not text:
        if required:
            raise ApiError(422, "crm_required", "This field is required", {"field": field})
        return None
    if len(text) > limit:
        raise ApiError(422, "crm_too_long", "The text is too long", {"field": field, "limit": limit})
    return text


def forbidden(text: str | None) -> str | None:
    return pf.forbidden(text) if text else None


def one_of(field: str, value: str | None, allowed: tuple[str, ...]) -> str:
    if value not in allowed:
        raise ApiError(
            422, "validation_error", f"Unknown {field}", {"field": field, "allowed": list(allowed)}
        )
    return value


def parse_rate(value: str | float | Decimal) -> Decimal:
    try:
        rate = Decimal(str(value).replace(",", ".").replace(" ", ""))
    except InvalidOperation:
        raise ApiError(422, "crm_rate_invalid", "The rate is not a number", {"field": "rate"}) from None
    if not rate.is_finite() or rate <= 0 or rate > Decimal("1000000"):
        raise ApiError(422, "crm_rate_invalid", "The rate is not a valid UZS per USD rate", {"field": "rate"})
    return rate


def usd_minor(amount_minor: int, currency: str, rate: Decimal | None) -> int:
    """The USD value in cents, fixed once on the day a payment is received."""
    if currency == "USD":
        return amount_minor
    assert rate is not None
    cents = Decimal(amount_minor) / rate * 100
    return int(cents.quantize(Decimal(1), rounding=ROUND_HALF_UP))
