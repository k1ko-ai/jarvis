"""CRM-1 (D-74): clients, cases, the 9 stages, payments, rates and debts.

Names, phones, notes and close comments are encrypted with the memory key, bound to the row id;
duplicates are found by ``phone_hmac`` (an HMAC of the normalised phone). The Journal gets ids,
stages, amounts and field names, never a name, a phone or a note. Nothing here reaches a model.
"""

from __future__ import annotations

import json
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import new_id, now_iso
from app.core.errors import ApiError
from app.crm import fields as cf
from app.crm.rates import RateFetcher, RateUnavailable
from app.db.models import CrmCase, CrmCaseEvent, CrmClient, CrmFxRate, CrmManager, CrmPayment
from app.memory.crypto import MemoryCipher
from app.memory.service import MemoryService
from app.services import audit
from app.services.settings import get_user

ACTOR = "owner"  # CRM-1/2: only the owner works in the CRM (managers sign in from CRM-3)


def cipher_of(memory: MemoryService | None) -> MemoryCipher:
    if memory is None or memory.cipher is None:
        raise ApiError(
            503,
            "memory_locked",
            "CRM data is unavailable: the memory is locked. Restore the key from a backup.",
            {"reason": memory.lock_reason if memory else "unavailable"},
        )
    return memory.cipher


async def today(db: AsyncSession) -> date:
    """The owner's date (Asia/Tashkent by default): due dates and debts follow the owner's day."""
    user = await get_user(db)
    return datetime.now(ZoneInfo(user.timezone)).date()


def _day(field: str, value: str | None) -> date:
    try:
        return date.fromisoformat(value or "")
    except ValueError:
        raise ApiError(422, "validation_error", "Enter a date as YYYY-MM-DD", {"field": field}) from None


async def past_day(db: AsyncSession, field: str, value: str | None) -> str:
    """A date that is not in the future: the CBU answers a future day with its latest rate."""
    day = _day(field, value)
    if day > await today(db):
        raise ApiError(422, "crm_date_in_future", "This date is in the future", {"field": field})
    return day.isoformat()


async def reject(db: AsyncSession, field: str, reason: str) -> None:
    """A refused value: the field and the kind of value go to the Journal, never the text."""
    await audit.append(db, "crm.rejected", decision="deny", data={"field": field, "reason": reason})
    await db.commit()
    raise ApiError(422, "crm_rejected", "This cannot be kept in the CRM", {"field": field, "reason": reason})


async def _clean(
    db: AsyncSession, field: str, value: str | None, limit: int, *, required: bool = False
) -> str | None:
    text = cf.check_text(field, value, limit, required=required)
    reason = cf.forbidden(text)
    if reason:
        await reject(db, field, reason)
    return text


# ------------------------------------------------------------------ managers


async def managers(db: AsyncSession) -> list[CrmManager]:
    return list((await db.scalars(select(CrmManager).order_by(CrmManager.created_at))).all())


def manager_out(row: CrmManager) -> dict[str, Any]:
    return {"id": row.id, "name": row.name, "active": bool(row.active)}


async def add_manager(db: AsyncSession, name: str) -> CrmManager:
    clean = await _clean(db, "name", name, cf.SHORT_LIMIT, required=True)
    row = CrmManager(id=new_id(), name=clean or "", active=1, created_at=now_iso())
    db.add(row)
    await audit.append(db, "crm.manager.created", target=row.id)
    return row


async def update_manager(
    db: AsyncSession, manager_id: str, name: str | None, active: bool | None
) -> CrmManager:
    row = await db.get(CrmManager, manager_id)
    if row is None:
        raise ApiError(404, "not_found", "Manager not found")
    if name is not None:
        row.name = await _clean(db, "name", name, cf.SHORT_LIMIT, required=True) or row.name
    if active is not None:
        row.active = int(active)
    await audit.append(db, "crm.manager.updated", target=row.id, data={"active": bool(row.active)})
    return row


