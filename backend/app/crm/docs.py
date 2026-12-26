"""CRM-2: document checklists — the owner's templates by country, direction and visa type, and the
checklist of each case (copied from a template, so a later change to the template leaves open cases as
they are; «add new items» brings only what the case does not have yet). No scans or photos: only a
mark, a «valid until» date and an encrypted note (CG-1)."""

from __future__ import annotations

from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import new_id, now_iso
from app.core.errors import ApiError
from app.crm import fields as cf
from app.crm import service as crm
from app.db.models import CrmCase, CrmCaseDoc, CrmDocTemplate, CrmDocTemplateItem
from app.memory.crypto import MemoryCipher
from app.services import audit

# ------------------------------------------------------------------ templates


async def _items_in(db: AsyncSession, raw: object) -> list[dict[str, Any]]:
    if not isinstance(raw, list) or not raw:
        raise ApiError(422, "crm_required", "Add at least one document", {"field": "items"})
    out: list[dict[str, Any]] = []
    for entry in raw:
        if not isinstance(entry, dict):
            raise ApiError(422, "validation_error", "Unreadable document", {"field": "items"})
        title = await crm._clean(db, "title", entry.get("title"), cf.TITLE_LIMIT, required=True)
        out.append(
            {
                "id": entry.get("id") if isinstance(entry.get("id"), str) else None,
                "title": title,
                "required": bool(entry.get("required", True)),
                "has_expiry": bool(entry.get("has_expiry", False)),
            }
        )
    return out


def template_out(row: CrmDocTemplate, items: list[CrmDocTemplateItem]) -> dict[str, Any]:
    return {
        "id": row.id,
        "country": row.country,
        "direction": row.direction,
        "visa_type": row.visa_type,
        "archived": bool(row.archived),
        "items": [
            {"id": i.id, "title": i.title, "required": bool(i.required), "has_expiry": bool(i.has_expiry)}
            for i in sorted(items, key=lambda i: i.position)
        ],
        "updated_at": row.updated_at,
    }


async def template_items(db: AsyncSession, template_id: str) -> list[CrmDocTemplateItem]:
    query = select(CrmDocTemplateItem).where(CrmDocTemplateItem.template_id == template_id)
    return list((await db.scalars(query.order_by(CrmDocTemplateItem.position))).all())


async def list_templates(db: AsyncSession, archived: bool = False) -> list[dict[str, Any]]:
    rows = (await db.scalars(select(CrmDocTemplate).where(CrmDocTemplate.archived == int(archived)))).all()
    out = [template_out(row, await template_items(db, row.id)) for row in rows]
    return sorted(out, key=lambda t: (t["country"].lower(), t["direction"], t["visa_type"].lower()))


async def get_template(db: AsyncSession, template_id: str) -> CrmDocTemplate:
    row = await db.get(CrmDocTemplate, template_id)
    if row is None:
        raise ApiError(404, "not_found", "Template not found")
    return row


async def _key(db: AsyncSession, data: dict[str, Any]) -> tuple[str, str, str]:
    country = cf.check_text("country", data.get("country"), cf.SHORT_LIMIT, required=True) or ""
    direction = cf.one_of("direction", data.get("direction"), cf.DIRECTIONS)
    visa_type = await crm._clean(db, "visa_type", data.get("visa_type"), cf.SHORT_LIMIT, required=True)
    return country, direction, visa_type or ""


def _fold(value: str) -> str:
    """Case-blind compare for Cyrillic too (SQLite's lower() knows only ASCII)."""
    return " ".join(value.split()).casefold()


async def _same_key(
    db: AsyncSession, key: tuple[str, str, str], except_id: str | None = None
) -> CrmDocTemplate | None:
    country, direction, visa_type = (_fold(k) for k in key)
    query = select(CrmDocTemplate).where(CrmDocTemplate.archived == 0, CrmDocTemplate.direction == direction)
    for row in (await db.scalars(query)).all():
        if row.id != except_id and _fold(row.country) == country and _fold(row.visa_type) == visa_type:
            return row
    return None


async def create_template(db: AsyncSession, data: dict[str, Any]) -> CrmDocTemplate:
    key = await _key(db, data)
    items = await _items_in(db, data.get("items"))
    if await _same_key(db, key):
        raise ApiError(409, "crm_template_exists", "There is already a template for this country and visa")
    stamp = now_iso()
    row = CrmDocTemplate(
        id=new_id(), country=key[0], direction=key[1], visa_type=key[2], created_at=stamp, updated_at=stamp
    )
    db.add(row)
    for position, item in enumerate(items, start=1):
        db.add(
            CrmDocTemplateItem(
                id=new_id(),
                template_id=row.id,
                position=position,
                title=item["title"],
                required=int(item["required"]),
                has_expiry=int(item["has_expiry"]),
            )
        )
    await audit.append(db, "crm.template.created", target=row.id, data={"items": len(items)})
    return row


