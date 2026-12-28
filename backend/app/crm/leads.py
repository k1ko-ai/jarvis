"""CRM-2: lead statuses — the outcome of the last call before the consultation, apart from the 9
stages — and the report «Где теряем лиды».

The owner edits the list (name, Russian hint, colour, group, order); a status is archived, never
deleted, and is kept by its number, so renaming changes neither the history nor the reports. A lead
belongs to the month of its last «Gaplashilgan sana»; a lead without a call, to the month its case was
created (decision 18) — the same rule as the Excel sheets, so the numbers agree. The report has
counts only: no names, no phones.

D-85: a lead is in the group «contract» (a closed sale) when its case reached stage 4 «Договор и
предоплата» or later, or its status is in that group; each case is still counted once, in one group.

"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import now_iso
from app.core.errors import ApiError
from app.crm import fields as cf
from app.crm import service as crm
from app.db.models import CrmCase, CrmClient, CrmLeadStatus
from app.services import audit
from app.services.settings import get_user


def status_out(row: CrmLeadStatus) -> dict[str, Any]:
    fill, text = cf.LEAD_COLORS.get(row.color, cf.LEAD_COLORS["gray"])
    return {
        "id": row.id,
        "name": row.name,
        "hint": row.hint,
        "color": row.color,
        "fill": f"#{fill}",
        "text": f"#{text}",
        "group": row.group_code,
        "position": row.position,
        "archived": bool(row.archived),
    }


async def statuses(db: AsyncSession) -> list[CrmLeadStatus]:
    rows = (await db.scalars(select(CrmLeadStatus))).all()
    return sorted(rows, key=lambda r: (r.archived, r.position, r.id))


async def _status_fields(db: AsyncSession, data: dict[str, Any], partial: bool) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if not partial or "name" in data:
        out["name"] = await crm._clean(db, "name", data.get("name"), cf.LEAD_NAME_LIMIT, required=True)
    if not partial or "hint" in data:
        out["hint"] = await crm._clean(db, "hint", data.get("hint"), cf.LEAD_HINT_LIMIT) or ""
    if not partial or "color" in data:
        out["color"] = cf.one_of("color", data.get("color"), tuple(cf.LEAD_COLORS))
    if not partial or "group" in data:
        out["group_code"] = cf.one_of("group", data.get("group"), cf.LEAD_GROUPS)
    if "position" in data:
        position = data.get("position")
        if not isinstance(position, int) or position < 1:
            raise ApiError(422, "validation_error", "Unknown position", {"field": "position"})
        out["position"] = position
    if "archived" in data:
        out["archived"] = int(bool(data.get("archived")))
    return out


async def add_status(db: AsyncSession, data: dict[str, Any]) -> CrmLeadStatus:
    values = await _status_fields(db, data, partial=False)
    values.setdefault("position", max((r.position for r in await statuses(db)), default=0) + 1)
    row = CrmLeadStatus(created_at=now_iso(), archived=0, **values)
    db.add(row)
    await db.flush()
    await audit.append(db, "crm.lead_status.created", target=str(row.id), data={"group": row.group_code})
    return row


async def update_status(db: AsyncSession, status_id: int, data: dict[str, Any]) -> CrmLeadStatus:
    row = await db.get(CrmLeadStatus, status_id)
    if row is None:
        raise ApiError(404, "not_found", "Lead status not found")
    values = await _status_fields(db, data, partial=True)
    for key, value in values.items():
        setattr(row, key, value)
    await audit.append(
        db,
        "crm.lead_status.updated",
        target=str(row.id),
        data={"fields": sorted(values), "archived": bool(row.archived)},
    )
    return row


async def set_lead_status(
    db: AsyncSession, case_id: str, status_id: int | None, call_date: str | None
) -> CrmCase:
    """A call's outcome on the case: never changes the stage (decision 17: any stage of an open case)."""
    case = await crm.get_case(db, case_id)
    crm._open(case)
    if status_id is not None:
        row = await db.get(CrmLeadStatus, status_id)
        if row is None or (row.archived and row.id != case.lead_status_id):
            raise ApiError(422, "validation_error", "Unknown lead status", {"field": "lead_status_id"})
    day = await crm.past_day(db, "call_date", call_date or (await crm.today(db)).isoformat())
    if status_id == case.lead_status_id and day == case.call_date:
        return case
    before = case.lead_status_id
    case.lead_status_id, case.call_date = status_id, day
    case.updated_at = now_iso()
    await crm._event(db, case, "lead_status", data={"from": before, "to": status_id, "call_date": day})
    await audit.append(
        db, "crm.case.lead_status", target=case.id, data={"from": before, "to": status_id, "call_date": day}
    )
    return case