async def _manager(db: AsyncSession, manager_id: str | None) -> str | None:
    if not manager_id:
        return None
    if await db.get(CrmManager, manager_id) is None:
        raise ApiError(422, "validation_error", "Unknown manager", {"field": "manager_id"})
    return manager_id


# ------------------------------------------------------------------ clients


def client_out(cipher: MemoryCipher, row: CrmClient, cases: int | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": row.id,
        "name": cipher.decrypt_text(row.name_enc, row.id),
        "phone": cf.format_phone(cipher.decrypt_text(row.phone_enc, row.id) or ""),
        "country": row.country,
        "language": row.language,
        "source": row.source,
        "note": cipher.decrypt_text(row.note_enc, row.id),
        "archived": bool(row.archived),
        "created_at": row.created_at,
    }
    if cases is not None:
        out["cases"] = cases
    return out


async def find_by_phone(db: AsyncSession, cipher: MemoryCipher, phone: str) -> CrmClient | None:
    token = cipher.lookup_token("phone", cf.normalize_phone(phone))
    return await db.scalar(select(CrmClient).where(CrmClient.phone_hmac == token))


async def case_count(db: AsyncSession, client_id: str) -> int:
    return len((await db.scalars(select(CrmCase.id).where(CrmCase.client_id == client_id))).all())


async def _client_fields(db: AsyncSession, data: dict[str, Any], partial: bool) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if not partial or "name" in data:
        out["name"] = await _clean(db, "name", data.get("name"), cf.NAME_LIMIT, required=True)
    if not partial or "country" in data:
        out["country"] = cf.check_text("country", data.get("country"), cf.SHORT_LIMIT, required=True)
    if not partial or "language" in data:
        out["language"] = cf.one_of("language", data.get("language"), cf.LANGUAGES)
    if not partial or "source" in data:
        out["source"] = cf.one_of("source", data.get("source"), cf.SOURCES)
    if "note" in data:
        out["note"] = await _clean(db, "note", data.get("note"), cf.NOTE_LIMIT)
    return out


async def create_client(db: AsyncSession, cipher: MemoryCipher, data: dict[str, Any]) -> CrmClient:
    phone = cf.normalize_phone(str(data.get("phone") or ""))
    values = await _client_fields(db, data, partial=False)
    existing = await find_by_phone(db, cipher, phone)
    if existing is not None:
        raise ApiError(
            409, "crm_duplicate_phone", "A client with this phone already exists", {"client_id": existing.id}
        )
    row_id = new_id()
    stamp = now_iso()
    row = CrmClient(
        id=row_id,
        name_enc=cipher.encrypt_text(values["name"], row_id) or "",
        phone_enc=cipher.encrypt_text(phone, row_id) or "",
        phone_hmac=cipher.lookup_token("phone", phone),
        country=values["country"],
        language=values["language"],
        source=values["source"],
        note_enc=cipher.encrypt_text(values.get("note"), row_id),
        archived=0,
        created_at=stamp,
        updated_at=stamp,
    )
    db.add(row)
    try:
        await db.flush()
    except IntegrityError:  # the unique phone index: a duplicate written at the same moment
        await db.rollback()
        raise ApiError(409, "crm_duplicate_phone", "A client with this phone already exists", {}) from None
    await audit.append(db, "crm.client.created", target=row.id, data={"source": row.source})
    return row


async def get_client(db: AsyncSession, client_id: str) -> CrmClient:
    row = await db.get(CrmClient, client_id)
    if row is None:
        raise ApiError(404, "not_found", "Client not found")
    return row