async def update_template(db: AsyncSession, template_id: str, data: dict[str, Any]) -> CrmDocTemplate:
    """Fields, the item list (in the given order; an item without an id is new) or the archive mark.
    Cases that already have a checklist keep theirs (decision 3)."""
    row = await get_template(db, template_id)
    if any(k in data for k in ("country", "direction", "visa_type")):
        key = await _key(
            db,
            {
                "country": data.get("country", row.country),
                "direction": data.get("direction", row.direction),
                "visa_type": data.get("visa_type", row.visa_type),
            },
        )
        if await _same_key(db, key, except_id=row.id):
            raise ApiError(
                409, "crm_template_exists", "There is already a template for this country and visa"
            )
        row.country, row.direction, row.visa_type = key
    if "items" in data:
        items = await _items_in(db, data.get("items"))
        old = {i.id: i for i in await template_items(db, row.id)}
        kept: set[str] = set()
        for position, item in enumerate(items, start=1):
            existing = old.get(item["id"] or "")
            if existing is not None:
                existing.position, existing.title = position, item["title"]
                existing.required, existing.has_expiry = int(item["required"]), int(item["has_expiry"])
                kept.add(existing.id)
            else:
                db.add(
                    CrmDocTemplateItem(
                        id=new_id(),
                        template_id=row.id,
                        position=position,
                        title=item["title"],
                        required=int(item["required"]),
                        has_expiry=int(item["has_expiry"]),
                    )
                )
        for item_id, gone in old.items():
            if item_id not in kept:
                await db.delete(gone)  # the cases keep their copy; only the template forgets it
    changed = any(key in data for key in ("country", "direction", "visa_type", "items"))
    archived = int(bool(data["archived"])) if "archived" in data else row.archived
    moved = archived != row.archived
    if not changed and not moved:
        return row  # «Вернуть» pressed twice: nothing to do, nothing to write
    row.archived = archived
    row.updated_at = now_iso()
    label = {"template": f"{row.country} · {row.direction} · {row.visa_type}"}  # no client data in a template
    if changed:
        await audit.append(db, "crm.template.updated", target=row.id, data=label)
    if moved:
        action = "crm.template.archived" if archived else "crm.template.restored"
        await audit.append(db, action, target=row.id, data=label)
    return row


async def copy_template(db: AsyncSession, template_id: str, data: dict[str, Any]) -> CrmDocTemplate:
    """«Германия туристическая» → «Франция туристическая»: same items, a new country or visa."""
    source = await get_template(db, template_id)
    items = await template_items(db, source.id)
    body = {
        "country": data.get("country", source.country),
        "direction": data.get("direction", source.direction),
        "visa_type": data.get("visa_type", source.visa_type),
        "items": [{"title": i.title, "required": i.required, "has_expiry": i.has_expiry} for i in items],
    }
    return await create_template(db, body)


async def suggest(db: AsyncSession, case: CrmCase) -> str | None:
    """Decision 1: the template for the case's country, direction and visa type; else the only one for
    its country and direction. The owner confirms or picks another."""
    exact = await _same_key(db, (case.visa_country, case.direction, case.visa_type))
    if exact is not None:
        return exact.id
    query = select(CrmDocTemplate).where(
        CrmDocTemplate.archived == 0, CrmDocTemplate.direction == case.direction
    )
    rows = [r for r in (await db.scalars(query)).all() if _fold(r.country) == _fold(case.visa_country)]
    return rows[0].id if len(rows) == 1 else None


# ------------------------------------------------------------------ the case checklist


async def case_docs(db: AsyncSession, case_id: str) -> list[CrmCaseDoc]:
    query = select(CrmCaseDoc).where(CrmCaseDoc.case_id == case_id)
    return list((await db.scalars(query.order_by(CrmCaseDoc.position, CrmCaseDoc.created_at))).all())


def effective(doc: CrmCaseDoc, today: date) -> tuple[str, int | None]:
    """missing | present | not_needed | expired | expiring, and the days left for a dated document."""
    if doc.status != "present" or not doc.has_expiry or not doc.valid_until:
        return doc.status, None
    left = (date.fromisoformat(doc.valid_until) - today).days
    if left < 0:
        return "expired", left
    if left <= cf.EXPIRY_WARN_DAYS:
        return "expiring", left
    return "present", left


