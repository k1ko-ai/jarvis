"""CRM-2 (D-75): document checklists by country and visa, lead statuses and «Где теряем лиды»,
university commissions and «Деньги» (owner only, Personal only), the Excel export in the owner's
Google-sheet format (PIN once more, nothing kept). Synthetic data only, phones +998 00 … (no such
operator); the rates are fakes, never the network."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from pathlib import Path
from typing import Any
from zipfile import ZipFile
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.crm import export as crm_export
from app.crm import fields as cf
from app.crm.rates import Rate, RateUnavailable
from app.main import create_app
from app.platform.secrets import MemorySecretStore
from tests.chat_helpers import (
    ScriptedFactory,
    new_conversation,
    send,
    setup_chat,
    wait_follow_up_done,
    wait_reply,
)
from tests.conftest import TEST_PIN, Device, FakeClock, make_settings, pair_device

API = "/api/v1/crm"
NAME = "Тест Студент Синтетический"
PHONE = "+998 00 000-00-02"
UNI = "МЕТКА-ВУЗ Synthetic University"


class FakeRates:
    """UZS per unit, per currency; ``fail`` makes every currency unavailable."""

    def __init__(self) -> None:
        self.rates = {"USD": "12000", "EUR": "13200", "CAD": "8800", "GBP": "15600"}
        self.fail = False
        self.calls: list[tuple[str, str]] = []

    async def __call__(self, currency: str, day: str) -> Rate:
        self.calls.append((currency, day))
        if self.fail or currency not in self.rates:
            raise RateUnavailable("no connection")
        return Rate(rate=Decimal(self.rates[currency]), set_date=day)


def _today() -> date:
    return datetime.now(ZoneInfo("Asia/Tashkent")).date()


@pytest.fixture
def factory() -> ScriptedFactory:
    return ScriptedFactory()


@pytest.fixture
def rates() -> FakeRates:
    return FakeRates()


@pytest.fixture
def app_client(
    data_dir: Path, clock: FakeClock, factory: ScriptedFactory, rates: FakeRates
) -> Iterator[TestClient]:
    app = create_app(
        make_settings(data_dir),
        secret_store=MemorySecretStore(),
        clock=clock,
        embedder=None,
        provider_factory=factory,
    )
    with TestClient(app) as client:
        client.app.state.runtime.crm_rate_fetcher = rates  # type: ignore[attr-defined]
        yield client


@pytest.fixture
def me(app_client: TestClient) -> Device:
    return pair_device(app_client, "Laptop")


def _personal(http: TestClient, me: Device) -> dict[str, str]:
    items = http.get("/api/v1/workspaces", headers=me.headers).json()["items"]
    ws = next(w["id"] for w in items if w["kind"] == "personal")
    return {**me.headers, "X-Workspace-Id": ws}


def _other(http: TestClient, me: Device) -> dict[str, str]:
    ws = http.post("/api/v1/workspaces", json={"name": "Company"}, headers=me.headers).json()["id"]
    return {**me.headers, "X-Workspace-Id": ws}


def _case(http: TestClient, me: Device, n: int = 1, **over: Any) -> dict[str, Any]:
    body = {
        "client": {
            "name": f"{NAME} {n}",
            "phone": f"+998 00 000-00-{n:02d}",
            "country": "Узбекистан",
            "language": "uz",
            "source": "instagram",
        },
        "brand": "dreams",
        "direction": "visa",
        "visa_country": "Германия",
        "visa_type": "туристическая",
        **over,
    }
    response = http.post(f"{API}/cases", json=body, headers=me.headers)
    assert response.status_code == 201, response.text
    return dict(response.json())


def _study_case(http: TestClient, me: Device, n: int = 2) -> dict[str, Any]:
    return _case(http, me, n, direction="study", visa_country="Канада", visa_type="учебная")


def _journal(http: TestClient, me: Device) -> list[dict[str, Any]]:
    items = http.get("/api/v1/audit", params={"action": "crm.", "limit": 200}, headers=me.headers).json()
    return [i for i in items["items"] if str(i["action"]).startswith("crm.")]


def _raw_db(data_dir: Path) -> bytes:
    db = data_dir / "jarvis.db"
    wal = db.with_name("jarvis.db-wal")
    return db.read_bytes() + (wal.read_bytes() if wal.exists() else b"")


ITEMS = [
    {"title": "Загранпаспорт", "has_expiry": True},
    {"title": "Фото 3,5×4,5"},
    {"title": "Справка с работы"},
    {"title": "Выписка из банка", "required": False},
]


def _template(http: TestClient, me: Device, **over: Any) -> dict[str, Any]:
    body = {"country": "Германия", "direction": "visa", "visa_type": "туристическая", "items": ITEMS, **over}
    response = http.post(f"{API}/doc-templates", json=body, headers=me.headers)
    assert response.status_code == 201, response.text
    return dict(response.json())


# ---------------------------------------------------------------- document checklists


def test_templates_one_per_country_and_visa_copy_edit_and_archive(app_client: TestClient, me: Device) -> None:
    first = _template(app_client, me)
    assert [i["title"] for i in first["items"]] == [i["title"] for i in ITEMS]
    again = app_client.post(
        f"{API}/doc-templates",
        json={"country": "германия", "direction": "visa", "visa_type": "Туристическая", "items": ITEMS},
        headers=me.headers,
    )
    assert again.status_code == 409 and again.json()["error"]["code"] == "crm_template_exists"

    copy = app_client.post(
        f"{API}/doc-templates/{first['id']}/copy", json={"country": "Франция"}, headers=me.headers
    )
    assert copy.status_code == 201
    assert copy.json()["country"] == "Франция" and len(copy.json()["items"]) == 4

    items = first["items"]
    edited = app_client.patch(
        f"{API}/doc-templates/{first['id']}",
        json={"items": [items[1], {"title": "Страховка"}, items[0]]},
        headers=me.headers,
    ).json()
    assert [i["title"] for i in edited["items"]] == ["Фото 3,5×4,5", "Страховка", "Загранпаспорт"]
    assert edited["items"][2]["id"] == items[0]["id"]  # the same item, moved

    empty = app_client.patch(f"{API}/doc-templates/{first['id']}", json={"items": []}, headers=me.headers)
    assert empty.status_code == 422

    app_client.patch(f"{API}/doc-templates/{first['id']}", json={"archived": True}, headers=me.headers)
    listed = app_client.get(f"{API}/doc-templates", headers=me.headers).json()["items"]
    assert [t["country"] for t in listed] == ["Франция"]
    archived = app_client.get(f"{API}/doc-templates", params={"archived": True}, headers=me.headers).json()
    assert [t["id"] for t in archived["items"]] == [first["id"]]


def test_restoring_a_template_works_once_and_the_journal_names_it(app_client: TestClient, me: Device) -> None:
    tpl = _template(app_client, me)
    url = f"{API}/doc-templates/{tpl['id']}"
    assert app_client.patch(url, json={"archived": True}, headers=me.headers).json()["archived"] is True
    for _ in range(3):  # taps that arrive together, as on the owner's iPhone on 26.12
        back = app_client.patch(url, json={"archived": False}, headers=me.headers)
        assert back.status_code == 200 and back.json()["archived"] is False
    listed = app_client.get(f"{API}/doc-templates", headers=me.headers).json()["items"]
    assert [t["id"] for t in listed] == [tpl["id"]]

    journal = [i for i in _journal(app_client, me) if i["action"].startswith("crm.template.")]
    actions = sorted(i["action"] for i in journal)
    assert actions == [
        "crm.template.archived",
        "crm.template.created",
        "crm.template.restored",
    ]  # repeats write nothing
    moved = next(i for i in journal if i["action"] == "crm.template.archived")
    assert moved["data"]["template"] == "Германия · visa · туристическая"


def test_a_document_number_in_a_template_is_refused(app_client: TestClient, me: Device) -> None:
    response = app_client.post(
        f"{API}/doc-templates",
        json={
            "country": "Германия",
            "direction": "visa",
            "visa_type": "т",
            "items": [{"title": "AA1234567"}],
        },
        headers=me.headers,
    )
    assert response.status_code == 422 and response.json()["error"]["code"] == "crm_rejected"


def test_the_case_checklist_is_suggested_applied_and_kept_apart_from_the_template(
    app_client: TestClient, me: Device
) -> None:
    template = _template(app_client, me)
    case = _case(app_client, me)
    assert case["doc_suggestion"] == template["id"] and case["docs"] == [] and case["docs_summary"] is None

    applied = app_client.post(
        f"{API}/cases/{case['id']}/docs/apply", json={"template_id": template["id"]}, headers=me.headers
    ).json()
    assert [d["title"] for d in applied["docs"]] == [i["title"] for i in ITEMS]
    assert applied["docs_summary"] == {"done": 0, "required": 3, "expired": 0, "total": 4}
    assert applied["doc_suggestion"] is None
    assert applied["events"][-1]["kind"] == "docs_applied"

    # the template changes; the case keeps its list until «добавить новые пункты»
    app_client.patch(
        f"{API}/doc-templates/{template['id']}",
        json={"items": [*template["items"], {"title": "Страховка"}]},
        headers=me.headers,
    )
    kept = app_client.get(f"{API}/cases/{case['id']}", headers=me.headers).json()
    assert len(kept["docs"]) == 4
    again = app_client.post(
        f"{API}/cases/{case['id']}/docs/apply", json={"template_id": template["id"]}, headers=me.headers
    ).json()
    assert [d["title"] for d in again["docs"]][-1] == "Страховка" and len(again["docs"]) == 5

    own = app_client.post(
        f"{API}/cases/{case['id']}/docs", json={"title": "Свидетельство о браке"}, headers=me.headers
    )
    assert own.status_code == 201 and own.json()["docs"][-1]["own"] is True


def test_document_marks_expiry_and_the_summary(app_client: TestClient, me: Device, data_dir: Path) -> None:
    template = _template(app_client, me)
    case = _case(app_client, me)
    docs = app_client.post(
        f"{API}/cases/{case['id']}/docs/apply", json={"template_id": template["id"]}, headers=me.headers
    ).json()["docs"]
    passport, photo, work = docs[0], docs[1], docs[2]
    soon = (_today() + timedelta(days=10)).isoformat()

    def patch(doc: dict[str, Any], **body: Any) -> dict[str, Any]:
        response = app_client.patch(f"{API}/case-docs/{doc['id']}", json=body, headers=me.headers)
        assert response.status_code == 200, response.text
        return dict(response.json())

    patch(passport, status="present", valid_until=soon, note="МЕТКА-ДОК-ЗАМЕТКА")
    patch(photo, status="present")
    out = patch(work, status="not_needed")
    shown = {d["id"]: d for d in out["docs"]}
    assert shown[passport["id"]]["state"] == "expiring" and shown[passport["id"]]["days_left"] == 10
    assert shown[passport["id"]]["note"] == "МЕТКА-ДОК-ЗАМЕТКА"
    assert out["docs_summary"] == {"done": 2, "required": 2, "expired": 0, "total": 4}

    gone = patch(passport, valid_until=(_today() - timedelta(days=1)).isoformat())
    assert {d["id"]: d for d in gone["docs"]}[passport["id"]]["state"] == "expired"
    assert gone["docs_summary"] == {"done": 1, "required": 2, "expired": 1, "total": 4}

    bad = app_client.patch(f"{API}/case-docs/{photo['id']}", json={"status": "lost"}, headers=me.headers)
    assert bad.status_code == 422
    assert b"\xd0\x9c\xd0\x95\xd0\xa2\xd0\x9a\xd0\x90-\xd0\x94\xd0\x9e\xd0\x9a" not in _raw_db(data_dir)
    journal = " ".join(str(i) for i in _journal(app_client, me))
    assert "МЕТКА" not in journal and "Загранпаспорт" not in journal


# ---------------------------------------------------------------- lead statuses


def test_the_starting_statuses_with_the_owner_colours_and_groups(app_client: TestClient, me: Device) -> None:
    items = app_client.get(f"{API}/lead-statuses", headers=me.headers).json()["items"]
    assert [(s["name"], s["hint"], s["color"], s["group"]) for s in items] == [
        tuple(row) for row in cf.LEAD_STATUSES_START
    ]
    region = next(s for s in items if s["name"] == "Boshqa viloyat")
    assert region["group"] == "other_region" and region["fill"] == "#134F5C"
    meta = app_client.get(f"{API}/meta", headers=me.headers).json()
    assert len(meta["lead_statuses"]) == 10 and "other_region" in meta["lead_groups"]
    assert meta["personal"] is False


def test_statuses_are_edited_and_archived_never_deleted(app_client: TestClient, me: Device) -> None:
    added = app_client.post(
        f"{API}/lead-statuses",
        json={"name": "Qayta qo‘ng‘iroq", "hint": "перезвонить", "color": "orange", "group": "thinking"},
        headers=me.headers,
    )
    assert added.status_code == 201 and added.json()["position"] == 11
    sid = added.json()["id"]
    case = _case(app_client, me)
    app_client.post(f"{API}/cases/{case['id']}/lead-status", json={"lead_status_id": sid}, headers=me.headers)

    renamed = app_client.patch(
        f"{API}/lead-statuses/{sid}", json={"name": "Keyin qo‘ng‘iroq", "archived": True}, headers=me.headers
    ).json()
    assert renamed["archived"] is True
    assert app_client.get(f"{API}/cases/{case['id']}", headers=me.headers).json()["lead_status_id"] == sid
    other = _case(app_client, me, 3)
    refused = app_client.post(
        f"{API}/cases/{other['id']}/lead-status", json={"lead_status_id": sid}, headers=me.headers
    )
    assert refused.status_code == 422
    bad_color = app_client.post(
        f"{API}/lead-statuses", json={"name": "X", "color": "pink", "group": "lost"}, headers=me.headers
    )
    assert bad_color.status_code == 422
    assert app_client.delete(f"{API}/lead-statuses/{sid}", headers=me.headers).status_code in (404, 405)


def test_a_lead_status_on_a_case_keeps_the_stage_and_is_in_the_history(
    app_client: TestClient, me: Device
) -> None:
    statuses = app_client.get(f"{API}/lead-statuses", headers=me.headers).json()["items"]
    case = _case(app_client, me)
    app_client.post(f"{API}/cases/{case['id']}/stage", json={"stage": 3}, headers=me.headers)
    yesterday = (_today() - timedelta(days=1)).isoformat()
    out = app_client.post(
        f"{API}/cases/{case['id']}/lead-status",
        json={"lead_status_id": statuses[1]["id"], "call_date": yesterday},
        headers=me.headers,
    ).json()
    assert out["stage"] == 3 and out["lead_status_id"] == statuses[1]["id"] and out["call_date"] == yesterday
    event = out["events"][-1]
    assert event["kind"] == "lead_status" and event["data"]["to"] == statuses[1]["id"]

    future = app_client.post(
        f"{API}/cases/{case['id']}/lead-status",
        json={"lead_status_id": statuses[0]["id"], "call_date": (_today() + timedelta(days=1)).isoformat()},
        headers=me.headers,
    )
    assert future.status_code == 422
    listed = app_client.get(
        f"{API}/cases", params={"lead_status_id": statuses[1]["id"]}, headers=me.headers
    ).json()["items"]
    assert [c["id"] for c in listed] == [case["id"]]

    app_client.post(f"{API}/cases/{case['id']}/close", json={"reason": "expensive"}, headers=me.headers)
    closed = app_client.post(
        f"{API}/cases/{case['id']}/lead-status",
        json={"lead_status_id": statuses[0]["id"]},
        headers=me.headers,
    )
    assert closed.status_code == 409


def test_a_contract_is_counted_once_as_a_closed_sale(app_client: TestClient, me: Device) -> None:
    """D-85: the owner's «Shartnoma qildi» in the group «contract»; a case from stage 4 on is a contract
    whatever its status; each case is in the report once, in one group."""
    statuses = {
        s["name"]: s for s in app_client.get(f"{API}/lead-statuses", headers=me.headers).json()["items"]
    }
    meta = app_client.get(f"{API}/meta", headers=me.headers).json()
    assert "contract" in meta["lead_groups"]
    added = app_client.post(
        f"{API}/lead-statuses",
        json={"name": "Shartnoma qildi", "hint": "подписал договор", "color": "green", "group": "contract"},
        headers=me.headers,
    )
    assert added.status_code == 201 and added.json()["group"] == "contract"
    signed, hot = added.json()["id"], statuses["1 hafta ichida olishi rejalashtirvoti"]["id"]
    a, b, c, d = (_case(app_client, me, n) for n in (31, 32, 33, 34))

    def lead(case: dict[str, Any], status: int) -> None:
        url = f"{API}/cases/{case['id']}/lead-status"
        assert app_client.post(url, json={"lead_status_id": status}, headers=me.headers).status_code == 200

    def stage(case: dict[str, Any], to: int) -> None:
        url = f"{API}/cases/{case['id']}/stage"
        assert app_client.post(url, json={"stage": to}, headers=me.headers).status_code == 200

    lead(a, signed)  # the status says contract, the stage is still 1
    lead(b, hot)
    stage(b, 4)  # «горячий» status, but the case is at «Договор и предоплата»
    lead(c, signed)
    stage(c, 5)  # both: still one case
    stage(d, 6)
    app_client.post(f"{API}/cases/{d['id']}/close", json={"reason": "embassy_refusal"}, headers=me.headers)
    today = _today()
    report = app_client.get(
        f"{API}/reports/leads", params={"year": today.year, "month": today.month}, headers=me.headers
    ).json()
    assert report["total"] == 4
    assert report["by_group"] == {"contract": 4}  # not «hot», and no case twice
    assert sum(report["by_group"].values()) == report["total"] == sum(report["by_status"].values())
    assert report["by_status"] == {str(signed): 2, str(hot): 1, "none": 1}  # the statuses stay as set
    case_a = app_client.get(f"{API}/cases/{a['id']}", headers=me.headers).json()
    assert case_a["stage"] == 1  # a status never moves the stage (decision 17)


def test_where_we_lose_leads_counts_only(app_client: TestClient, me: Device) -> None:
    statuses = {
        s["name"]: s for s in app_client.get(f"{API}/lead-statuses", headers=me.headers).json()["items"]
    }
    today = _today()
    a, b, c = _case(app_client, me, 1), _case(app_client, me, 2, brand="goforvisa"), _case(app_client, me, 3)
    for case, name in ((a, "Ko'tarmadi"), (b, "Ko'tarmadi"), (c, "Boshqa viloyat")):
        app_client.post(
            f"{API}/cases/{case['id']}/lead-status",
            json={"lead_status_id": statuses[name]["id"]},
            headers=me.headers,
        )
    _case(app_client, me, 4)  # no status yet
    app_client.post(f"{API}/cases/{c['id']}/close", json={"reason": "competitor"}, headers=me.headers)
    report = app_client.get(
        f"{API}/reports/leads", params={"year": today.year, "month": today.month}, headers=me.headers
    ).json()
    assert report["total"] == 4
    assert report["by_status"][str(statuses["Ko'tarmadi"]["id"])] == 2 and report["by_status"]["none"] == 1
    assert report["by_group"] == {"no_answer": 2, "other_region": 1, "none": 1}
    assert report["by_brand"] == {"dreams": 3, "goforvisa": 1}
    assert report["closed_by_reason"] == {"competitor": 1}
    assert NAME not in str(report) and "000-00" not in str(report)
    other_month = app_client.get(
        f"{API}/reports/leads", params={"year": today.year - 1, "month": today.month}, headers=me.headers
    ).json()
    assert other_month["total"] == 0
    assert (
        app_client.get(
            f"{API}/reports/leads", params={"year": 2026, "month": 13}, headers=me.headers
        ).status_code
        == 422
    )


# ---------------------------------------------------------------- Personal only


def test_commissions_money_and_export_only_in_personal(app_client: TestClient, me: Device) -> None:
    other = _other(app_client, me)
    personal = _personal(app_client, me)
    year = _today().year
    for headers in (me.headers, other):
        assert app_client.get(f"{API}/universities", headers=headers).status_code == 403
        assert app_client.get(f"{API}/money", params={"year": year}, headers=headers).status_code == 403
        export = app_client.post(
            f"{API}/export", json={"pin": TEST_PIN, "start": "2026-12", "end": "2026-12"}, headers=headers
        )
        assert export.status_code == 403 and export.json()["error"]["code"] == "crm_personal_only"
    assert app_client.get(f"{API}/universities", headers=personal).status_code == 200
    assert app_client.get(f"{API}/meta", headers=personal).json()["personal"] is True


def test_a_case_outside_personal_carries_no_commissions(app_client: TestClient, me: Device) -> None:
    personal, other = _personal(app_client, me), _other(app_client, me)
    uni = app_client.post(
        f"{API}/universities",
        json={"name": UNI, "country": "Канада", "kind": "percent", "percent": "10"},
        headers=personal,
    ).json()
    case = _study_case(app_client, me)
    added = app_client.post(
        f"{API}/cases/{case['id']}/commissions",
        json={
            "university_id": uni["id"],
            "kind": "percent",
            "percent": "10",
            "tuition_minor": 2_000_000,
            "currency": "CAD",
            "due_date": _today().isoformat(),
        },
        headers=personal,
    )
    assert added.status_code == 201, added.text
    assert added.json()["commissions"][0]["amount_minor"] == 200_000  # 10 % of 20 000 CAD
    for headers in (me.headers, other):
        shown = app_client.get(f"{API}/cases/{case['id']}", headers=headers).json()
        assert "commissions" not in shown and "student_total" not in shown
        assert not any(e["kind"].startswith("commission") for e in shown["events"])
        assert UNI not in str(shown)
    mine = app_client.get(f"{API}/cases/{case['id']}", headers=personal).json()
    assert mine["commissions"][0]["university_name"] == UNI
    assert any(e["kind"] == "commission_added" for e in mine["events"])


# ---------------------------------------------------------------- commissions


def _uni(http: TestClient, headers: dict[str, str]) -> dict[str, Any]:
    response = http.post(
        f"{API}/universities",
        json={"name": UNI, "country": "Канада", "kind": "fixed", "fixed_minor": 150_000, "currency": "EUR"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def _commission(
    http: TestClient, headers: dict[str, str], case_id: str, uni_id: str, **over: Any
) -> dict[str, Any]:
    body = {
        "university_id": uni_id,
        "kind": "fixed",
        "amount_minor": 100_000,
        "currency": "EUR",
        "due_date": _today().isoformat(),
        **over,
    }
    response = http.post(f"{API}/cases/{case_id}/commissions", json=body, headers=headers)
    assert response.status_code == 201, response.text
    return dict(response.json()["commissions"][-1])


def test_a_commission_is_only_for_study_cases(app_client: TestClient, me: Device) -> None:
    personal = _personal(app_client, me)
    uni = _uni(app_client, personal)
    visa = _case(app_client, me)
    response = app_client.post(
        f"{API}/cases/{visa['id']}/commissions",
        json={"university_id": uni["id"], "kind": "fixed", "amount_minor": 1, "currency": "USD",
              "due_date": _today().isoformat()},
        headers=personal,
    )  # fmt: skip
    assert response.status_code == 409 and response.json()["error"]["code"] == "crm_not_study"


def test_a_eur_commission_through_uzs_at_the_day_rates_minus_the_partner(
    app_client: TestClient, me: Device, rates: FakeRates
) -> None:
    personal = _personal(app_client, me)
    uni = _uni(app_client, personal)
    case = _study_case(app_client, me)
    row = _commission(
        app_client, personal, case["id"], uni["id"], partner_name="ApplyBoard", partner_kind="percent",
        partner_percent="20",
    )  # fmt: skip
    assert row["partner_minor"] == 20_000 and row["net_minor"] == 80_000
    today = _today().isoformat()
    received = app_client.post(
        f"{API}/commissions/{row['id']}/receive", json={"received_date": today}, headers=personal
    )
    assert received.status_code == 200, received.text
    got = received.json()["commissions"][0]
    # 1 000 EUR × 13 200 UZS / 12 000 UZS = 1 100 USD; 20 % to the partner → 880 USD
    assert got["usd_minor"] == 110_000 and got["net_usd_minor"] == 88_000
    assert got["rate_source"] == "cbu" and {c for c, _ in rates.calls} == {"USD", "EUR"}
    total = received.json()["student_total"]
    assert total["commission_received_net_usd_minor"] == 88_000

    # a received commission is not edited or deleted; «undo» first
    assert app_client.delete(f"{API}/commissions/{row['id']}", headers=personal).status_code == 409
    rates.rates["EUR"] = "99999"
    again = app_client.get(f"{API}/cases/{case['id']}", headers=personal).json()["commissions"][0]
    assert again["usd_minor"] == 110_000  # fixed once
    undone = app_client.post(f"{API}/commissions/{row['id']}/unreceive", headers=personal).json()
    assert undone["commissions"][0]["status"] == "expected" and undone["commissions"][0]["usd_minor"] is None
    deleted = app_client.delete(f"{API}/commissions/{row['id']}", headers=personal)
    assert deleted.status_code == 200 and deleted.json()["commissions"] == []


def test_no_rate_no_silent_old_rate_and_manual_values(
    app_client: TestClient, me: Device, rates: FakeRates
) -> None:
    personal = _personal(app_client, me)
    uni = _uni(app_client, personal)
    case = _study_case(app_client, me)
    eur = _commission(app_client, personal, case["id"], uni["id"])
    uzs = _commission(app_client, personal, case["id"], uni["id"], currency="UZS", amount_minor=6_000_000)
    rates.fail = True
    today = _today().isoformat()
    failed = app_client.post(
        f"{API}/commissions/{eur['id']}/receive", json={"received_date": today}, headers=personal
    )
    assert failed.status_code == 409 and failed.json()["error"]["code"] == "crm_rate_unavailable"
    manual = app_client.post(
        f"{API}/commissions/{eur['id']}/receive", json={"received_date": today, "usd_minor": 108_000},
        headers=personal,
    ).json()  # fmt: skip
    assert {c["id"]: c for c in manual["commissions"]}[eur["id"]]["usd_minor"] == 108_000
    by_rate = app_client.post(
        f"{API}/commissions/{uzs['id']}/receive", json={"received_date": today, "rate": "12 000"},
        headers=personal,
    ).json()  # fmt: skip
    got = {c["id"]: c for c in by_rate["commissions"]}[uzs["id"]]
    assert got["usd_minor"] == 50_000 and got["rate_source"] == "manual"
    future = (_today() + timedelta(days=1)).isoformat()
    other = _commission(app_client, personal, case["id"], uni["id"], currency="USD")
    assert (
        app_client.post(
            f"{API}/commissions/{other['id']}/receive", json={"received_date": future}, headers=personal
        ).status_code
        == 422
    )


def test_the_journal_has_ids_and_statuses_only(app_client: TestClient, me: Device, data_dir: Path) -> None:
    personal = _personal(app_client, me)
    uni = app_client.post(
        f"{API}/universities",
        json={
            "name": UNI,
            "country": "Канада",
            "kind": "percent",
            "percent": "12,5",
            "note": "МЕТКА-ВУЗ-ЗАМЕТКА",
        },
        headers=personal,
    ).json()
    assert uni["percent_bp"] == 1250
    case = _study_case(app_client, me)
    row = _commission(app_client, personal, case["id"], uni["id"], amount_minor=777_777, note="МЕТКА-КОМ")
    app_client.post(f"{API}/commissions/{row['id']}/receive", json={"received_date": _today().isoformat()},
                    headers=personal)  # fmt: skip
    journal = _journal(app_client, me)
    actions = {i["action"] for i in journal}
    assert {"crm.university.created", "crm.commission.created", "crm.commission.received"} <= actions
    text = " ".join(str(i) for i in journal)
    for value in (UNI, "777777", "7777.77", "МЕТКА", "1250", "Канада"):
        assert value not in text
    raw = _raw_db(data_dir)
    assert "МЕТКА-ВУЗ-ЗАМЕТКА".encode() not in raw and "МЕТКА-КОМ".encode() not in raw


# ---------------------------------------------------------------- «Деньги»


def test_money_counts_received_only_consular_fees_never(
    app_client: TestClient, me: Device, rates: FakeRates
) -> None:
    personal = _personal(app_client, me)
    today = _today()
    start = today.replace(day=1).isoformat()
    settings = app_client.patch(
        f"{API}/money/settings", json={"goal_minor": 100_000_000, "goal_start": start}, headers=personal
    )
    assert settings.status_code == 200 and settings.json()["goal_start"] == start

    visa = _case(app_client, me, 1, price_minor=150_000, price_currency="USD")

    def pay(case_id: str, **body: Any) -> str:
        payload = {
            "kind": "service",
            "label": "Оплата",
            "currency": "USD",
            "due_date": today.isoformat(),
            **body,
        }
        response = app_client.post(f"{API}/cases/{case_id}/payments", json=payload, headers=me.headers)
        assert response.status_code == 201, response.text
        return str(response.json()["payments"][-1]["id"])

    paid = pay(visa["id"], amount_minor=50_000)
    pay(visa["id"], amount_minor=100_000)  # expected only
    fee = pay(visa["id"], kind="consular_fee", label="Сбор", amount_minor=9_000)
    uzs = pay(visa["id"], currency="UZS", amount_minor=1_200_000)
    for pid in (paid, fee, uzs):
        response = app_client.post(
            f"{API}/payments/{pid}/receive", json={"received_date": today.isoformat()}, headers=me.headers
        )
        assert response.status_code == 200, response.text

    study = _study_case(app_client, me)
    uni = _uni(app_client, personal)
    row = _commission(app_client, personal, study["id"], uni["id"], currency="USD", amount_minor=40_000,
                      partner_kind="fixed", partner_minor=10_000)  # fmt: skip
    app_client.post(f"{API}/commissions/{row['id']}/receive", json={"received_date": today.isoformat()},
                    headers=personal)  # fmt: skip
    _commission(app_client, personal, study["id"], uni["id"], currency="EUR", amount_minor=5_000)

    money = app_client.get(
        f"{API}/money", params={"year": today.year, "month": today.month}, headers=personal
    ).json()
    # 500 USD + 1 200 000 UZS / 12 000 = 100 USD; commission 400 − 100 partner = 300 USD; the fee never
    assert money["services_usd_minor"] == 60_000
    assert money["commissions_net_usd_minor"] == 30_000
    assert money["received_usd_minor"] == 90_000
    assert money["by_brand"] == {"dreams": 90_000} and money["by_direction"] == {
        "visa": 60_000,
        "study": 30_000,
    }
    assert money["expected_services"] == {"USD": 100_000}
    assert [e["currency"] for e in money["expected_commissions"]] == ["EUR"]
    assert money["goal"]["received_usd_minor"] == 90_000 and money["goal"]["goal_minor"] == 100_000_000
    assert next(m for m in money["by_month"] if m["month"] == today.month)["usd_minor"] == 90_000
    year = app_client.get(f"{API}/money", params={"year": today.year}, headers=personal).json()
    assert year["received_usd_minor"] == 90_000 and year["month"] is None

    later = app_client.patch(
        f"{API}/money/settings",
        json={"goal_start": (today + timedelta(days=1)).isoformat()},
        headers=personal,
    )
    assert later.status_code == 200
    again = app_client.get(f"{API}/money", params={"year": today.year}, headers=personal).json()
    assert again["goal"]["received_usd_minor"] == 0  # only from the goal's start


# ---------------------------------------------------------------- the Excel export


def _export(http: TestClient, headers: dict[str, str], **over: Any) -> Any:
    month = _today().strftime("%Y-%m")
    return http.post(
        f"{API}/export", json={"pin": TEST_PIN, "start": month, "end": month, **over}, headers=headers
    )


def test_the_export_needs_the_pin_and_a_short_period(app_client: TestClient, me: Device) -> None:
    personal = _personal(app_client, me)
    wrong = _export(app_client, personal, pin="000000")
    assert wrong.status_code == 401
    long = _export(app_client, personal, start="2024-01", end="2026-12")
    assert long.status_code == 422 and long.json()["error"]["code"] == "crm_period_too_long"
    backwards = _export(app_client, personal, start="2026-12", end="2026-11")
    assert backwards.status_code == 422


def test_the_export_in_the_google_sheet_format(app_client: TestClient, me: Device, data_dir: Path) -> None:
    personal = _personal(app_client, me)
    statuses = {
        s["name"]: s for s in app_client.get(f"{API}/lead-statuses", headers=me.headers).json()["items"]
    }
    a = _case(app_client, me, 1)
    b = _case(app_client, me, 2, client={"name": "=HYPERLINK(\"http://x\")", "phone": "+998 00 000-00-05",
              "country": "Узбекистан", "language": "ru", "source": "telegram"})  # fmt: skip
    _case(app_client, me, 3)
    yesterday = _today() - timedelta(days=1)
    call = yesterday if yesterday.month == _today().month else _today()
    app_client.post(
        f"{API}/cases/{a['id']}/lead-status",
        json={"lead_status_id": statuses["Boshqa viloyat"]["id"], "call_date": call.isoformat()},
        headers=me.headers,
    )
    app_client.post(f"{API}/cases/{b['id']}/lead-status", json={"lead_status_id": statuses["Band"]["id"]},
                    headers=me.headers)  # fmt: skip

    response = _export(app_client, personal)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/vnd.openxmlformats")
    assert "attachment" in response.headers["content-disposition"]
    assert response.headers["cache-control"] == "no-store"

    book = load_workbook(BytesIO(response.content))
    month = crm_export.sheet_name(_today().year, _today().month)
    assert book.sheetnames == [month, "Jami", "Statuslar"]
    assert book["Statuslar"].sheet_state == "hidden"
    sheet = book[month]
    header = [c.value for c in sheet[1]]
    assert header[:3] == ["Lid statusi", "Gaplashilgan sana", "Telefon raqami"]
    rows = list(sheet.iter_rows(min_row=2, values_only=False))
    assert len(rows) == 3
    by_phone = {r[2].value: r for r in rows}
    first = by_phone["+998 00 000-00-01"]
    assert (
        first[0].value == "Boshqa viloyat" and first[1].number_format == "dd.mm.yyyy"
    )  # Numbers reads only lower case
    assert first[1].value.date() == call
    tricky = by_phone["+998 00 000-00-05"]
    assert tricky[3].value == '=HYPERLINK("http://x")' and tricky[3].data_type == "s"
    assert sheet.freeze_panes == "A2"
    validations = sheet.data_validations.dataValidation
    assert validations and validations[0].formula1 == "=Statuslar!$A$1:$A$10"
    rules = [r for rng in sheet.conditional_formatting for r in rng.rules]
    assert len(rules) == 10
    assert [c.value for c in book["Statuslar"]["A"]][:10] == [s[0] for s in cf.LEAD_STATUSES_START]

    summary = book["Jami"]
    assert "CG-1" in str(summary["A1"].value)
    table = {r[0]: r[1:] for r in summary.iter_rows(min_row=4, values_only=True) if r[0]}
    assert table["Boshqa viloyat"][0] == 1 and table["Band"][0] == 1 and table[crm_export.NO_STATUS][0] == 1
    assert table["Jami"][0] == 3
    assert summary._charts  # the bar chart
    with ZipFile(BytesIO(response.content)) as package:
        chart = package.read("xl/charts/chart1.xml").decode("utf-8")
    assert chart.count('<delete val="0"/>') == 2  # both axes shown: status names and counts
    cat = chart[chart.index("<catAx>") : chart.index("</catAx>")]
    val = chart[chart.index("<valAx>") : chart.index("</valAx>")]
    assert "Lid statusi" in cat and "Lidlar soni" in val  # each title at its own axis
    assert chart.count("<dPt>") == len(table) - 1  # every status bar has its colour

    journal = [i for i in _journal(app_client, me) if i["action"] == "crm.export"]
    assert journal and journal[0]["data"]["rows"] == 3
    assert "000-00" not in str(journal) and NAME not in str(journal)
    assert not list(data_dir.rglob("*.xlsx"))  # JARVIS keeps no copy


def test_export_filters_by_status_and_brand(app_client: TestClient, me: Device) -> None:
    personal = _personal(app_client, me)
    band = next(s for s in app_client.get(f"{API}/lead-statuses", headers=me.headers).json()["items"]
                if s["name"] == "Band")  # fmt: skip
    a = _case(app_client, me, 1)
    _case(app_client, me, 2, brand="goforvisa")
    app_client.post(
        f"{API}/cases/{a['id']}/lead-status", json={"lead_status_id": band["id"]}, headers=me.headers
    )
    only = load_workbook(BytesIO(_export(app_client, personal, lead_status_id=band["id"]).content))
    assert only.worksheets[0].max_row == 2
    brand = load_workbook(BytesIO(_export(app_client, personal, brand="goforvisa").content))
    assert brand.worksheets[0]["E2"].value == "GO FOR VISA" and brand.worksheets[0].max_row == 2


# ---------------------------------------------------------------- the model, the migration


def test_crm2_data_never_reaches_the_model(
    app_client: TestClient, me: Device, factory: ScriptedFactory
) -> None:
    setup_chat(app_client, me, with_backup=False)
    personal = _personal(app_client, me)
    uni = _uni(app_client, personal)
    case = _study_case(app_client, me)
    _commission(app_client, personal, case["id"], uni["id"], note="МЕТКА-КОМ")
    template = _template(app_client, me)
    app_client.post(f"{API}/cases/{case['id']}/docs/apply", json={"template_id": template["id"]},
                    headers=me.headers)  # fmt: skip
    ws = personal["X-Workspace-Id"]
    conversation = new_conversation(app_client, me, ws)
    posted = send(app_client, me, ws, conversation, "Сколько комиссий от вузов и какие документы у студента?")
    wait_reply(app_client, me, ws, conversation, posted.json()["assistant_message_id"])
    wait_follow_up_done(app_client)
    sent = " ".join(str(r) for r in factory.requests("primary"))
    for value in (UNI, NAME, "МЕТКА", "Загранпаспорт"):
        assert value not in sent


def test_the_migration_keeps_crm1_rows(data_dir: Path) -> None:
    from app.db.engine import upgrade_database

    database = data_dir / "jarvis.db"
    upgrade_database(database, "0007_crm")
    with sqlite3.connect(database) as connection:
        columns = {r[1] for r in connection.execute("PRAGMA table_info(crm_cases)")}
    connection.close()
    assert "lead_status_id" not in columns
    upgrade_database(database)
    with sqlite3.connect(database) as connection:
        columns = {r[1] for r in connection.execute("PRAGMA table_info(crm_cases)")}
        names = [r[0] for r in connection.execute("SELECT name FROM crm_lead_statuses ORDER BY position")]
    connection.close()
    assert {"lead_status_id", "call_date", "doc_template_id"} <= columns
    assert names == [s[0] for s in cf.LEAD_STATUSES_START]