async def update_client(
    db: AsyncSession, cipher: MemoryCipher, client_id: str, data: dict[str, Any]
) -> CrmClient:
    row = await get_client(db, client_id)
    values = await _client_fields(db, data, partial=True)
    changed: list[str] = []
    if "phone" in data:
        phone = cf.normalize_phone(str(data.get("phone") or ""))
        token = cipher.lookup_token("phone", phone)
        if token != row.phone_hmac:
            other = await db.scalar(select(CrmClient).where(CrmClient.phone_hmac == token))
            if other is not None:
                raise ApiError(
                    409,
                    "crm_duplicate_phone",
                    "A client with this phone already exists",
                    {"client_id": other.id},
                )
            row.phone_enc = cipher.encrypt_text(phone, row.id) or ""
            row.phone_hmac = token
            changed.append("phone")
    if "name" in values:
        row.name_enc = cipher.encrypt_text(values["name"], row.id) or ""
        changed.append("name")
    if "note" in values:
        row.note_enc = cipher.encrypt_text(values["note"], row.id)
        changed.append("note")
    for key in ("country", "language", "source"):
        if key in values and getattr(row, key) != values[key]:
            setattr(row, key, values[key])
            changed.append(key)
    row.updated_at = now_iso()
    await audit.append(db, "crm.client.updated", target=row.id, data={"fields": changed})
    return row


async def set_archived(db: AsyncSession, client_id: str, archived: bool) -> CrmClient:
    row = await get_client(db, client_id)
    row.archived = int(archived)
    row.updated_at = now_iso()
    await audit.append(db, "crm.client.archived" if archived else "crm.client.restored", target=row.id)
    return row


def _matches(text: str, client: dict[str, Any]) -> bool:
    needle = text.strip().lower()
    if not needle:
        return True
    digits = "".join(ch for ch in needle if ch.isdigit())
    if len(digits) >= 3 and digits in "".join(ch for ch in client["phone"] if ch.isdigit()):
        return True
    return needle in (client["name"] or "").lower()


async def list_clients(
    db: AsyncSession, cipher: MemoryCipher, q: str = "", archived: bool = False
) -> list[dict[str, Any]]:
    rows = (await db.scalars(select(CrmClient).where(CrmClient.archived == int(archived)))).all()
    counts: dict[str, int] = {}
    for client_id in (await db.scalars(select(CrmCase.client_id))).all():
        counts[client_id] = counts.get(client_id, 0) + 1
    out = [client_out(cipher, row, counts.get(row.id, 0)) for row in rows]
    out = [c for c in out if _matches(q, c)]
    return sorted(out, key=lambda c: (c["name"] or "").lower())


# ------------------------------------------------------------------ cases


async def _event(db: AsyncSession, case: CrmCase, kind: str, **kw: Any) -> None:
    data = kw.pop("data", None)
    db.add(
        CrmCaseEvent(
            case_id=case.id,
            ts=now_iso(),
            actor=ACTOR,
            kind=kind,
            data_json=json.dumps(data, ensure_ascii=False) if data else None,
            **kw,
        )
    )


async def _case_fields(db: AsyncSession, data: dict[str, Any], partial: bool) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if not partial or "brand" in data:
        out["brand"] = cf.one_of("brand", data.get("brand"), cf.BRANDS)
    if not partial or "direction" in data:
        out["direction"] = cf.one_of("direction", data.get("direction"), cf.DIRECTIONS)
    if not partial or "visa_country" in data:
        out["visa_country"] = cf.check_text(
            "visa_country", data.get("visa_country"), cf.SHORT_LIMIT, required=True
        )
    if not partial or "visa_type" in data:
        out["visa_type"] = await _clean(db, "visa_type", data.get("visa_type"), cf.SHORT_LIMIT, required=True)
    if "manager_id" in data:
        out["manager_id"] = await _manager(db, data.get("manager_id"))
    if "price_minor" in data or "price_currency" in data:
        price, currency = data.get("price_minor"), data.get("price_currency")
        if price in (None, "") and not currency:
            out["price_minor"], out["price_currency"] = None, None
        else:
            if not isinstance(price, int) or price <= 0:
                raise ApiError(
                    422, "validation_error", "The price must be above zero", {"field": "price_minor"}
                )
            out["price_minor"] = price
            out["price_currency"] = cf.one_of("price_currency", currency, cf.CURRENCIES)
    if "note" in data:
        out["note"] = await _clean(db, "note", data.get("note"), cf.NOTE_LIMIT)
    return out


