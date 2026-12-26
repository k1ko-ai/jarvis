"""CRM-1 (D-74) and CRM-2: clients, cases, stages, payments, rates, debts; document checklists, lead
statuses and the report «Где теряем лиды»; universities, commissions, «Деньги» and the Excel export.
Owner only (PIN session).

Every answer carries ``Cache-Control: no-store``: client data never lands in a browser or offline
cache. The CRM is global (not per workspace) and is never passed to a model. CRM-2: university
commissions, «Деньги» and the export answer only in the Personal workspace (``X-Workspace-Id`` of the
Personal workspace without client data, the rule of the owner's profile); anywhere else, or without
the header, they are refused (403) and the case carries none of them.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, Response
from pydantic import BaseModel, Field

from app.core.errors import ApiError
from app.crm import docs as crm_docs
from app.crm import export as crm_export
from app.crm import fields as cf
from app.crm import leads, money, study
from app.crm import service as crm
from app.db.models import Workspace
from app.profile.store import owner_allowed
from app.security.deps import Auth, DbDep, RuntimeDep
from app.security.pin import check_pin
from app.services import audit


def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/crm", tags=["crm"], dependencies=[Depends(no_store)])


async def personal_scope(
    db: DbDep, _auth: Auth, x_workspace_id: Annotated[str | None, Header()] = None
) -> bool:
    """True only in the Personal workspace without client data (decision 21, as the owner's profile)."""
    if not x_workspace_id:
        return False
    return owner_allowed(await db.get(Workspace, x_workspace_id))


Scope = Annotated[bool, Depends(personal_scope)]


async def personal_only(scope: Scope) -> None:
    if not scope:
        raise ApiError(
            403, "crm_personal_only", "University commissions, money and the export are only in Personal"
        )


PersonalOnly = Depends(personal_only)


class ManagerIn(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    active: bool | None = None


class ClientIn(BaseModel):
    name: str | None = Field(default=None, max_length=500)
    phone: str | None = Field(default=None, max_length=40)
    country: str | None = Field(default=None, max_length=200)
    language: str | None = None
    source: str | None = None
    note: str | None = Field(default=None, max_length=4000)


class CaseIn(BaseModel):
    client_id: str | None = None
    client: ClientIn | None = None  # a new client together with the case
    brand: str | None = None
    direction: str | None = None
    visa_country: str | None = Field(default=None, max_length=200)
    visa_type: str | None = Field(default=None, max_length=200)
    manager_id: str | None = None
    price_minor: int | None = None
    price_currency: str | None = None
    note: str | None = Field(default=None, max_length=4000)


class StageIn(BaseModel):
    stage: int
    outcome: str | None = None


class CloseIn(BaseModel):
    reason: str
    comment: str | None = Field(default=None, max_length=1000)


class PaymentIn(BaseModel):
    kind: str | None = None
    label: str | None = Field(default=None, max_length=200)
    amount_minor: int | None = None
    currency: str | None = None
    due_date: str | None = None


class ReceiveIn(BaseModel):
    received_date: str
    rate: str | None = Field(default=None, max_length=40)


def _set(model: BaseModel) -> dict[str, Any]:
    return model.model_dump(exclude_unset=True)


@router.get("/meta")
async def meta(_ctx: Auth, db: DbDep, scope: Scope) -> dict[str, Any]:
    return {
        "brands": list(cf.BRANDS),
        "directions": list(cf.DIRECTIONS),
        "sources": list(cf.SOURCES),
        "languages": list(cf.LANGUAGES),
        "stages": list(cf.STAGES),
        "close_reasons": list(cf.CLOSE_REASONS),
        "payment_kinds": list(cf.PAYMENT_KINDS),
        "currencies": list(cf.CURRENCIES),
        "commission_currencies": list(cf.COMMISSION_CURRENCIES),
        "lead_groups": list(cf.LEAD_GROUPS),
        "lead_colors": {
            code: {"fill": f"#{fill}", "text": f"#{ink}"} for code, (fill, ink) in cf.LEAD_COLORS.items()
        },
        "lead_statuses": [leads.status_out(s) for s in await leads.statuses(db)],
        "personal": scope,
        "managers": [crm.manager_out(m) for m in await crm.managers(db)],
        "today": (await crm.today(db)).isoformat(),
    }


# ------------------------------------------------------------------ managers


@router.post("/managers", status_code=201)
async def add_manager(body: ManagerIn, _ctx: Auth, db: DbDep) -> dict[str, Any]:
    row = await crm.add_manager(db, body.name or "")
    await db.commit()
    return crm.manager_out(row)


@router.patch("/managers/{manager_id}")
async def update_manager(manager_id: str, body: ManagerIn, _ctx: Auth, db: DbDep) -> dict[str, Any]:
    row = await crm.update_manager(db, manager_id, body.name, body.active)
    await db.commit()
    return crm.manager_out(row)


# ------------------------------------------------------------------ clients


@router.get("/clients")
async def list_clients(
    _ctx: Auth, runtime: RuntimeDep, db: DbDep, q: str = "", archived: bool = False
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    return {"items": await crm.list_clients(db, cipher, q, archived)}


@router.get("/clients/lookup")
async def lookup(phone: str, _ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    """While the phone is typed: is there a client with this number already?"""
    cipher = crm.cipher_of(runtime.memory)
    try:
        row = await crm.find_by_phone(db, cipher, phone)
    except Exception:
        return {"match": None}
    if row is None:
        return {"match": None}
    return {"match": crm.client_out(cipher, row, await crm.case_count(db, row.id))}


@router.post("/clients", status_code=201)
async def create_client(body: ClientIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await crm.create_client(db, cipher, _set(body))
    await db.commit()
    return crm.client_out(cipher, row, 0)


@router.get("/clients/{client_id}")
async def get_client(client_id: str, _ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await crm.get_client(db, client_id)
    cases = await crm.list_cases_of_client(db, cipher, row)
    return {**crm.client_out(cipher, row, len(cases)), "case_items": cases}


@router.patch("/clients/{client_id}")
async def update_client(
    client_id: str, body: ClientIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await crm.update_client(db, cipher, client_id, _set(body))
    await db.commit()
    return crm.client_out(cipher, row)


@router.post("/clients/{client_id}/archive")
async def archive_client(client_id: str, _ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await crm.set_archived(db, client_id, True)
    await db.commit()
    return crm.client_out(cipher, row)


@router.post("/clients/{client_id}/restore")
async def restore_client(client_id: str, _ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await crm.set_archived(db, client_id, False)
    await db.commit()
    return crm.client_out(cipher, row)


# ------------------------------------------------------------------ cases


@router.get("/cases")
async def list_cases(
    _ctx: Auth,
    runtime: RuntimeDep,
    db: DbDep,
    brand: str | None = None,
    manager_id: str | None = None,
    stage: int | None = None,
    closed: bool = False,
    q: str = "",
    lead_status_id: int | None = None,
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    items = await crm.list_cases(
        db,
        cipher,
        brand=brand,
        manager_id=manager_id,
        stage=stage,
        closed=closed,
        q=q,
        lead_status_id=lead_status_id,
    )
    return {"items": items}


@router.post("/cases", status_code=201)
async def create_case(
    body: CaseIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep, scope: Scope
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    data = _set(body)
    data.pop("client", None)
    client_id = data.pop("client_id", None)
    if body.client is not None:
        client_id = (await crm.create_client(db, cipher, _set(body.client))).id
    if not client_id:
        raise ApiError(422, "crm_required", "Choose a client or add a new one", {"field": "client"})
    row = await crm.create_case(db, cipher, client_id, data)
    await db.commit()
    return await crm.case_out(db, cipher, row, full=True, secret=scope)


@router.get("/cases/{case_id}")
async def get_case(case_id: str, _ctx: Auth, runtime: RuntimeDep, db: DbDep, scope: Scope) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    return await crm.case_out(db, cipher, await crm.get_case(db, case_id), full=True, secret=scope)


@router.patch("/cases/{case_id}")
async def update_case(
    case_id: str, body: CaseIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep, scope: Scope
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    data = _set(body)
    data.pop("client", None)
    data.pop("client_id", None)
    row = await crm.update_case(db, cipher, case_id, data)
    await db.commit()
    return await crm.case_out(db, cipher, row, full=True, secret=scope)


@router.post("/cases/{case_id}/stage")
async def set_stage(
    case_id: str, body: StageIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep, scope: Scope
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await crm.set_stage(db, case_id, body.stage, body.outcome)
    await db.commit()
    return await crm.case_out(db, cipher, row, full=True, secret=scope)


@router.post("/cases/{case_id}/close")
async def close_case(
    case_id: str, body: CloseIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep, scope: Scope
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await crm.close_case(db, cipher, case_id, body.reason, body.comment)
    await db.commit()
    return await crm.case_out(db, cipher, row, full=True, secret=scope)


@router.post("/cases/{case_id}/reopen")
async def reopen_case(
    case_id: str, _ctx: Auth, runtime: RuntimeDep, db: DbDep, scope: Scope
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await crm.reopen_case(db, case_id)
    await db.commit()
    return await crm.case_out(db, cipher, row, full=True, secret=scope)


# ------------------------------------------------------------------ payments, rates, debts


@router.post("/cases/{case_id}/payments", status_code=201)
async def add_payment(
    case_id: str, body: PaymentIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep, scope: Scope
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await crm.add_payment(db, case_id, _set(body))
    await db.commit()
    return await crm.case_out(db, cipher, await crm.get_case(db, row.case_id), full=True, secret=scope)


@router.patch("/payments/{payment_id}")
async def update_payment(
    payment_id: str, body: PaymentIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep, scope: Scope
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await crm.update_payment(db, payment_id, _set(body))
    await db.commit()
    return await crm.case_out(db, cipher, await crm.get_case(db, row.case_id), full=True, secret=scope)


@router.delete("/payments/{payment_id}")
async def delete_payment(
    payment_id: str, _ctx: Auth, runtime: RuntimeDep, db: DbDep, scope: Scope
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    case_id = await crm.delete_payment(db, payment_id)
    await db.commit()
    return await crm.case_out(db, cipher, await crm.get_case(db, case_id), full=True, secret=scope)


@router.post("/payments/{payment_id}/receive")
async def receive(
    payment_id: str, body: ReceiveIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep, scope: Scope
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await crm.receive(db, runtime.crm_rate_fetcher, payment_id, body.received_date, body.rate)
    await db.commit()
    return await crm.case_out(db, cipher, await crm.get_case(db, row.case_id), full=True, secret=scope)


@router.post("/payments/{payment_id}/unreceive")
async def unreceive(
    payment_id: str, _ctx: Auth, runtime: RuntimeDep, db: DbDep, scope: Scope
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await crm.unreceive(db, payment_id)
    await db.commit()
    return await crm.case_out(db, cipher, await crm.get_case(db, row.case_id), full=True, secret=scope)


@router.get("/rates/{day}")
async def rate(day: str, _ctx: Auth, runtime: RuntimeDep, db: DbDep, currency: str = "USD") -> dict[str, Any]:
    """The CBU rate in force on a day (for the «Получено» window); 409 when it cannot be got."""
    code = cf.one_of("currency", currency, cf.COMMISSION_CURRENCIES[:1] + cf.COMMISSION_CURRENCIES[2:])
    found = await crm.rate_for(db, runtime.crm_rate_fetcher, await crm.past_day(db, "date", day), code)
    await db.commit()
    return {"date": found.date, "rate": found.rate, "set_date": found.set_date, "source": "cbu"}


@router.get("/debts")
async def debts(_ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    return await crm.debts(db, cipher)


# ------------------------------------------------------------------ CRM-2: document checklists


class TemplateIn(BaseModel):
    country: str | None = Field(default=None, max_length=200)
    direction: str | None = None
    visa_type: str | None = Field(default=None, max_length=200)
    items: list[dict[str, Any]] | None = Field(default=None, max_length=100)
    archived: bool | None = None


class ApplyIn(BaseModel):
    template_id: str


class DocIn(BaseModel):
    title: str | None = Field(default=None, max_length=400)
    required: bool | None = None
    has_expiry: bool | None = None
    status: str | None = None
    valid_until: str | None = None
    note: str | None = Field(default=None, max_length=1000)


@router.get("/doc-templates")
async def list_templates(_ctx: Auth, db: DbDep, archived: bool = False) -> dict[str, Any]:
    return {"items": await crm_docs.list_templates(db, archived)}


async def _template(db: DbDep, template_id: str) -> dict[str, Any]:
    row = await crm_docs.get_template(db, template_id)
    return crm_docs.template_out(row, await crm_docs.template_items(db, row.id))


@router.post("/doc-templates", status_code=201)
async def create_template(body: TemplateIn, _ctx: Auth, db: DbDep) -> dict[str, Any]:
    row = await crm_docs.create_template(db, _set(body))
    await db.commit()
    return await _template(db, row.id)


@router.patch("/doc-templates/{template_id}")
async def update_template(template_id: str, body: TemplateIn, _ctx: Auth, db: DbDep) -> dict[str, Any]:
    row = await crm_docs.update_template(db, template_id, _set(body))
    await db.commit()
    return await _template(db, row.id)


@router.post("/doc-templates/{template_id}/copy", status_code=201)
async def copy_template(template_id: str, body: TemplateIn, _ctx: Auth, db: DbDep) -> dict[str, Any]:
    row = await crm_docs.copy_template(db, template_id, _set(body))
    await db.commit()
    return await _template(db, row.id)


@router.post("/cases/{case_id}/docs/apply")
async def apply_template(
    case_id: str, body: ApplyIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep, scope: Scope
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    await crm_docs.apply_template(db, case_id, body.template_id)
    await db.commit()
    return await crm.case_out(db, cipher, await crm.get_case(db, case_id), full=True, secret=scope)


@router.post("/cases/{case_id}/docs", status_code=201)
async def add_doc(
    case_id: str, body: DocIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep, scope: Scope
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    await crm_docs.add_own(db, case_id, _set(body))
    await db.commit()
    return await crm.case_out(db, cipher, await crm.get_case(db, case_id), full=True, secret=scope)


@router.patch("/case-docs/{doc_id}")
async def update_doc(
    doc_id: str, body: DocIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep, scope: Scope
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await crm_docs.update_doc(db, cipher, doc_id, _set(body))
    await db.commit()
    return await crm.case_out(db, cipher, await crm.get_case(db, row.case_id), full=True, secret=scope)


# ------------------------------------------------------------------ CRM-2: lead statuses and the report


class LeadStatusIn(BaseModel):
    name: str | None = Field(default=None, max_length=200)
    hint: str | None = Field(default=None, max_length=400)
    color: str | None = None
    group: str | None = None
    position: int | None = None
    archived: bool | None = None


class CaseLeadIn(BaseModel):
    lead_status_id: int | None = None
    call_date: str | None = None


@router.get("/lead-statuses")
async def lead_statuses(_ctx: Auth, db: DbDep) -> dict[str, Any]:
    return {"items": [leads.status_out(s) for s in await leads.statuses(db)]}


@router.post("/lead-statuses", status_code=201)
async def add_lead_status(body: LeadStatusIn, _ctx: Auth, db: DbDep) -> dict[str, Any]:
    row = await leads.add_status(db, _set(body))
    await db.commit()
    return leads.status_out(row)


@router.patch("/lead-statuses/{status_id}")
async def update_lead_status(status_id: int, body: LeadStatusIn, _ctx: Auth, db: DbDep) -> dict[str, Any]:
    row = await leads.update_status(db, status_id, _set(body))
    await db.commit()
    return leads.status_out(row)


@router.post("/cases/{case_id}/lead-status")
async def set_lead_status(
    case_id: str, body: CaseLeadIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep, scope: Scope
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await leads.set_lead_status(db, case_id, body.lead_status_id, body.call_date)
    await db.commit()
    return await crm.case_out(db, cipher, row, full=True, secret=scope)


@router.get("/reports/leads")
async def leads_report(_ctx: Auth, db: DbDep, year: int, month: int | None = None) -> dict[str, Any]:
    y, m = leads.period(year, month)
    return await leads.report(db, y, m)


# ------------------------------------------------------------------ CRM-2: study abroad (Personal only)


class UniversityIn(BaseModel):
    name: str | None = Field(default=None, max_length=400)
    country: str | None = Field(default=None, max_length=200)
    kind: str | None = None
    percent: str | None = Field(default=None, max_length=20)
    fixed_minor: int | None = None
    currency: str | None = None
    note: str | None = Field(default=None, max_length=1000)
    archived: bool | None = None


class CommissionIn(BaseModel):
    university_id: str | None = None
    kind: str | None = None
    percent: str | None = Field(default=None, max_length=20)
    tuition_minor: int | None = None
    amount_minor: int | None = None
    currency: str | None = None
    due_date: str | None = None
    partner_name: str | None = Field(default=None, max_length=200)
    partner_kind: str | None = None
    partner_percent: str | None = Field(default=None, max_length=20)
    partner_minor: int | None = None
    note: str | None = Field(default=None, max_length=1000)


class CommissionReceiveIn(BaseModel):
    received_date: str
    received_minor: int | None = None
    rate: str | None = Field(default=None, max_length=40)
    usd_minor: int | None = None


@router.get("/universities", dependencies=[PersonalOnly])
async def list_universities(
    _ctx: Auth, runtime: RuntimeDep, db: DbDep, archived: bool = False
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    return {"items": [study.university_out(cipher, u) for u in await study.universities(db, archived)]}


@router.post("/universities", status_code=201, dependencies=[PersonalOnly])
async def add_university(body: UniversityIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await study.add_university(db, cipher, _set(body))
    await db.commit()
    return study.university_out(cipher, row)


@router.patch("/universities/{university_id}", dependencies=[PersonalOnly])
async def update_university(
    university_id: str, body: UniversityIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await study.update_university(db, cipher, university_id, _set(body))
    await db.commit()
    return study.university_out(cipher, row)


@router.post("/cases/{case_id}/commissions", status_code=201, dependencies=[PersonalOnly])
async def add_commission(
    case_id: str, body: CommissionIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    await study.add_commission(db, cipher, case_id, _set(body))
    await db.commit()
    return await crm.case_out(db, cipher, await crm.get_case(db, case_id), full=True, secret=True)


@router.patch("/commissions/{commission_id}", dependencies=[PersonalOnly])
async def update_commission(
    commission_id: str, body: CommissionIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await study.update_commission(db, cipher, commission_id, _set(body))
    await db.commit()
    return await crm.case_out(db, cipher, await crm.get_case(db, row.case_id), full=True, secret=True)


@router.delete("/commissions/{commission_id}", dependencies=[PersonalOnly])
async def delete_commission(commission_id: str, _ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    case_id = await study.delete_commission(db, commission_id)
    await db.commit()
    return await crm.case_out(db, cipher, await crm.get_case(db, case_id), full=True, secret=True)


@router.post("/commissions/{commission_id}/receive", dependencies=[PersonalOnly])
async def receive_commission(
    commission_id: str, body: CommissionReceiveIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await study.receive_commission(db, runtime.crm_rate_fetcher, commission_id, _set(body))
    await db.commit()
    return await crm.case_out(db, cipher, await crm.get_case(db, row.case_id), full=True, secret=True)


@router.post("/commissions/{commission_id}/unreceive", dependencies=[PersonalOnly])
async def unreceive_commission(
    commission_id: str, _ctx: Auth, runtime: RuntimeDep, db: DbDep
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await study.unreceive_commission(db, commission_id)
    await db.commit()
    return await crm.case_out(db, cipher, await crm.get_case(db, row.case_id), full=True, secret=True)


# ------------------------------------------------------------------ CRM-2: «Деньги» (Personal only)


class MoneySettingsIn(BaseModel):
    goal_minor: int | None = None
    goal_start: str | None = None


@router.get("/money", dependencies=[PersonalOnly])
async def money_overview(_ctx: Auth, db: DbDep, year: int, month: int | None = None) -> dict[str, Any]:
    y, m = leads.period(year, month)
    return await money.overview(db, y, m)


@router.patch("/money/settings", dependencies=[PersonalOnly])
async def money_settings(body: MoneySettingsIn, _ctx: Auth, db: DbDep) -> dict[str, Any]:
    out = await money.update_settings(db, _set(body))
    await db.commit()
    return out


# ------------------------------------------------------------------ CRM-2: the Excel export (Personal, PIN)


class ExportIn(BaseModel):
    pin: str = Field(min_length=4, max_length=12)
    start: str = Field(max_length=7)
    end: str = Field(max_length=7)
    brand: str | None = None
    manager_id: str | None = None
    lead_status_id: int | None = None
    closed: bool = False


@router.post("/export", dependencies=[PersonalOnly])
async def export(body: ExportIn, ctx: Auth, runtime: RuntimeDep, db: DbDep) -> Response:
    """The leads as an .xlsx file, after the PIN once more (decision 21). Built in memory, never saved
    by JARVIS; the Journal gets the number of rows, the period and the filters — no names or phones."""
    cipher = crm.cipher_of(runtime.memory)
    await check_pin(runtime, db, ctx, body.pin, "crm.export")
    filters = {
        k: v for k, v in _set(body).items() if k in ("brand", "manager_id", "lead_status_id", "closed")
    }
    content, rows = await crm_export.build(db, cipher, body.start, body.end, filters)
    await audit.append(
        db, "crm.export", data={"rows": rows, "start": body.start, "end": body.end, "filters": filters}
    )
    await db.commit()
    name = f"dreams-lidlar-{body.start}" + (f"-{body.end}" if body.end != body.start else "") + ".xlsx"
    return Response(
        content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"},
    )
