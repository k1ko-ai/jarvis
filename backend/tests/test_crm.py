"""CRM-1 (D-74): clients and duplicates by phone, 9 stages with history, closing with a reason,
payments in USD/UZS at the Central Bank rate (never a silent old rate), debts and «Ожидается
оплата», encryption at rest, the Journal without names or phones, nothing to the model or the
offline cache, restore from a backup with the key, and F-50. Synthetic data only; the rate is a
fake, never the network."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from app.crm import fields as cf
from app.crm.rates import Rate, RateUnavailable, parse_cbu
from app.main import create_app
from app.memory.crypto import KEY_SECRET_NAME
from app.ops import backup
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
NAME = "Тест Клиент Синтетический"
PHONE = "+998 00 123-45-01"
NOTE = "МЕТКА-ЗАМЕТКИ-CRM любит звонки после обеда"
BACKUP_PASSWORD = "synthetic-backup-pass-42"


class FakeRates:
    def __init__(self, rate: str = "12071.14", set_date: str | None = None, fail: bool = False) -> None:
        self.rate, self.set_date, self.fail = rate, set_date, fail
        self.calls: list[tuple[str, str]] = []

    async def __call__(self, currency: str, day: str) -> Rate:
        self.calls.append((currency, day))
        if self.fail:
            raise RateUnavailable("no connection")
        return Rate(rate=Decimal(self.rate), set_date=self.set_date or day)


def _today() -> date:
    return datetime.now(ZoneInfo("Asia/Tashkent")).date()


@pytest.fixture
def factory() -> ScriptedFactory:
    return ScriptedFactory()


@pytest.fixture
def secrets() -> MemorySecretStore:
    return MemorySecretStore()


@pytest.fixture
def rates() -> FakeRates:
    return FakeRates()


def _app(
    data_dir: Path, clock: FakeClock, secrets: MemorySecretStore, factory: ScriptedFactory | None = None
) -> Any:
    kw: dict[str, Any] = {"provider_factory": factory} if factory else {}
    return create_app(make_settings(data_dir), secret_store=secrets, clock=clock, embedder=None, **kw)


@pytest.fixture
def app_client(
    data_dir: Path, clock: FakeClock, secrets: MemorySecretStore, factory: ScriptedFactory, rates: FakeRates
) -> Iterator[TestClient]:
    with TestClient(_app(data_dir, clock, secrets, factory)) as client:
        client.app.state.runtime.crm_rate_fetcher = rates  # type: ignore[attr-defined]
        yield client


@pytest.fixture
def me(app_client: TestClient) -> Device:
    return pair_device(app_client, "Laptop")


def _client(**over: Any) -> dict[str, Any]:
    return {
        "name": NAME,
        "phone": PHONE,
        "country": "Узбекистан",
        "language": "ru",
        "source": "telegram",
        **over,
    }


def _case(http: TestClient, me: Device, **over: Any) -> dict[str, Any]:
    body = {
        "client": _client(),
        "brand": "dreams",
        "direction": "visa",
        "visa_country": "Германия",
        "visa_type": "туристическая",
        **over,
    }
    response = http.post(f"{API}/cases", json=body, headers=me.headers)
    assert response.status_code == 201, response.text
    return dict(response.json())


def _pay(client: TestClient, me: Device, case_id: str, **body: Any) -> dict[str, Any]:
    payload = {
        "kind": "service",
        "label": "Предоплата",
        "currency": "USD",
        "due_date": _today().isoformat(),
        **body,
    }
    response = client.post(f"{API}/cases/{case_id}/payments", json=payload, headers=me.headers)
    assert response.status_code == 201, response.text
    return dict(response.json())


def _journal(client: TestClient, me: Device) -> list[dict[str, Any]]:
    items = client.get("/api/v1/audit", params={"action": "crm.", "limit": 200}, headers=me.headers).json()[
        "items"
    ]
    return [i for i in items if str(i["action"]).startswith("crm.")]


# ---------------------------------------------------------------- phone and duplicates


@pytest.mark.parametrize("raw", ["+998 00 123-45-01", "998001234501", "00 123 45 01", "+998(00)123 45 01"])
def test_one_phone_in_every_form(raw: str) -> None:
    assert cf.normalize_phone(raw) == "+998001234501"


def test_duplicates_are_found_in_any_form_and_never_written(app_client: TestClient, me: Device) -> None:
    case = _case(app_client, me)
    found = app_client.get(
        f"{API}/clients/lookup", params={"phone": "998001234501"}, headers=me.headers
    ).json()
    assert found["match"]["id"] == case["client_id"] and found["match"]["name"] == NAME
    assert found["match"]["cases"] == 1
    again = app_client.post(f"{API}/clients", json=_client(phone="00 123 45 01"), headers=me.headers)
    assert again.status_code == 409 and again.json()["error"]["details"]["client_id"] == case["client_id"]
    # a second case for the same client is fine
    second = app_client.post(
        f"{API}/cases",
        json={
            "client_id": case["client_id"],
            "brand": "goforvisa",
            "direction": "study",
            "visa_country": "Польша",
            "visa_type": "студенческая",
        },
        headers=me.headers,
    )
    assert second.status_code == 201
    assert len(app_client.get(f"{API}/clients", headers=me.headers).json()["items"]) == 1
    nothing = app_client.get(f"{API}/clients/lookup", params={"phone": "90 12"}, headers=me.headers).json()
    assert nothing["match"] is None


def test_the_unique_index_stops_a_duplicate_even_past_the_check(
    app_client: TestClient, me: Device, data_dir: Path
) -> None:
    _case(app_client, me)
    with sqlite3.connect(data_dir / "jarvis.db") as connection:
        row = connection.execute("SELECT * FROM crm_clients").fetchone()
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute(
                "INSERT INTO crm_clients VALUES (?,?,?,?,?,?,?,?,?,?,?)", ("other-id", *row[1:])
            )
    connection.close()


# ---------------------------------------------------------------- stages and closing


def test_nine_stages_forward_and_back_with_history_and_the_decision(
    app_client: TestClient, me: Device
) -> None:
    case = _case(app_client, me)
    url = f"{API}/cases/{case['id']}/stage"
    for stage in range(2, 8):
        assert app_client.post(url, json={"stage": stage}, headers=me.headers).status_code == 200
    back = app_client.post(url, json={"stage": 5}, headers=me.headers)
    assert back.json()["stage"] == 5
    no_decision = app_client.post(url, json={"stage": 8}, headers=me.headers)
    assert no_decision.status_code == 422 and no_decision.json()["error"]["code"] == "crm_outcome_required"
    eight = app_client.post(url, json={"stage": 8, "outcome": "visa"}, headers=me.headers).json()
    assert eight["stage"] == 8 and eight["outcome"] == "visa"
    nine = app_client.post(url, json={"stage": 9}, headers=me.headers).json()  # the decision is kept
    assert nine["outcome"] == "visa"
    assert app_client.post(url, json={"stage": 10}, headers=me.headers).status_code == 422
    moves = [(e["from_stage"], e["to_stage"]) for e in nine["events"] if e["kind"] == "stage"]
    assert moves == [(1, 2), (2, 3), (3, 4), (4, 5), (5, 6), (6, 7), (7, 5), (5, 8), (8, 9)]
    assert nine["events"][0]["kind"] == "created" and all(
        e["ts"] and e["actor"] == "owner" for e in nine["events"]
    )


def test_closing_needs_a_reason_from_the_list_and_a_comment_for_other(
    app_client: TestClient, me: Device
) -> None:
    case = _case(app_client, me)
    url = f"{API}/cases/{case['id']}/close"
    assert app_client.post(url, json={"reason": "lost"}, headers=me.headers).status_code == 422
    other = app_client.post(url, json={"reason": "other"}, headers=me.headers)
    assert other.status_code == 422 and other.json()["error"]["details"]["field"] == "comment"
    app_client.post(f"{API}/cases/{case['id']}/stage", json={"stage": 3}, headers=me.headers)
    closed = app_client.post(url, json={"reason": "other", "comment": "тест"}, headers=me.headers).json()
    assert closed["closed"] and closed["close_reason"] == "other" and closed["closed_stage"] == 3
    assert closed["close_comment"] == "тест"
    assert app_client.get(f"{API}/cases", headers=me.headers).json()["items"] == []
    shown = app_client.get(f"{API}/cases", params={"closed": True}, headers=me.headers).json()["items"]
    assert [c["id"] for c in shown] == [case["id"]]
    blocked = app_client.post(f"{API}/cases/{case['id']}/stage", json={"stage": 4}, headers=me.headers)
    assert blocked.status_code == 409
    reopened = app_client.post(f"{API}/cases/{case['id']}/reopen", headers=me.headers).json()
    assert not reopened["closed"] and reopened["stage"] == 3
    for reason in cf.CLOSE_REASONS[:-1]:
        assert reason in ("expensive", "competitor", "embassy_refusal", "changed_mind", "no_answer")


def test_filters_by_brand_manager_stage_and_search(app_client: TestClient, me: Device) -> None:
    jokh = app_client.post(f"{API}/managers", json={"name": "Жохонгир"}, headers=me.headers).json()
    a = _case(app_client, me, manager_id=jokh["id"])
    b = _case(
        app_client, me, client=_client(name="Другой Клиент", phone="+998 00 123-45-02"), brand="goforvisa"
    )
    app_client.post(f"{API}/cases/{b['id']}/stage", json={"stage": 4}, headers=me.headers)

    def ids(**params: Any) -> list[str]:
        return [
            c["id"] for c in app_client.get(f"{API}/cases", params=params, headers=me.headers).json()["items"]
        ]

    assert ids(brand="dreams") == [a["id"]] and ids(brand="goforvisa") == [b["id"]]
    assert ids(manager_id=jokh["id"]) == [a["id"]] and ids(stage=4) == [b["id"]]
    assert ids(q="другой") == [b["id"]] and ids(q="1234502") == [b["id"]]
    assert a["manager_name"] == "Жохонгир"


def test_archive_only_no_delete(app_client: TestClient, me: Device) -> None:
    case = _case(app_client, me)
    archived = app_client.post(f"{API}/clients/{case['client_id']}/archive", headers=me.headers).json()
    assert archived["archived"] is True
    assert app_client.get(f"{API}/clients", headers=me.headers).json()["items"] == []
    assert (
        len(app_client.get(f"{API}/clients", params={"archived": True}, headers=me.headers).json()["items"])
        == 1
    )
    assert app_client.delete(f"{API}/clients/{case['client_id']}", headers=me.headers).status_code in (
        404,
        405,
    )
    # an archived client is still a duplicate
    again = app_client.post(f"{API}/clients", json=_client(), headers=me.headers)
    assert again.status_code == 409


# ---------------------------------------------------------------- payments, rate, debts


def test_payments_balance_and_the_consular_fee_apart(
    app_client: TestClient, me: Device, rates: FakeRates
) -> None:
    case = _case(app_client, me, price_minor=150000, price_currency="USD")
    today = _today().isoformat()
    pre = _pay(app_client, me, case["id"], amount_minor=50000)
    rest = _pay(app_client, me, case["id"], label="Остаток", amount_minor=12_000_000, currency="UZS")
    _pay(app_client, me, case["id"], kind="consular_fee", label="Консульский сбор", amount_minor=9000)
    pid = next(p["id"] for p in pre["payments"] if p["label"] == "Предоплата")
    got = app_client.post(
        f"{API}/payments/{pid}/receive", json={"received_date": today}, headers=me.headers
    ).json()
    assert rates.calls == []  # USD needs no rate
    totals = got["totals"]
    assert totals["received"] == {"USD": 50000} and totals["balance_minor"] == 100000
    assert totals["expected"] == {"UZS": 12_000_000} and totals["consular_expected"] == {"USD": 9000}
    rid = next(p["id"] for p in rest["payments"] if p["label"] == "Остаток")
    paid = app_client.post(
        f"{API}/payments/{rid}/receive", json={"received_date": today}, headers=me.headers
    ).json()
    row = next(p for p in paid["payments"] if p["id"] == rid)
    assert row["rate_source"] == "cbu" and row["usd_rate"] == "12071.14" and row["rate_date"] == today
    assert row["usd_minor"] == round(12_000_000 / 12071.14 * 100)
    assert paid["totals"]["received_usd_minor"] == 50000 + row["usd_minor"]
    assert paid["totals"]["consular_received"] == {}  # the fee is not DREAMS money


def test_no_rate_no_silent_old_rate(app_client: TestClient, me: Device, rates: FakeRates) -> None:
    """D-74 (1): if the rate cannot be got, the owner enters it; no older rate is used."""
    case = _case(app_client, me)
    yesterday = (_today() - timedelta(days=1)).isoformat()
    first = _pay(app_client, me, case["id"], amount_minor=1_000_000, currency="UZS")
    pid = first["payments"][0]["id"]
    # yesterday's rate is known...
    app_client.post(f"{API}/payments/{pid}/receive", json={"received_date": yesterday}, headers=me.headers)
    second = _pay(app_client, me, case["id"], label="Остаток", amount_minor=2_000_000, currency="UZS")
    sid = next(p["id"] for p in second["payments"] if p["label"] == "Остаток")
    # ...but today's cannot be got: refused, the payment stays expected
    rates.fail = True
    refused = app_client.post(
        f"{API}/payments/{sid}/receive", json={"received_date": _today().isoformat()}, headers=me.headers
    )
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "crm_rate_unavailable"
    assert refused.json()["error"]["details"]["date"] == _today().isoformat()
    case_now = app_client.get(f"{API}/cases/{case['id']}", headers=me.headers).json()
    assert next(p for p in case_now["payments"] if p["id"] == sid)["status"] == "expected"
    # entered by hand: kept and marked
    manual = app_client.post(
        f"{API}/payments/{sid}/receive",
        json={"received_date": _today().isoformat(), "rate": "12 100,5"},
        headers=me.headers,
    ).json()
    row = next(p for p in manual["payments"] if p["id"] == sid)
    assert row["rate_source"] == "manual" and row["usd_rate"] == "12100.5"
    assert any(e["action"] == "crm.rate.manual" for e in _journal(app_client, me))


def test_the_rate_is_fetched_once_per_day_and_never_for_the_future(
    app_client: TestClient, me: Device, rates: FakeRates
) -> None:
    case = _case(app_client, me)
    day = _today().isoformat()
    for label in ("A", "B"):
        _pay(app_client, me, case["id"], label=label, amount_minor=500_000, currency="UZS")
    pays = app_client.get(f"{API}/cases/{case['id']}", headers=me.headers).json()["payments"]
    for p in pays:
        app_client.post(f"{API}/payments/{p['id']}/receive", json={"received_date": day}, headers=me.headers)
    assert rates.calls == [("USD", day)]
    future = (_today() + timedelta(days=1)).isoformat()
    _pay(app_client, me, case["id"], label="C", amount_minor=500_000, currency="UZS")
    pid = next(
        p["id"]
        for p in app_client.get(f"{API}/cases/{case['id']}", headers=me.headers).json()["payments"]
        if p["label"] == "C"
    )
    refused = app_client.post(
        f"{API}/payments/{pid}/receive", json={"received_date": future}, headers=me.headers
    )
    assert refused.status_code == 422 and refused.json()["error"]["code"] == "crm_date_in_future"
    assert app_client.get(f"{API}/rates/{future}", headers=me.headers).status_code == 422
    assert (
        app_client.post(
            f"{API}/payments/{pid}/receive", json={"received_date": day, "rate": "0"}, headers=me.headers
        ).status_code
        == 422
    )


def test_a_received_rate_does_not_change_afterwards(
    app_client: TestClient, me: Device, rates: FakeRates
) -> None:
    case = _case(app_client, me)
    _pay(app_client, me, case["id"], amount_minor=1_000_000, currency="UZS")
    pid = app_client.get(f"{API}/cases/{case['id']}", headers=me.headers).json()["payments"][0]["id"]
    first = app_client.post(
        f"{API}/payments/{pid}/receive", json={"received_date": _today().isoformat()}, headers=me.headers
    ).json()
    usd = first["payments"][0]["usd_minor"]
    rates.rate = "99999"
    again = app_client.get(f"{API}/cases/{case['id']}", headers=me.headers).json()
    assert again["payments"][0]["usd_minor"] == usd
    edit = app_client.patch(f"{API}/payments/{pid}", json={"amount_minor": 5}, headers=me.headers)
    assert edit.status_code == 409  # undo «received» first


def test_parse_cbu_answer() -> None:
    good = [{"Ccy": "USD", "Nominal": "1", "Rate": "12118.67", "Date": "19.12.2026"}]
    assert parse_cbu(good, "USD", "2026-12-20") == Rate(Decimal("12118.67"), "2026-12-19")  # Sunday
    for bad in (
        [],
        {},
        [{"Ccy": "EUR", "Rate": "1", "Date": "19.12.2026"}],
        [{"Ccy": "USD", "Rate": "x", "Date": "19.12.2026"}],
    ):
        with pytest.raises(RateUnavailable):
            parse_cbu(bad, "USD", "2026-12-20")
    with pytest.raises(RateUnavailable):  # a rate set after the day asked for is another day's rate
        parse_cbu([{"Ccy": "USD", "Rate": "12000", "Date": "23.12.2026"}], "USD", "2026-12-20")


def test_debts_expected_and_consular_fees(app_client: TestClient, me: Device) -> None:
    case = _case(app_client, me)
    t = _today()
    _pay(
        app_client,
        me,
        case["id"],
        label="Остаток",
        amount_minor=12_000_000,
        currency="UZS",
        due_date=(t - timedelta(days=1)).isoformat(),
    )
    _pay(app_client, me, case["id"], label="Сегодня", amount_minor=100, due_date=t.isoformat())
    _pay(
        app_client,
        me,
        case["id"],
        label="Через неделю",
        amount_minor=10000,
        due_date=(t + timedelta(days=7)).isoformat(),
    )
    _pay(
        app_client,
        me,
        case["id"],
        kind="consular_fee",
        label="Сбор",
        amount_minor=9000,
        due_date=(t - timedelta(days=3)).isoformat(),
    )
    debts = app_client.get(f"{API}/debts", headers=me.headers).json()
    assert [d["label"] for d in debts["overdue"]] == ["Остаток"] and debts["overdue"][0]["days_overdue"] == 1
    assert debts["overdue"][0]["client_name"] == NAME
    assert [d["label"] for d in debts["upcoming"]] == ["Сегодня", "Через неделю"]  # due today is not late yet
    assert [d["label"] for d in debts["consular"]] == ["Сбор"]
    pid = debts["overdue"][0]["id"]
    app_client.post(
        f"{API}/payments/{pid}/receive", json={"received_date": t.isoformat()}, headers=me.headers
    )
    assert app_client.get(f"{API}/debts", headers=me.headers).json()["overdue"] == []
    app_client.post(f"{API}/cases/{case['id']}/close", json={"reason": "changed_mind"}, headers=me.headers)
    closed = app_client.get(f"{API}/debts", headers=me.headers).json()
    assert closed["upcoming"] == [] and closed["consular"] == []


def test_a_payment_not_yet_received_is_edited_or_deleted_with_history_and_journal(
    app_client: TestClient, me: Device
) -> None:
    """Owner 2026-12-24: 12 000 000 USD typed instead of UZS — fix it, or delete it; both leave a trace."""
    case = _case(app_client, me, price_minor=150_000, price_currency="USD")
    full = _pay(app_client, me, case["id"], label="Остаток", amount_minor=1_200_000_000, currency="USD")
    pid = full["payments"][0]["id"]
    fixed = app_client.patch(
        f"{API}/payments/{pid}", json={"amount_minor": 12_000_000, "currency": "UZS"}, headers=me.headers
    )
    assert fixed.status_code == 200, fixed.text
    payment = fixed.json()["payments"][0]
    assert (payment["amount_minor"], payment["currency"]) == (12_000_000, "UZS")
    event = fixed.json()["events"][-1]
    assert event["kind"] == "payment_updated"
    assert event["data"]["before"]["currency"] == "USD" and event["data"]["fields"] == [
        "amount_minor",
        "currency",
    ]
    # unchanged values: no new history line
    same = app_client.patch(f"{API}/payments/{pid}", json={"currency": "UZS"}, headers=me.headers).json()
    assert len(same["events"]) == len(fixed.json()["events"])

    second = _pay(app_client, me, case["id"], label="Ошибка", amount_minor=100)["payments"]
    wrong = next(p for p in second if p["label"] == "Ошибка")
    deleted = app_client.delete(f"{API}/payments/{wrong['id']}", headers=me.headers)
    assert deleted.status_code == 200, deleted.text
    assert [p["label"] for p in deleted.json()["payments"]] == ["Остаток"]
    assert deleted.json()["events"][-1]["kind"] == "payment_deleted"
    assert deleted.json()["events"][-1]["data"]["amount_minor"] == 100
    actions = [e["action"] for e in _journal(app_client, me)]
    assert "crm.payment.updated" in actions and "crm.payment.deleted" in actions

    # a received payment is neither edited nor deleted
    app_client.post(
        f"{API}/payments/{pid}/receive", json={"received_date": _today().isoformat()}, headers=me.headers
    )
    assert app_client.delete(f"{API}/payments/{pid}", headers=me.headers).status_code == 409
    assert (
        app_client.patch(f"{API}/payments/{pid}", json={"amount_minor": 5}, headers=me.headers).status_code
        == 409
    )
    assert app_client.delete(f"{API}/payments/nope", headers=me.headers).status_code == 404


def test_no_debt_when_the_case_is_paid_in_full_or_overpaid(app_client: TestClient, me: Device) -> None:
    """Owner 2026-12-24: an expected payment of a case already paid (balance 0 or less) is not a debt;
    a consular fee keeps its days overdue."""
    t = _today()
    case = _case(app_client, me, price_minor=150_000, price_currency="USD")
    late = (t - timedelta(days=2)).isoformat()
    _pay(app_client, me, case["id"], label="Вся сумма", amount_minor=150_000)
    _pay(app_client, me, case["id"], label="Лишний", amount_minor=50_000, due_date=late)
    _pay(app_client, me, case["id"], kind="consular_fee", label="Сбор", amount_minor=9000, due_date=late)
    debts = app_client.get(f"{API}/debts", headers=me.headers).json()
    assert [d["label"] for d in debts["overdue"]] == ["Лишний"]
    paid = next(
        p
        for p in app_client.get(f"{API}/cases/{case['id']}", headers=me.headers).json()["payments"]
        if p["label"] == "Вся сумма"
    )
    app_client.post(
        f"{API}/payments/{paid['id']}/receive", json={"received_date": t.isoformat()}, headers=me.headers
    )
    debts = app_client.get(f"{API}/debts", headers=me.headers).json()
    assert debts["overdue"] == [] and debts["upcoming"] == []
    assert [(d["label"], d["days_overdue"]) for d in debts["consular"]] == [("Сбор", 2)]


# ---------------------------------------------------------------- CG-1, encryption, Journal


@pytest.mark.parametrize(
    ("field", "text", "reason"),
    [
        ("note", "паспорт AB1234567", "passport"),
        ("note", "ПИНФЛ 31234567890123", "pinfl"),
        ("note", "карта 4111 1111 1111 1111", "card"),
        ("name", "Клиент AB1234567", "passport"),
    ],
)
def test_document_numbers_are_refused_and_journaled_without_text(
    app_client: TestClient, me: Device, field: str, text: str, reason: str
) -> None:
    response = app_client.post(f"{API}/clients", json=_client(**{field: text}), headers=me.headers)
    assert response.status_code == 422 and response.json()["error"]["details"] == {
        "field": field,
        "reason": reason,
    }
    rejected = [e for e in _journal(app_client, me) if e["action"] == "crm.rejected"]
    assert rejected and text not in str(rejected)
    assert app_client.get(f"{API}/clients", headers=me.headers).json()["items"] == []


def test_names_phones_and_notes_are_encrypted_on_disk(
    app_client: TestClient, me: Device, data_dir: Path
) -> None:
    case = _case(app_client, me, client=_client(note=NOTE))
    app_client.post(
        f"{API}/cases/{case['id']}/close",
        json={"reason": "other", "comment": "МЕТКА-КОММЕНТАРИЯ"},
        headers=me.headers,
    )
    db = data_dir / "jarvis.db"
    raw = db.read_bytes() + (
        db.with_name("jarvis.db-wal").read_bytes() if db.with_name("jarvis.db-wal").exists() else b""
    )
    for value in (NAME, "001234501", "123-45-01", "МЕТКА-ЗАМЕТКИ", "МЕТКА-КОММЕНТАРИЯ"):
        assert value.encode() not in raw
    with sqlite3.connect(db) as connection:
        row = connection.execute("SELECT name_enc, phone_enc, note_enc FROM crm_clients").fetchone()
    connection.close()
    assert all(str(v).startswith("v1:") for v in row)
    shown = app_client.get(f"{API}/clients/{case['client_id']}", headers=me.headers).json()
    assert shown["name"] == NAME and shown["phone"] == PHONE and shown["note"] == NOTE


def test_the_journal_has_no_names_or_phones(app_client: TestClient, me: Device) -> None:
    case = _case(app_client, me, client=_client(note=NOTE))
    app_client.post(f"{API}/cases/{case['id']}/stage", json={"stage": 2}, headers=me.headers)
    _pay(app_client, me, case["id"], amount_minor=50000)
    app_client.patch(
        f"{API}/clients/{case['client_id']}", json={"name": "Новое Имя Синтетическое"}, headers=me.headers
    )
    entries = _journal(app_client, me)
    actions = {e["action"] for e in entries}
    assert {
        "crm.client.created",
        "crm.case.created",
        "crm.case.stage",
        "crm.payment.created",
        "crm.client.updated",
    } <= actions
    text = str(entries)
    for value in (NAME, "Новое Имя", "001234501", "123-45-01", "МЕТКА-ЗАМЕТКИ"):
        assert value not in text
    stage = next(e for e in entries if e["action"] == "crm.case.stage")
    assert stage["data"] == {"from": 1, "to": 2}


def test_crm_is_owner_only_and_never_cached(app_client: TestClient, me: Device) -> None:
    assert app_client.get(f"{API}/cases").status_code == 401
    response = app_client.get(f"{API}/cases", headers=me.headers)
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    app_client.post("/api/v1/auth/lock", headers=me.headers)
    assert app_client.get(f"{API}/cases", headers=me.headers).status_code == 423


def test_crm_never_reaches_the_model_memory_or_offline_cache(
    app_client: TestClient, me: Device, factory: ScriptedFactory
) -> None:
    setup_chat(app_client, me, with_backup=False)
    _case(app_client, me, client=_client(note=NOTE))
    personal = next(
        w["id"]
        for w in app_client.get("/api/v1/workspaces", headers=me.headers).json()["items"]
        if w["kind"] == "personal"
    )
    conversation = new_conversation(app_client, me, personal)
    posted = send(app_client, me, personal, conversation, "Кто мои клиенты и какие у них долги?")
    wait_reply(app_client, me, personal, conversation, posted.json()["assistant_message_id"])
    wait_follow_up_done(app_client)
    sent = " ".join(str(r) for r in factory.requests("primary"))
    for value in (NAME, "001234501", "МЕТКА-ЗАМЕТКИ"):
        assert value not in sent
    snapshot = app_client.get("/api/v1/offline/snapshot", headers=me.headers)
    assert NAME not in snapshot.text and "crm" not in snapshot.text.lower()


# ---------------------------------------------------------------- the key: F-50 and restore


def test_f50_crm_data_without_memory_items_keeps_its_key(data_dir: Path, clock: FakeClock) -> None:
    store = MemorySecretStore()
    with TestClient(_app(data_dir, clock, store)) as client:
        me = pair_device(client, "Laptop")
        _case(client, me)
        token = me.device_token
    with sqlite3.connect(data_dir / "jarvis.db") as connection:
        assert connection.execute("SELECT count(*) FROM memory_items").fetchone()[0] == 0
    connection.close()

    lost = MemorySecretStore()  # the key is gone, only CRM data is encrypted
    with TestClient(_app(data_dir, clock, lost)) as client:
        assert lost.get(KEY_SECRET_NAME) is None  # no new key that would orphan the CRM data
        session = client.post("/api/v1/auth/session", json={"device_token": token, "pin": TEST_PIN}).json()
        headers = {"Authorization": f"Bearer {session['session_token']}"}
        locked = client.get(f"{API}/cases", headers=headers)
        assert locked.status_code == 503 and locked.json()["error"]["details"]["reason"] == "key_missing"


def test_restore_on_a_new_computer_brings_the_crm_and_its_key(
    data_dir: Path, tmp_path: Path, clock: FakeClock
) -> None:
    """D-74 (2): a backup with CRM data restored on an empty machine reads names and finds duplicates."""
    old = MemorySecretStore()
    with TestClient(_app(data_dir, clock, old)) as client:
        me = pair_device(client, "Laptop")
        case = _case(client, me, client=_client(note=NOTE))
        saved = client.put(
            "/api/v1/backups/password",
            json={"password": BACKUP_PASSWORD, "pin": TEST_PIN},
            headers=me.headers,
        )
        assert saved.status_code == 200, saved.text
        item = client.post("/api/v1/backups", headers=me.headers).json()
        token = me.device_token

    new_dir = tmp_path / "new-computer"
    (new_dir / "backups").mkdir(parents=True)
    (new_dir / "backups" / item["id"]).write_bytes((data_dir / "backups" / item["id"]).read_bytes())
    fresh = MemorySecretStore()
    fresh.set("backup.password", BACKUP_PASSWORD)
    backup.stage_restore(new_dir, item["id"], "setup")
    with TestClient(_app(new_dir, clock, fresh)) as client:
        assert fresh.get(KEY_SECRET_NAME) == old.get(KEY_SECRET_NAME)
        session = client.post("/api/v1/auth/session", json={"device_token": token, "pin": TEST_PIN}).json()
        headers = {"Authorization": f"Bearer {session['session_token']}"}
        shown = client.get(f"{API}/clients/{case['client_id']}", headers=headers).json()
        assert shown["name"] == NAME and shown["phone"] == PHONE and shown["note"] == NOTE
        found = client.get(f"{API}/clients/lookup", params={"phone": "00 123 45 01"}, headers=headers).json()
        assert found["match"]["id"] == case["client_id"]