async def create_case(
    db: AsyncSession, cipher: MemoryCipher, client_id: str, data: dict[str, Any]
) -> CrmCase:
    await get_client(db, client_id)
    values = await _case_fields(db, data, partial=False)
    row_id = new_id()
    stamp = now_iso()
    note = values.pop("note", None)
    row = CrmCase(
        id=row_id,
        client_id=client_id,
        stage=1,
        note_enc=cipher.encrypt_text(note, row_id),
        created_at=stamp,
        updated_at=stamp,
        **values,
    )
    db.add(row)
    await _event(db, row, "created", to_stage=1)
    await audit.append(
        db, "crm.case.created", target=row.id, data={"brand": row.brand, "direction": row.direction}
    )
    return row


async def get_case(db: AsyncSession, case_id: str) -> CrmCase:
    row = await db.get(CrmCase, case_id)
    if row is None:
        raise ApiError(404, "not_found", "Case not found")
    return row


def _open(case: CrmCase) -> None:
    if case.closed_at:
        raise ApiError(409, "crm_case_closed", "The case is closed; reopen it first")


async def update_case(db: AsyncSession, cipher: MemoryCipher, case_id: str, data: dict[str, Any]) -> CrmCase:
    row = await get_case(db, case_id)
    values = await _case_fields(db, data, partial=True)
    changed: list[str] = []
    if "note" in values:
        row.note_enc = cipher.encrypt_text(values.pop("note"), row.id)
        changed.append("note")
    for key, value in values.items():
        if getattr(row, key) != value:
            setattr(row, key, value)
            changed.append(key)
    row.updated_at = now_iso()
    await audit.append(db, "crm.case.updated", target=row.id, data={"fields": changed})
    return row


async def set_stage(db: AsyncSession, case_id: str, stage: int, outcome: str | None) -> CrmCase:
    row = await get_case(db, case_id)
    _open(row)
    if stage not in cf.STAGES:
        raise ApiError(422, "validation_error", "Stage must be 1 to 9", {"field": "stage"})
    if outcome is not None:
        cf.one_of("outcome", outcome, cf.OUTCOMES)
    if stage >= 8:
        outcome = outcome or row.outcome
        if outcome is None:
            raise ApiError(
                422, "crm_outcome_required", "Choose the decision: visa or refusal", {"field": "outcome"}
            )
    else:
        outcome = None
    if stage == row.stage and outcome == row.outcome:
        return row
    before = row.stage
    row.stage, row.outcome = stage, outcome
    row.updated_at = now_iso()
    await _event(
        db, row, "stage", from_stage=before, to_stage=stage, data={"outcome": outcome} if outcome else None
    )
    await audit.append(
        db,
        "crm.case.stage",
        target=row.id,
        data={"from": before, "to": stage, **({"outcome": outcome} if outcome else {})},
    )
    return row


async def close_case(
    db: AsyncSession, cipher: MemoryCipher, case_id: str, reason: str, comment: str | None
) -> CrmCase:
    row = await get_case(db, case_id)
    _open(row)
    cf.one_of("reason", reason, cf.CLOSE_REASONS)
    text = await _clean(db, "comment", comment, cf.COMMENT_LIMIT, required=reason == "other")
    stamp = now_iso()
    row.closed_at, row.close_reason, row.closed_stage = stamp, reason, row.stage
    row.close_comment_enc = cipher.encrypt_text(text, row.id)
    row.updated_at = stamp
    await _event(db, row, "closed", from_stage=row.stage, data={"reason": reason})
    await audit.append(db, "crm.case.closed", target=row.id, data={"reason": reason, "stage": row.stage})
    return row


async def reopen_case(db: AsyncSession, case_id: str) -> CrmCase:
    row = await get_case(db, case_id)
    if not row.closed_at:
        return row
    row.closed_at = row.close_reason = row.close_comment_enc = None
    row.closed_stage = None
    row.updated_at = now_iso()
    await _event(db, row, "reopened", to_stage=row.stage)
    await audit.append(db, "crm.case.reopened", target=row.id)
    return row