async def owner_zone(db: AsyncSession) -> ZoneInfo:
    return ZoneInfo((await get_user(db)).timezone)


def lead_day(case: CrmCase, zone: ZoneInfo) -> date:
    """The day a lead counts on: its last call, else the day its case was created (owner's time)."""
    if case.call_date:
        return date.fromisoformat(case.call_date)
    return datetime.fromisoformat(case.created_at.replace("Z", "+00:00")).astimezone(zone).date()


def in_period(day: date, year: int, month: int | None) -> bool:
    return day.year == year and (month is None or day.month == month)


def period(year: object, month: object) -> tuple[int, int | None]:
    if not isinstance(year, int) or not 2000 <= year <= 2100:
        raise ApiError(422, "validation_error", "Unknown year", {"field": "year"})
    if month is not None and (not isinstance(month, int) or not 1 <= month <= 12):
        raise ApiError(422, "validation_error", "Unknown month", {"field": "month"})
    return year, month


def lead_group(case: CrmCase, groups: dict[int, str]) -> str | None:
    """The report group of a lead (D-85): «contract» from stage 4 on (for a closed case, the stage it was
    closed at), else the group of its status; None without a status."""
    if max(case.stage, case.closed_stage or 0) >= cf.CONTRACT_STAGE:
        return "contract"
    return groups.get(case.lead_status_id) if case.lead_status_id else None


def _count(bucket: dict[str, int], key: str | None) -> None:
    name = key or "none"
    bucket[name] = bucket.get(name, 0) + 1


async def report(db: AsyncSession, year: int, month: int | None) -> dict[str, Any]:
    """«Где теряем лиды»: leads of the period by status, group, brand, source and manager; the cases
    closed in the period by reason and stage. Counts only."""
    zone = await owner_zone(db)
    rows = (await db.scalars(select(CrmCase))).all()
    sources = {c.id: c.source for c in (await db.scalars(select(CrmClient))).all()}
    groups = {s.id: s.group_code for s in await statuses(db)}
    by_status: dict[str, int] = {}
    by_group: dict[str, int] = {}
    by_brand: dict[str, int] = {}
    by_source: dict[str, int] = {}
    by_manager: dict[str, int] = {}
    total = 0
    for case in rows:
        if not in_period(lead_day(case, zone), year, month):
            continue
        total += 1
        _count(by_status, str(case.lead_status_id) if case.lead_status_id else None)
        _count(by_group, lead_group(case, groups))
        _count(by_brand, case.brand)
        _count(by_source, sources.get(case.client_id))
        _count(by_manager, case.manager_id)
    closed: dict[str, int] = {}
    closed_stage: dict[str, int] = {}
    for case in rows:
        if not case.closed_at or not case.close_reason:
            continue
        day = datetime.fromisoformat(case.closed_at.replace("Z", "+00:00")).astimezone(zone).date()
        if in_period(day, year, month):
            _count(closed, case.close_reason)
            _count(closed_stage, str(case.closed_stage))
    return {
        "year": year,
        "month": month,
        "total": total,
        "by_status": by_status,
        "by_group": by_group,
        "by_brand": by_brand,
        "by_source": by_source,
        "by_manager": by_manager,
        "closed_by_reason": closed,
        "closed_by_stage": closed_stage,
        "statuses": [status_out(s) for s in await statuses(db)],
        "managers": [crm.manager_out(m) for m in await crm.managers(db)],
    }
