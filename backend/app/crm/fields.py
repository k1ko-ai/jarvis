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
# CRM-2 (decision 6): universities pay in their own currency; converted to USD at the CBU rate
COMMISSION_CURRENCIES = ("USD", "UZS", "EUR", "CAD", "GBP")
EXPONENT = {"USD": 2, "UZS": 0, "EUR": 2, "CAD": 2, "GBP": 2}  # cents, UZS in whole sums
DOC_STATUSES = ("missing", "present", "not_needed")
EXPIRY_WARN_DAYS = 30  # decision 4: «истекает через N дн.» 30 days before
SHARE_KINDS = ("percent", "fixed")
TITLE_LIMIT = 120
# Lead statuses (owner 2026-12-24): groups for «Где теряем лиды»; colours of the owner's Google sheet.
# D-85: «contract» — a closed sale (the owner's «Shartnoma qildi»).
LEAD_GROUPS = ("no_answer", "thinking", "hot", "info_given", "lost", "other_region", "contract")
# D-85: a case at this stage or later («Договор и предоплата») counts as a contract in the report,
# whatever its lead status: the stage is the main record of a sale.
CONTRACT_STAGE = 4
# colour code → (fill, text): the same in the CRM and in the Excel file
LEAD_COLORS: dict[str, tuple[str, str]] = {
    "light_blue": ("9FC5E8", "000000"),
    "yellow": ("FFE599", "000000"),
    "red": ("E06666", "FFFFFF"),
    "brown": ("8B5A2B", "FFFFFF"),
    "light_red": ("F4CCCC", "000000"),
    "black": ("000000", "FFFFFF"),
    "dark_blue": ("1C4587", "FFFFFF"),
    "purple": ("8E7CC3", "FFFFFF"),
    "dark_teal": ("134F5C", "FFFFFF"),
    "light_gray": ("D9D9D9", "000000"),
    "green": ("93C47D", "000000"),
    "orange": ("F6B26B", "000000"),
    "gray": ("999999", "FFFFFF"),
}
# name, hint (Russian), colour, group — the starting list, edited by the owner afterwards
LEAD_STATUSES_START: tuple[tuple[str, str, str, str], ...] = (
    ("O'ylab ko'radi", "подумает", "light_blue", "thinking"),
    ("Ko'tarmadi", "не взял трубку", "yellow", "no_answer"),
    ("Noto'g'ri raqam", "неверный номер", "red", "lost"),
    ("Uzoq muddat", "долгий срок", "brown", "thinking"),
    ("Programmani o'tkazvoldi", "пропустил программу", "light_red", "lost"),
    ("O'chiq", "выключен", "black", "no_answer"),
    ("Band", "занят", "dark_blue", "no_answer"),
    ("1 hafta ichida olishi rejalashtirvoti", "купит в течение недели", "purple", "hot"),
    ("Boshqa viloyat", "другая область", "dark_teal", "other_region"),
    ("Ma'lumot berildi", "информация дана", "light_gray", "info_given"),
)
LEAD_NAME_LIMIT = 60
LEAD_HINT_LIMIT = 120

NAME_LIMIT = 120
NOTE_LIMIT = 1000
COMMENT_LIMIT = 300
SHORT_LIMIT = 80

DEFAULT_COUNTRY_CODE = "998"  # Uzbekistan: «00 123 45 67» is +998 00 123 45 67


def normalize_phone(raw: str) -> str:
    """One form for one number: «+998 00 123-45-67», «998001234567» and «00 123 45 67» → +998001234567."""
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


def parse_percent(field: str, value: object) -> int:
    """«10», «12,5» → basis points (1000, 1250); between 0 and 100 %."""
    try:
        number = Decimal(str(value).replace(",", ".").replace("%", "").strip())
    except InvalidOperation:
        raise ApiError(422, "validation_error", "The percent is not a number", {"field": field}) from None
    if not number.is_finite() or number <= 0 or number > 100:
        raise ApiError(
            422, "validation_error", "The percent must be above 0 and at most 100", {"field": field}
        )
    return int((number * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def percent_of(amount_minor: int, basis_points: int) -> int:
    return int((Decimal(amount_minor) * basis_points / 10000).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def positive(field: str, value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value <= 0:
        raise ApiError(422, "validation_error", "The amount must be above zero", {"field": field})
    return value


def to_usd(amount_minor: int, currency: str, currency_rate: Decimal | None, usd_rate: Decimal | None) -> int:
    """USD cents of an amount: UZS through the USD rate; EUR/CAD/GBP through UZS at the same day's rates."""
    if currency == "USD":
        return amount_minor
    assert usd_rate is not None
    if currency == "UZS":
        return usd_minor(amount_minor, "UZS", usd_rate)
    assert currency_rate is not None
    uzs = Decimal(amount_minor) / 10 ** EXPONENT[currency] * currency_rate
    return int((uzs / usd_rate * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))