# ------------------------------------------------------------------ payments and rates


def payment_out(row: CrmPayment) -> dict[str, Any]:
    return {
        "id": row.id,
        "case_id": row.case_id,
        "kind": row.kind,
        "label": row.label,
        "amount_minor": row.amount_minor,
        "currency": row.currency,
        "due_date": row.due_date,
        "status": row.status,
        "received_date": row.received_date,
        "usd_rate": row.usd_rate,
        "rate_source": row.rate_source,
        "rate_date": row.rate_date,
        "usd_minor": row.usd_minor,
    }


async def _payment_fields(db: AsyncSession, data: dict[str, Any], partial: bool) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if not partial or "kind" in data:
        out["kind"] = cf.one_of("kind", data.get("kind"), cf.PAYMENT_KINDS)
    if not partial or "label" in data:
        out["label"] = await _clean(db, "label", data.get("label"), cf.SHORT_LIMIT, required=True)
    if not partial or "amount_minor" in data:
        amount = data.get("amount_minor")
        if not isinstance(amount, int) or amount <= 0:
            raise ApiError(
                422, "validation_error", "The amount must be above zero", {"field": "amount_minor"}
            )
        out["amount_minor"] = amount
    if not partial or "currency" in data:
        out["currency"] = cf.one_of("currency", data.get("currency"), cf.CURRENCIES)
    if not partial or "due_date" in data:
        out["due_date"] = _day("due_date", data.get("due_date")).isoformat()
    return out


async def add_payment(db: AsyncSession, case_id: str, data: dict[str, Any]) -> CrmPayment:
    case = await get_case(db, case_id)
    values = await _payment_fields(db, data, partial=False)
    stamp = now_iso()
    row = CrmPayment(
        id=new_id(), case_id=case.id, status="expected", created_at=stamp, updated_at=stamp, **values
    )
    db.add(row)
    await _event(db, case, "payment_added", data=_payment_note(row))
    await audit.append(
        db,
        "crm.payment.created",
        target=case.id,
        data={
            "payment": row.id,
            "kind": row.kind,
            "amount_minor": row.amount_minor,
            "currency": row.currency,
        },
    )
    return row


async def get_payment(db: AsyncSession, payment_id: str) -> CrmPayment:
    row = await db.get(CrmPayment, payment_id)
    if row is None:
        raise ApiError(404, "not_found", "Payment not found")
    return row


async def update_payment(db: AsyncSession, payment_id: str, data: dict[str, Any]) -> CrmPayment:
    row = await get_payment(db, payment_id)
    if row.status != "expected":
        raise ApiError(409, "crm_payment_received", "A received payment is not edited; undo «received» first")
    values = await _payment_fields(db, data, partial=True)
    changed = sorted(k for k, v in values.items() if getattr(row, k) != v)
    if not changed:
        return row
    before = _payment_note(row)
    for key in changed:
        setattr(row, key, values[key])
    row.updated_at = now_iso()
    note = {**_payment_note(row), "before": before, "fields": changed}
    await _event(db, await get_case(db, row.case_id), "payment_updated", data=note)
    await audit.append(db, "crm.payment.updated", target=row.case_id, data={"payment": row.id, **note})
    return row


async def delete_payment(db: AsyncSession, payment_id: str) -> str:
    """Only a payment not yet received is deleted (one entered by mistake); its trace stays in the
    case history and the Journal (kind, amount, currency — no client data)."""
    row = await get_payment(db, payment_id)
    if row.status != "expected":
        raise ApiError(
            409, "crm_payment_received", "A received payment is not deleted; undo «received» first"
        )
    case = await get_case(db, row.case_id)
    note = _payment_note(row)
    await db.delete(row)
    await _event(db, case, "payment_deleted", data=note)
    await audit.append(db, "crm.payment.deleted", target=case.id, data={"payment": row.id, **note})
    return case.id


