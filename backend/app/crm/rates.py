"""The official USD rate of the Central Bank of Uzbekistan (cbu.uz) for a day (D-74).

Only the date and the currency code are sent. The answer is the rate in force on that day (for a
Sunday, the one the bank set on Friday); its own date is kept. A failed request is an error for
the owner to enter the rate by hand: no older or other day's rate is ever used silently.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

import httpx2
import structlog

log = structlog.get_logger("jarvis.crm")

CBU_URL = "https://cbu.uz/ru/arkhiv-kursov-valyut/json/{currency}/{day}/"
TIMEOUT_S = 10.0


@dataclass(frozen=True)
class Rate:
    rate: Decimal  # UZS per 1 unit of the currency
    set_date: str  # YYYY-MM-DD, the day the bank set it


class RateUnavailable(Exception):
    pass


RateFetcher = Callable[[str, str], Awaitable[Rate]]


def parse_cbu(payload: object, currency: str, day: str) -> Rate:
    """Read the bank's answer; anything unexpected is RateUnavailable."""
    if not isinstance(payload, list) or not payload or not isinstance(payload[0], dict):
        raise RateUnavailable("empty answer")
    row = payload[0]
    if row.get("Ccy") != currency:
        raise RateUnavailable("another currency")
    try:
        nominal = Decimal(str(row.get("Nominal", "1")))
        rate = Decimal(str(row["Rate"])) / nominal
        set_date = datetime.strptime(str(row["Date"]), "%d.%m.%Y").date()
    except Exception as exc:
        raise RateUnavailable("unreadable answer") from exc
    if rate <= 0 or set_date > date.fromisoformat(day):
        raise RateUnavailable("a rate set after the day asked for")
    return Rate(rate=rate, set_date=set_date.isoformat())


async def fetch_cbu(currency: str, day: str) -> Rate:
    url = CBU_URL.format(currency=currency, day=day)
    try:
        async with httpx2.AsyncClient(timeout=TIMEOUT_S, follow_redirects=False) as client:
            response = await client.get(url)
    except Exception as exc:
        log.warning("crm_rate_fetch_failed", reason=type(exc).__name__)
        raise RateUnavailable("no connection") from exc
    if response.status_code != 200:
        log.warning("crm_rate_fetch_failed", status=response.status_code)
        raise RateUnavailable(f"status {response.status_code}")
    try:
        payload = response.json()
    except ValueError as exc:
        raise RateUnavailable("not json") from exc
    return parse_cbu(payload, currency, day)
