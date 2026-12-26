"""CRM-2 «Деньги» (D-68): what DREAMS received in a month or a year, in USD at the CBU rate of each
payment's day (fixed when it was received), by brand and direction; university commissions apart,
net of the partner's share; consular fees never; expected money shown apart, never in the totals; the
progress toward the goal (1 000 000 USD from 01.01.2027 by default, decision 10) only from money
received. Owner only, Personal workspace only."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import ApiError
from app.crm import fields as cf
from app.crm import leads, study
from app.crm import service as crm
from app.db.models import CrmCase, CrmCommission, CrmPayment, CrmSetting, CrmUniversity
from app.services import audit

DEFAULTS = {"goal_minor": str(1_000_000 * 100), "goal_start": "2027-01-01"}


async def settings(db: AsyncSession) -> dict[str, Any]:
    stored = {row.key: row.value for row in (await db.scalars(select(CrmSetting))).all()}
    values = {**DEFAULTS, **stored}
    return {"goal_minor": int(values["goal_minor"]), "goal_start": values["goal_start"]}


async def update_settings(db: AsyncSession, data: dict[str, Any]) -> dict[str, Any]:
    if "goal_minor" in data:
        value = cf.positive("goal_minor", data.get("goal_minor"))
        await db.merge(CrmSetting(key="goal_minor", value=str(value)))
    if "goal_start" in data:
        try:
            start = date.fromisoformat(str(data.get("goal_start")))
        except ValueError:
            raise ApiError(
                422, "validation_error", "Enter a date as YYYY-MM-DD", {"field": "goal_start"}
            ) from None
        await db.merge(CrmSetting(key="goal_start", value=start.isoformat()))
    await audit.append(db, "crm.money.settings", data={"fields": sorted(k for k in data if k in DEFAULTS)})
    await db.flush()
    return await settings(db)


def _add(bucket: dict[str, int], key: str, value: int) -> None:
    bucket[key] = bucket.get(key, 0) + value


async def overview(db: AsyncSession, year: int, month: int | None) -> dict[str, Any]:
    cases = {c.id: c for c in (await db.scalars(select(CrmCase))).all()}
    payments = (await db.scalars(select(CrmPayment).where(CrmPayment.kind == "service"))).all()
    commissions = (await db.scalars(select(CrmCommission))).all()
    names = {u.id: u.name for u in (await db.scalars(select(CrmUniversity))).all()}
    today = await crm.today(db)
    goal = await settings(db)
    start = date.fromisoformat(goal["goal_start"])

    services_total = 0
    commissions_total = 0
    by_brand: dict[str, int] = {}
    by_direction: dict[str, int] = {}
    by_month: dict[int, int] = {m: 0 for m in range(1, 13)}
    missing_usd = 0
    progress = 0

    def count(day: date, case: CrmCase, usd: int, is_commission: bool) -> None:
        nonlocal services_total, commissions_total, progress
        if start <= day <= today:
            progress += usd
        if day.year == year:
            by_month[day.month] += usd
        if not leads.in_period(day, year, month):
            return
        if is_commission:
            commissions_total += usd
        else:
            services_total += usd
        _add(by_brand, case.brand, usd)
        _add(by_direction, case.direction, usd)

    for p in payments:
        if p.status != "received" or not p.received_date:
            continue
        case = cases.get(p.case_id)
        if case is None:
            continue
        if p.usd_minor is None:
            if leads.in_period(date.fromisoformat(p.received_date), year, month):
                missing_usd += 1
            continue
        count(date.fromisoformat(p.received_date), case, p.usd_minor, False)
    expected_commissions: list[dict[str, Any]] = []
    for c in commissions:
        case = cases.get(c.case_id)
        if case is None:
            continue
        if c.status == "received" and c.received_date:
            net = study.net_usd(c)
            if net is not None:
                count(date.fromisoformat(c.received_date), case, net, True)
        elif c.status == "expected":
            expected_commissions.append(
                {
                    "id": c.id,
                    "case_id": c.case_id,
                    "university_name": names.get(c.university_id),
                    "amount_minor": c.amount_minor - study.partner_minor(c, c.amount_minor),
                    "currency": c.currency,
                    "due_date": c.due_date,
                    "overdue": date.fromisoformat(c.due_date) < today,
                }
            )
    expected_services: dict[str, int] = {}
    for p in payments:
        case = cases.get(p.case_id)
        if p.status == "expected" and case is not None and not case.closed_at:
            _add(expected_services, p.currency, p.amount_minor)
    return {
        "year": year,
        "month": month,
        "today": today.isoformat(),
        "received_usd_minor": services_total + commissions_total,
        "services_usd_minor": services_total,
        "commissions_net_usd_minor": commissions_total,
        "by_brand": by_brand,
        "by_direction": by_direction,
        "by_month": [{"month": m, "usd_minor": v} for m, v in by_month.items()],
        "missing_usd": missing_usd,
        "expected_services": expected_services,
        "expected_commissions": sorted(expected_commissions, key=lambda e: e["due_date"]),
        "goal": {**goal, "received_usd_minor": progress},
    }