def _payment_note(row: CrmPayment) -> dict[str, Any]:
    """What the history and the Journal say about a payment: never a name or a phone."""
    return {
        "kind": row.kind,
        "amount_minor": row.amount_minor,
        "currency": row.currency,
        "due_date": row.due_date,
    }


async def rate_for(db: AsyncSession, fetcher: RateFetcher, day: str, currency: str = "USD") -> CrmFxRate:
    """The CBU rate in force on ``day``: from the rates already fetched, else from cbu.uz.
    Raises 409 ``crm_rate_unavailable`` — the owner enters the rate; no other day's rate is used."""
    cached = await db.get(CrmFxRate, (day, currency))
    if cached is not None:
        return cached
    try:
        found = await fetcher(currency, day)
    except RateUnavailable:
        raise ApiError(
            409,
            "crm_rate_unavailable",
            "The Central Bank rate could not be got; enter it by hand",
            {"date": day},
        ) from None
    row = CrmFxRate(
        date=day, currency=currency, rate=str(found.rate), set_date=found.set_date, fetched_at=now_iso()
    )
    db.add(row)
    return row


async def receive(
    db: AsyncSession, fetcher: RateFetcher, payment_id: str, received_date: str, manual_rate: str | None
) -> CrmPayment:
    row = await get_payment(db, payment_id)
    if row.status == "received":
        raise ApiError(409, "crm_payment_received", "The payment is already received")
    day = date.fromisoformat(await past_day(db, "received_date", received_date))
    rate: Decimal | None = None
    if row.currency == "UZS":
        if manual_rate not in (None, ""):
            rate = cf.parse_rate(str(manual_rate))
            row.rate_source, row.rate_date = "manual", day.isoformat()
        else:
            found = await rate_for(db, fetcher, day.isoformat())
            rate = Decimal(found.rate)
            row.rate_source, row.rate_date = "cbu", found.set_date
        row.usd_rate = str(rate)
    row.usd_minor = cf.usd_minor(row.amount_minor, row.currency, rate)
    row.status, row.received_date = "received", day.isoformat()
    row.updated_at = now_iso()
    case = await get_case(db, row.case_id)
    await _event(db, case, "payment", data={"payment": row.id, "kind": row.kind})
    await audit.append(
        db,
        "crm.payment.received",
        target=row.case_id,
        data={
            "payment": row.id,
            "kind": row.kind,
            "amount_minor": row.amount_minor,
            "currency": row.currency,
            **({"rate": row.usd_rate, "rate_source": row.rate_source} if rate is not None else {}),
        },
    )
    if row.rate_source == "manual":
        await audit.append(
            db, "crm.rate.manual", target=row.case_id, data={"date": day.isoformat(), "rate": row.usd_rate}
        )
    return row


async def unreceive(db: AsyncSession, payment_id: str) -> CrmPayment:
    row = await get_payment(db, payment_id)
    if row.status != "received":
        return row
    row.status = "expected"
    row.received_date = row.usd_rate = row.rate_source = row.rate_date = None
    row.usd_minor = None
    row.updated_at = now_iso()
    await _event(db, await get_case(db, row.case_id), "payment_unreceived", data=_payment_note(row))
    await audit.append(
        db, "crm.payment.unreceived", target=row.case_id, data={"payment": row.id, "kind": row.kind}
    )
    return row


# ------------------------------------------------------------------ views