def doc_out(cipher: MemoryCipher, doc: CrmCaseDoc, today: date) -> dict[str, Any]:
    state, left = effective(doc, today)
    return {
        "id": doc.id,
        "title": doc.title,
        "required": bool(doc.required),
        "has_expiry": bool(doc.has_expiry),
        "status": doc.status,
        "state": state,
        "days_left": left,
        "valid_until": doc.valid_until,
        "note": cipher.decrypt_text(doc.note_enc, doc.id),
        "own": doc.template_item_id is None,
    }


def summary(docs: list[CrmCaseDoc], today: date) -> dict[str, int] | None:
    """«Документы: 6 из 9 обязательных»: a required document counts when it is there and not expired."""
    if not docs:
        return None
    required = [d for d in docs if d.required and d.status != "not_needed"]
    done = [d for d in required if effective(d, today)[0] in ("present", "expiring")]
    expired = [d for d in docs if effective(d, today)[0] == "expired"]
    return {"done": len(done), "required": len(required), "expired": len(expired), "total": len(docs)}


async def apply_template(db: AsyncSession, case_id: str, template_id: str) -> int:
    """The checklist from a template, or the template's items the case does not have yet."""
    case = await crm.get_case(db, case_id)
    template = await get_template(db, template_id)
    have = await case_docs(db, case.id)
    known = {d.template_item_id for d in have if d.template_item_id}
    titles = {d.title.strip().lower() for d in have}
    position = max((d.position for d in have), default=0)
    stamp = now_iso()
    added = 0
    for item in await template_items(db, template.id):
        if item.id in known or item.title.strip().lower() in titles:
            continue
        position += 1
        added += 1
        db.add(
            CrmCaseDoc(
                id=new_id(),
                case_id=case.id,
                template_item_id=item.id,
                position=position,
                title=item.title,
                required=item.required,
                has_expiry=item.has_expiry,
                created_at=stamp,
                updated_at=stamp,
            )
        )
    case.doc_template_id = template.id
    case.updated_at = stamp
    await crm._event(db, case, "docs_applied", data={"added": added})
    await audit.append(db, "crm.case.docs", target=case.id, data={"template": template.id, "added": added})
    return added


async def add_own(db: AsyncSession, case_id: str, data: dict[str, Any]) -> CrmCaseDoc:
    case = await crm.get_case(db, case_id)
    title = await crm._clean(db, "title", data.get("title"), cf.TITLE_LIMIT, required=True)
    have = await case_docs(db, case.id)
    stamp = now_iso()
    row = CrmCaseDoc(
        id=new_id(),
        case_id=case.id,
        position=max((d.position for d in have), default=0) + 1,
        title=title or "",
        required=int(bool(data.get("required", True))),
        has_expiry=int(bool(data.get("has_expiry", False))),
        created_at=stamp,
        updated_at=stamp,
    )
    db.add(row)
    await crm._event(db, case, "doc_added", data={"doc": row.id})
    await audit.append(db, "crm.case.doc", target=case.id, data={"doc": row.id, "added": True})
    return row


async def update_doc(db: AsyncSession, cipher: MemoryCipher, doc_id: str, data: dict[str, Any]) -> CrmCaseDoc:
    row = await db.get(CrmCaseDoc, doc_id)
    if row is None:
        raise ApiError(404, "not_found", "Document not found")
    changed: list[str] = []
    if "status" in data:
        status = cf.one_of("status", data.get("status"), cf.DOC_STATUSES)
        if status != row.status:
            row.status = status
            changed.append("status")
    if "valid_until" in data:
        value = data.get("valid_until")
        if value in (None, ""):
            row.valid_until = None
        else:
            try:
                row.valid_until = date.fromisoformat(str(value)).isoformat()
            except ValueError:
                raise ApiError(
                    422, "validation_error", "Enter a date as YYYY-MM-DD", {"field": "valid_until"}
                ) from None
        changed.append("valid_until")
    if "note" in data:
        note = await crm._clean(db, "note", data.get("note"), cf.COMMENT_LIMIT)
        row.note_enc = cipher.encrypt_text(note, row.id)
        changed.append("note")
    if not changed:
        return row
    row.updated_at = now_iso()
    case = await crm.get_case(db, row.case_id)
    await crm._event(db, case, "doc_updated", data={"doc": row.id, "status": row.status})
    await audit.append(
        db, "crm.case.doc", target=case.id, data={"doc": row.id, "status": row.status, "fields": changed}
    )
    return row
