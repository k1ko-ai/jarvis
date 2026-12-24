"""CRM-1 (D-74): clients, cases, stages, payments, rates and debts. Owner only (PIN session).

Every answer carries ``Cache-Control: no-store``: client data never lands in a browser or offline
cache. The CRM is global (not per workspace) and is never passed to a model.
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from app.core.errors import ApiError
from app.crm import fields as cf
from app.crm import service as crm
from app.security.deps import Auth, DbDep, RuntimeDep


def no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/crm", tags=["crm"], dependencies=[Depends(no_store)])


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
async def meta(_ctx: Auth, db: DbDep) -> dict[str, Any]:
    return {
        "brands": list(cf.BRANDS),
        "directions": list(cf.DIRECTIONS),
        "sources": list(cf.SOURCES),
        "languages": list(cf.LANGUAGES),
        "stages": list(cf.STAGES),
        "close_reasons": list(cf.CLOSE_REASONS),
        "payment_kinds": list(cf.PAYMENT_KINDS),
        "currencies": list(cf.CURRENCIES),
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
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    items = await crm.list_cases(
        db, cipher, brand=brand, manager_id=manager_id, stage=stage, closed=closed, q=q
    )
    return {"items": items}


@router.post("/cases", status_code=201)
async def create_case(body: CaseIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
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
    return await crm.case_out(db, cipher, row, full=True)


@router.get("/cases/{case_id}")
async def get_case(case_id: str, _ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    return await crm.case_out(db, cipher, await crm.get_case(db, case_id), full=True)


@router.patch("/cases/{case_id}")
async def update_case(
    case_id: str, body: CaseIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    data = _set(body)
    data.pop("client", None)
    data.pop("client_id", None)
    row = await crm.update_case(db, cipher, case_id, data)
    await db.commit()
    return await crm.case_out(db, cipher, row, full=True)


@router.post("/cases/{case_id}/stage")
async def set_stage(
    case_id: str, body: StageIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await crm.set_stage(db, case_id, body.stage, body.outcome)
    await db.commit()
    return await crm.case_out(db, cipher, row, full=True)


@router.post("/cases/{case_id}/close")
async def close_case(
    case_id: str, body: CloseIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await crm.close_case(db, cipher, case_id, body.reason, body.comment)
    await db.commit()
    return await crm.case_out(db, cipher, row, full=True)


@router.post("/cases/{case_id}/reopen")
async def reopen_case(case_id: str, _ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await crm.reopen_case(db, case_id)
    await db.commit()
    return await crm.case_out(db, cipher, row, full=True)


# ------------------------------------------------------------------ payments, rates, debts


@router.post("/cases/{case_id}/payments", status_code=201)
async def add_payment(
    case_id: str, body: PaymentIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await crm.add_payment(db, case_id, _set(body))
    await db.commit()
    return await crm.case_out(db, cipher, await crm.get_case(db, row.case_id), full=True)


@router.patch("/payments/{payment_id}")
async def update_payment(
    payment_id: str, body: PaymentIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await crm.update_payment(db, payment_id, _set(body))
    await db.commit()
    return await crm.case_out(db, cipher, await crm.get_case(db, row.case_id), full=True)


@router.delete("/payments/{payment_id}")
async def delete_payment(payment_id: str, _ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    case_id = await crm.delete_payment(db, payment_id)
    await db.commit()
    return await crm.case_out(db, cipher, await crm.get_case(db, case_id), full=True)


@router.post("/payments/{payment_id}/receive")
async def receive(
    payment_id: str, body: ReceiveIn, _ctx: Auth, runtime: RuntimeDep, db: DbDep
) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await crm.receive(db, runtime.crm_rate_fetcher, payment_id, body.received_date, body.rate)
    await db.commit()
    return await crm.case_out(db, cipher, await crm.get_case(db, row.case_id), full=True)


@router.post("/payments/{payment_id}/unreceive")
async def unreceive(payment_id: str, _ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    row = await crm.unreceive(db, payment_id)
    await db.commit()
    return await crm.case_out(db, cipher, await crm.get_case(db, row.case_id), full=True)


@router.get("/rates/{day}")
async def rate(day: str, _ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    """The CBU rate in force on a day (for the «Получено» window); 409 when it cannot be got."""
    found = await crm.rate_for(db, runtime.crm_rate_fetcher, await crm.past_day(db, "date", day))
    await db.commit()
    return {"date": found.date, "rate": found.rate, "set_date": found.set_date, "source": "cbu"}


@router.get("/debts")
async def debts(_ctx: Auth, runtime: RuntimeDep, db: DbDep) -> dict[str, Any]:
    cipher = crm.cipher_of(runtime.memory)
    return await crm.debts(db, cipher)