def totals(case: CrmCase, payments: list[CrmPayment]) -> dict[str, Any]:
    service = [p for p in payments if p.kind == "service"]
    consular = [p for p in payments if p.kind == "consular_fee"]

    def by_currency(rows: list[CrmPayment]) -> dict[str, int]:
        out: dict[str, int] = {}
        for p in rows:
            out[p.currency] = out.get(p.currency, 0) + p.amount_minor
        return out

    received = [p for p in service if p.status == "received"]
    received_usd = sum(p.usd_minor or 0 for p in received)
    balance: int | None = None
    mixed = False
    if case.price_minor is not None:
        if case.price_currency == "USD":
            balance = case.price_minor - received_usd
        else:
            balance = case.price_minor - sum(p.amount_minor for p in received if p.currency == "UZS")
            mixed = any(p.currency != "UZS" for p in received)
    return {
        "price_minor": case.price_minor,
        "price_currency": case.price_currency,
        "received": by_currency(received),
        "received_usd_minor": received_usd,
        "expected": by_currency([p for p in service if p.status == "expected"]),
        "balance_minor": balance,
        "balance_mixed": mixed,
        "consular_expected": by_currency([p for p in consular if p.status == "expected"]),
        "consular_received": by_currency([p for p in consular if p.status == "received"]),
    }


async def case_out(
    db: AsyncSession,
    cipher: MemoryCipher,
    row: CrmCase,
    *,
    client: CrmClient | None = None,
    managers_by_id: dict[str, CrmManager] | None = None,
    full: bool = False,
    secret: bool = False,
) -> dict[str, Any]:
    """One case. ``secret`` (CRM-2: Personal workspace only) adds the university commissions and the
    student's total; elsewhere they and their history lines are not in the answer at all."""
    from app.crm import docs as crm_docs  # CRM-2 modules build on this one
    from app.crm import study

    client = client or await get_client(db, row.client_id)
    if managers_by_id is None:
        managers_by_id = {m.id: m for m in await managers(db)}
    payments = list(
        (
            await db.scalars(
                select(CrmPayment)
                .where(CrmPayment.case_id == row.id)
                .order_by(CrmPayment.due_date, CrmPayment.created_at)
            )
        ).all()
    )
    manager = managers_by_id.get(row.manager_id or "")
    out: dict[str, Any] = {
        "id": row.id,
        "client_id": row.client_id,
        "client_name": cipher.decrypt_text(client.name_enc, client.id),
        "client_phone": cf.format_phone(cipher.decrypt_text(client.phone_enc, client.id) or ""),
        "brand": row.brand,
        "direction": row.direction,
        "visa_country": row.visa_country,
        "visa_type": row.visa_type,
        "manager_id": row.manager_id,
        "manager_name": manager.name if manager else None,
        "stage": row.stage,
        "outcome": row.outcome,
        "closed": bool(row.closed_at),
        "closed_at": row.closed_at,
        "close_reason": row.close_reason,
        "closed_stage": row.closed_stage,
        "created_at": row.created_at,
        "updated_at": row.updated_at,
        "totals": totals(row, payments),
        "lead_status_id": row.lead_status_id,
        "call_date": row.call_date,
    }
    day = await today(db)
    case_docs = await crm_docs.case_docs(db, row.id)
    out["docs_summary"] = crm_docs.summary(case_docs, day)
    if full:
        out["note"] = cipher.decrypt_text(row.note_enc, row.id)
        out["close_comment"] = cipher.decrypt_text(row.close_comment_enc, row.id)
        out["client"] = client_out(cipher, client)
        out["payments"] = [payment_out(p) for p in payments]
        events = (
            await db.scalars(
                select(CrmCaseEvent).where(CrmCaseEvent.case_id == row.id).order_by(CrmCaseEvent.id)
            )
        ).all()
        out["events"] = [
            {
                "ts": e.ts,
                "actor": e.actor,
                "kind": e.kind,
                "from_stage": e.from_stage,
                "to_stage": e.to_stage,
                "data": json.loads(e.data_json) if e.data_json else None,
            }
            for e in events
            if secret or not e.kind.startswith("commission")
        ]
        out["docs"] = [crm_docs.doc_out(cipher, d, day) for d in case_docs]
        out["doc_template_id"] = row.doc_template_id
        out["doc_suggestion"] = None if case_docs else await crm_docs.suggest(db, row)
        out["secret"] = secret
        if secret:
            rows = await study.commissions_of(db, row.id)
            names = {u.id: u for u in await study.universities(db)} | {
                u.id: u for u in await study.universities(db, archived=True)
            }
            out["commissions"] = [
                study.commission_out(cipher, c, names.get(c.university_id), day) for c in rows
            ]
            out["student_total"] = study.student_total(out["totals"], rows)
    return out


