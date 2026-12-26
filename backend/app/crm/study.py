"""CRM-2 «Учёба за рубежом» (D-68): universities and their commissions — two incomes per student.

The student's payment is the case's ordinary service payments (CRM-1). The university's commission is
kept apart: percent of the tuition or a fixed sum, the expected amount, the payout date, its status and
the partner platform's share. A received commission gets the CBU rate of its day (EUR/CAD/GBP through
UZS at the same day's rates) and its USD value is fixed once. Toward the $1M goal goes only what stays
with DREAMS: the commission received minus the partner's share (decision 7).

Owner only, and only in the Personal workspace: the API refuses these addresses elsewhere and the case
never carries them there. The Journal has ids and statuses — no university, percent or sum (decision 9).
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import new_id, now_iso
from app.core.errors import ApiError
from app.crm import fields as cf
from app.crm import service as crm
from app.crm.rates import RateFetcher
from app.db.models import CrmCase, CrmCommission, CrmUniversity
from app.memory.crypto import MemoryCipher
from app.services import audit

# ------------------------------------------------------------------ universities


def university_out(cipher: MemoryCipher, row: CrmUniversity) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "country": row.country,
        "kind": row.kind,
        "percent_bp": row.percent_bp,
        "fixed_minor": row.fixed_minor,
        "currency": row.currency,
        "note": cipher.decrypt_text(row.note_enc, row.id),
        "archived": bool(row.archived),
    }


async def universities(db: AsyncSession, archived: bool = False) -> list[CrmUniversity]:
    query = select(CrmUniversity).where(CrmUniversity.archived == int(archived))
    return sorted((await db.scalars(query)).all(), key=lambda u: u.name.lower())


async def _terms(data: dict[str, Any], row: CrmUniversity | None = None) -> dict[str, Any]:
    kind = cf.one_of("kind", data.get("kind", row.kind if row else None), cf.SHARE_KINDS)
    if kind == "percent":
        value = data.get("percent", None)
        bp = cf.parse_percent("percent", value) if value is not None else (row.percent_bp if row else None)
        if bp is None:
            raise ApiError(422, "crm_required", "Enter the percent", {"field": "percent"})
        return {"kind": kind, "percent_bp": bp, "fixed_minor": None, "currency": None}
    fixed = data.get("fixed_minor", row.fixed_minor if row else None)
    currency = data.get("currency", row.currency if row else None)
    return {
        "kind": kind,
        "percent_bp": None,
        "fixed_minor": cf.positive("fixed_minor", fixed),
        "currency": cf.one_of("currency", currency, cf.COMMISSION_CURRENCIES),
    }


async def add_university(db: AsyncSession, cipher: MemoryCipher, data: dict[str, Any]) -> CrmUniversity:
    name = await crm._clean(db, "name", data.get("name"), cf.TITLE_LIMIT, required=True)
    country = cf.check_text("country", data.get("country"), cf.SHORT_LIMIT, required=True)
    terms = await _terms(data)
    note = await crm._clean(db, "note", data.get("note"), cf.COMMENT_LIMIT)
    stamp = now_iso()
    row_id = new_id()
    row = CrmUniversity(
        id=row_id,
        name=name or "",
        country=country or "",
        note_enc=cipher.encrypt_text(note, row_id),
        created_at=stamp,
        updated_at=stamp,
        **terms,
    )
    db.add(row)
    await audit.append(db, "crm.university.created", target=row.id)
    return row


async def get_university(db: AsyncSession, university_id: str) -> CrmUniversity:
    row = await db.get(CrmUniversity, university_id)
    if row is None:
        raise ApiError(404, "not_found", "University not found")
    return row


async def update_university(
    db: AsyncSession, cipher: MemoryCipher, university_id: str, data: dict[str, Any]
) -> CrmUniversity:
    row = await get_university(db, university_id)
    if "name" in data:
        row.name = await crm._clean(db, "name", data.get("name"), cf.TITLE_LIMIT, required=True) or row.name
    if "country" in data:
        row.country = (
            cf.check_text("country", data.get("country"), cf.SHORT_LIMIT, required=True) or row.country
        )
    if any(k in data for k in ("kind", "percent", "fixed_minor", "currency")):
        for key, value in (await _terms(data, row)).items():
            setattr(row, key, value)
    if "note" in data:
        row.note_enc = cipher.encrypt_text(
            await crm._clean(db, "note", data.get("note"), cf.COMMENT_LIMIT), row.id
        )
    if "archived" in data:
        row.archived = int(bool(data["archived"]))
    row.updated_at = now_iso()
    await audit.append(db, "crm.university.updated", target=row.id, data={"archived": bool(row.archived)})
    return row


# ------------------------------------------------------------------ commissions


def partner_minor(row: CrmCommission, base_minor: int) -> int:
    """The partner platform's share of ``base_minor`` (in the commission's currency)."""
    if not row.partner_kind or not row.partner_value:
        return 0
    if row.partner_kind == "percent":
        return cf.percent_of(base_minor, row.partner_value)
    return min(row.partner_value, base_minor)


def net_usd(row: CrmCommission) -> int | None:
    """What stays with DREAMS of a received commission, in USD cents (fixed with the commission)."""
    if row.status != "received" or row.usd_minor is None or not row.received_minor:
        return None
    share = partner_minor(row, row.received_minor)
    return row.usd_minor - round(row.usd_minor * share / row.received_minor)


def commission_out(
    cipher: MemoryCipher, row: CrmCommission, university: CrmUniversity | None, today: date
) -> dict[str, Any]:
    base = row.received_minor if row.status == "received" and row.received_minor else row.amount_minor
    return {
        "id": row.id,
        "case_id": row.case_id,
        "university_id": row.university_id,
        "university_name": university.name if university else None,
        "kind": row.kind,
        "percent_bp": row.percent_bp,
        "tuition_minor": row.tuition_minor,
        "amount_minor": row.amount_minor,
        "currency": row.currency,
        "due_date": row.due_date,
        "overdue": row.status == "expected" and date.fromisoformat(row.due_date) < today,
        "status": row.status,
        "received_date": row.received_date,
        "received_minor": row.received_minor,
        "currency_rate": row.currency_rate,
        "usd_rate": row.usd_rate,
        "rate_source": row.rate_source,
        "rate_date": row.rate_date,
        "usd_minor": row.usd_minor,
        "partner_name": row.partner_name,
        "partner_kind": row.partner_kind,
        "partner_value": row.partner_value,
        "partner_minor": partner_minor(row, base),
        "net_minor": base - partner_minor(row, base),
        "net_usd_minor": net_usd(row),
        "note": cipher.decrypt_text(row.note_enc, row.id),
    }


async def commissions_of(db: AsyncSession, case_id: str) -> list[CrmCommission]:
    query = select(CrmCommission).where(CrmCommission.case_id == case_id)
    return list((await db.scalars(query.order_by(CrmCommission.due_date, CrmCommission.created_at))).all())


async def _commission_fields(
    db: AsyncSession, data: dict[str, Any], row: CrmCommission | None = None
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if row is None or "university_id" in data:
        out["university_id"] = (await get_university(db, str(data.get("university_id") or ""))).id
    kind = cf.one_of("kind", data.get("kind", row.kind if row else None), cf.SHARE_KINDS)
    currency = cf.one_of(
        "currency", data.get("currency", row.currency if row else None), cf.COMMISSION_CURRENCIES
    )
    out["kind"], out["currency"] = kind, currency
    if kind == "percent":
        bp = (
            cf.parse_percent("percent", data["percent"])
            if data.get("percent") is not None
            else (row.percent_bp if row else None)
        )
        if bp is None:
            raise ApiError(422, "crm_required", "Enter the percent", {"field": "percent"})
        tuition = cf.positive("tuition_minor", data.get("tuition_minor", row.tuition_minor if row else None))
        out["percent_bp"], out["tuition_minor"] = bp, tuition
        out["amount_minor"] = cf.positive("amount_minor", cf.percent_of(tuition, bp))  # decision 8
    else:
        out["percent_bp"] = out["tuition_minor"] = None
        out["amount_minor"] = cf.positive(
            "amount_minor", data.get("amount_minor", row.amount_minor if row else None)
        )
    if row is None or "due_date" in data:
        out["due_date"] = crm._day("due_date", data.get("due_date")).isoformat()
    if row is None or any(
        k in data for k in ("partner_name", "partner_kind", "partner_percent", "partner_minor")
    ):
        name = await crm._clean(db, "partner_name", data.get("partner_name"), cf.SHORT_LIMIT)
        share_kind = data.get("partner_kind") or None
        if share_kind is None:
            out["partner_name"] = name
            out["partner_kind"] = out["partner_value"] = None
        else:
            share_kind = cf.one_of("partner_kind", share_kind, cf.SHARE_KINDS)
            out["partner_name"], out["partner_kind"] = name, share_kind
            out["partner_value"] = (
                cf.parse_percent("partner_percent", data.get("partner_percent"))
                if share_kind == "percent"
                else cf.positive("partner_minor", data.get("partner_minor"))
            )
    return out


def _study(case: CrmCase) -> None:
    if case.direction != "study":
        raise ApiError(409, "crm_not_study", "University commissions are only for study abroad cases")


async def add_commission(
    db: AsyncSession, cipher: MemoryCipher, case_id: str, data: dict[str, Any]
) -> CrmCommission:
    case = await crm.get_case(db, case_id)
    _study(case)
    values = await _commission_fields(db, data)
    note = await crm._clean(db, "note", data.get("note"), cf.COMMENT_LIMIT)
    stamp = now_iso()
    row_id = new_id()
    row = CrmCommission(
        id=row_id,
        case_id=case.id,
        note_enc=cipher.encrypt_text(note, row_id),
        created_at=stamp,
        updated_at=stamp,
        **values,
    )
    db.add(row)
    await crm._event(db, case, "commission_added", data={"commission": row.id})
    await audit.append(
        db, "crm.commission.created", target=case.id, data={"commission": row.id, "status": row.status}
    )
    return row


async def get_commission(db: AsyncSession, commission_id: str) -> CrmCommission:
    row = await db.get(CrmCommission, commission_id)
    if row is None:
        raise ApiError(404, "not_found", "Commission not found")
    return row


async def update_commission(
    db: AsyncSession, cipher: MemoryCipher, commission_id: str, data: dict[str, Any]
) -> CrmCommission:
    row = await get_commission(db, commission_id)
    if row.status != "expected":
        raise ApiError(
            409, "crm_payment_received", "A received commission is not edited; undo «received» first"
        )
    for key, value in (await _commission_fields(db, data, row)).items():
        setattr(row, key, value)
    if "note" in data:
        row.note_enc = cipher.encrypt_text(
            await crm._clean(db, "note", data.get("note"), cf.COMMENT_LIMIT), row.id
        )
    row.updated_at = now_iso()
    case = await crm.get_case(db, row.case_id)
    await crm._event(db, case, "commission_updated", data={"commission": row.id})
    await audit.append(
        db, "crm.commission.updated", target=case.id, data={"commission": row.id, "status": row.status}
    )
    return row


async def delete_commission(db: AsyncSession, commission_id: str) -> str:
    row = await get_commission(db, commission_id)
    if row.status != "expected":
        raise ApiError(
            409, "crm_payment_received", "A received commission is not deleted; undo «received» first"
        )
    case = await crm.get_case(db, row.case_id)
    await db.delete(row)
    await crm._event(db, case, "commission_deleted", data={"commission": row.id})
    await audit.append(db, "crm.commission.deleted", target=case.id, data={"commission": row.id})
    return case.id


async def receive_commission(
    db: AsyncSession, fetcher: RateFetcher, commission_id: str, data: dict[str, Any]
) -> CrmCommission:
    """Received: the actual amount (default the expected one), the date, the CBU rates of that day.
    When a rate cannot be got the owner types it: the UZS rate of 1 USD for UZS, or the USD value of the
    commission itself for EUR/CAD/GBP. No other day's rate is ever used."""
    row = await get_commission(db, commission_id)
    if row.status == "received":
        raise ApiError(409, "crm_payment_received", "The commission is already received")
    day = (await crm.past_day(db, "received_date", data.get("received_date"))) or ""
    received = cf.positive("received_minor", data.get("received_minor") or row.amount_minor)
    manual_rate, manual_usd = data.get("rate"), data.get("usd_minor")
    row.currency_rate = row.usd_rate = None
    if row.currency == "USD":
        usd = received
        row.rate_source = row.rate_date = None
    elif manual_usd not in (None, "") and row.currency != "UZS":
        usd = cf.positive("usd_minor", manual_usd)
        row.rate_source, row.rate_date = "manual", day
    elif manual_rate not in (None, "") and row.currency == "UZS":
        rate = cf.parse_rate(str(manual_rate))
        row.usd_rate, row.rate_source, row.rate_date = str(rate), "manual", day
        usd = cf.to_usd(received, "UZS", None, rate)
    else:
        usd_row = await crm.rate_for(db, fetcher, day, "USD")
        usd_rate = Decimal(usd_row.rate)
        currency_rate: Decimal | None = None
        if row.currency != "UZS":
            currency_rate = Decimal((await crm.rate_for(db, fetcher, day, row.currency)).rate)
            row.currency_rate = str(currency_rate)
        row.usd_rate, row.rate_source, row.rate_date = str(usd_rate), "cbu", usd_row.set_date
        usd = cf.to_usd(received, row.currency, currency_rate, usd_rate)
    row.usd_minor, row.received_minor = usd, received
    row.status, row.received_date = "received", day
    row.updated_at = now_iso()
    case = await crm.get_case(db, row.case_id)
    await crm._event(db, case, "commission_received", data={"commission": row.id})
    await audit.append(
        db, "crm.commission.received", target=case.id, data={"commission": row.id, "status": row.status}
    )
    return row


async def unreceive_commission(db: AsyncSession, commission_id: str) -> CrmCommission:
    row = await get_commission(db, commission_id)
    if row.status != "received":
        return row
    row.status = "expected"
    row.received_date = row.received_minor = row.usd_minor = None
    row.currency_rate = row.usd_rate = row.rate_source = row.rate_date = None
    row.updated_at = now_iso()
    case = await crm.get_case(db, row.case_id)
    await crm._event(db, case, "commission_unreceived", data={"commission": row.id})
    await audit.append(db, "crm.commission.unreceived", target=case.id, data={"commission": row.id})
    return row


def student_total(case_totals: dict[str, Any], rows: list[CrmCommission]) -> dict[str, Any]:
    """Итог по студенту: оплата студента + комиссия вуза − доля партнёра, in USD where it is known."""
    received_net = sum(net_usd(r) or 0 for r in rows)
    expected: dict[str, int] = {}
    for r in rows:
        if r.status == "expected":
            expected[r.currency] = (
                expected.get(r.currency, 0) + r.amount_minor - partner_minor(r, r.amount_minor)
            )
    student = int(case_totals.get("received_usd_minor") or 0)
    return {
        "student_received_usd_minor": student,
        "student_expected": case_totals.get("expected") or {},
        "commission_received_net_usd_minor": received_net,
        "commission_expected_net": expected,
        "total_received_usd_minor": student + received_net,
    }