async def list_cases(
    db: AsyncSession,
    cipher: MemoryCipher,
    *,
    brand: str | None = None,
    manager_id: str | None = None,
    stage: int | None = None,
    closed: bool = False,
    q: str = "",
    lead_status_id: int | None = None,
) -> list[dict[str, Any]]:
    query = select(CrmCase).where(CrmCase.closed_at.is_not(None) if closed else CrmCase.closed_at.is_(None))
    if lead_status_id:
        query = query.where(CrmCase.lead_status_id == lead_status_id)
    if brand:
        query = query.where(CrmCase.brand == brand)
    if manager_id:
        query = query.where(CrmCase.manager_id == manager_id)
    if stage:
        query = query.where(CrmCase.stage == stage)
    rows = (await db.scalars(query.order_by(CrmCase.updated_at.desc()))).all()
    clients = {c.id: c for c in (await db.scalars(select(CrmClient))).all()}
    by_id = {m.id: m for m in await managers(db)}
    out = [
        await case_out(db, cipher, row, client=clients[row.client_id], managers_by_id=by_id) for row in rows
    ]
    if q.strip():
        out = [c for c in out if _matches(q, {"name": c["client_name"], "phone": c["client_phone"]})]
    return out


async def list_cases_of_client(
    db: AsyncSession, cipher: MemoryCipher, client: CrmClient
) -> list[dict[str, Any]]:
    rows = (
        await db.scalars(
            select(CrmCase).where(CrmCase.client_id == client.id).order_by(CrmCase.created_at.desc())
        )
    ).all()
    by_id = {m.id: m for m in await managers(db)}
    return [await case_out(db, cipher, row, client=client, managers_by_id=by_id) for row in rows]


async def debts(db: AsyncSession, cipher: MemoryCipher) -> dict[str, Any]:
    """D-74 (5): overdue service payments are debts; service payments not yet due are «Ожидается
    оплата»; consular fees apart. Only open cases; a payment becomes a debt the day after its due date."""
    day = await today(db)
    rows = (
        await db.execute(
            select(CrmPayment, CrmCase)
            .join(CrmCase, CrmCase.id == CrmPayment.case_id)
            .where(CrmCase.closed_at.is_(None))
            .order_by(CrmPayment.due_date)
        )
    ).all()
    by_case: dict[str, list[CrmPayment]] = {}
    for payment, case in rows:
        by_case.setdefault(case.id, []).append(payment)
    # Owner 2026-12-24: no debt where the case is already paid in full (balance 0 or overpaid).
    paid = set()
    for _, case in rows:
        balance = totals(case, by_case[case.id])["balance_minor"]
        if balance is not None and balance <= 0:
            paid.add(case.id)
    clients = {c.id: c for c in (await db.scalars(select(CrmClient))).all()}
    overdue: list[dict[str, Any]] = []
    upcoming: list[dict[str, Any]] = []
    consular: list[dict[str, Any]] = []
    for payment, case in rows:
        if payment.status != "expected" or (payment.kind == "service" and case.id in paid):
            continue
        client = clients[case.client_id]
        item = {
            **payment_out(payment),
            "client_id": client.id,
            "client_name": cipher.decrypt_text(client.name_enc, client.id),
            "brand": case.brand,
            "visa_country": case.visa_country,
            "stage": case.stage,
            "days_overdue": max(0, (day - date.fromisoformat(payment.due_date)).days),
        }
        if payment.kind == "consular_fee":
            consular.append(item)
        elif date.fromisoformat(payment.due_date) < day:
            overdue.append(item)
        else:
            upcoming.append(item)
    return {"today": day.isoformat(), "overdue": overdue, "upcoming": upcoming, "consular": consular}
