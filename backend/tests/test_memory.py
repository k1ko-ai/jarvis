"""Phase 3 memory: write pipeline, secret/CG-1 scan, dedupe, policy, retrieval, isolation,
vector stores and re-indexing. Service level, on a real SQLite file. Synthetic data only."""

from __future__ import annotations

import secrets
import sqlite3
import string
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.clock import new_id, now_iso
from app.db.engine import create_engine, create_sessionmaker, upgrade_database
from app.db.models import AuditEntry, MemoryEmbedding, MemoryItem, Workspace
from app.memory import keys, scan
from app.memory.crypto import KEY_SECRET_NAME, MemoryCipher, new_master_key
from app.memory.extract import Candidate, explicit_request, parse_candidates
from app.memory.service import DAILY_AUTO_LIMIT, MemoryService, format_block, query_words
from app.platform.secrets import MemorySecretStore
from tests.memory_helpers import HashEmbedder, OtherHashEmbedder

SYNTHETIC_CARD = "4111 1111 1111 1111"  # the standard Luhn-valid test number
SYNTHETIC_KEY = "sk-SYNTHETIC-memory-test-a1b2c3d4e5f6"
SYNTHETIC_PASSPORT = "AA1234567"
SYNTHETIC_PINFL = "31234567890123"


@dataclass
class Env:
    session: AsyncSession
    a: Workspace
    b: Workspace
    service: MemoryService
    db_path: Path
    cipher: MemoryCipher


def _workspace(name: str, pii: int = 0) -> Workspace:
    return Workspace(
        id=new_id(),
        name=name,
        kind="company",
        color="#000000",
        language="ru",
        currency="UZS",
        contains_client_pii=pii,
        archived=0,
        created_at=now_iso(),
    )


@pytest.fixture
async def env(tmp_path: Path) -> AsyncIterator[Env]:
    db_path = tmp_path / "memory.db"
    upgrade_database(db_path)
    engine = create_engine(db_path)
    maker = create_sessionmaker(engine)
    async with maker() as session:
        a, b = _workspace("A"), _workspace("B")
        session.add_all([a, b])
        await session.commit()
        cipher = MemoryCipher(new_master_key())
        yield Env(session, a, b, MemoryService(HashEmbedder(), cipher), db_path, cipher)
    await engine.dispose()


async def _write(env: Env, content: str, source: str = "user_explicit", ws: Workspace | None = None, **kw):  # type: ignore[no-untyped-def]
    result = await env.service.write(env.session, ws or env.a, Candidate(content=content, **kw), source)  # type: ignore[arg-type]
    await env.session.commit()
    return result


def _unique_words() -> str:
    """Three random letter-only words: no two texts look alike to HashEmbedder (5-letter stems).
    Letters only: random hex like "ab1234567" is rightly rejected as a passport number."""
    return " ".join("".join(secrets.choice(string.ascii_lowercase) for _ in range(8)) for _ in range(3))


# ---------------------------------------------------------------- explicit command


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Запомни, что отчёты для компании Альфа я делаю в Excel",
            "отчёты для компании Альфа я делаю в Excel",
        ),
        ("Джарвис, запомни: мой любимый цвет синий.", "мой любимый цвет синий"),
        ("запиши в память что встреча с бухгалтером по вторникам", "встреча с бухгалтером по вторникам"),
        ("Eslab qol: men kofeni shakarsiz ichaman", "men kofeni shakarsiz ichaman"),
        ("Mening tug'ilgan kunim 12 mart, eslab qol", "Mening tug'ilgan kunim 12 mart"),
        ("Remember that I prefer short answers", "I prefer short answers"),
        ("My office is on the 3rd floor, remember this.", "My office is on the 3rd floor"),
    ],
)
def test_explicit_remember_in_three_languages(text: str, expected: str) -> None:
    assert explicit_request(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Ты помнишь, какой у меня любимый цвет?",
        "What do you remember about me?",
        "I can't remember the password policy",
        "Напомни завтра позвонить",
        "Запомни",
    ],
)
def test_not_an_explicit_request(text: str) -> None:
    assert explicit_request(text) is None


def test_parse_candidates_is_strict_about_shape() -> None:
    raw = (
        'Here: [{"content": "Отчёты для компании Альфа делаются в Excel", "kind": "preference", '
        '"category": "business", "subject": "Alpha reports", "confidence": 0.9, "importance": 4, '
        '"valid_until": "2027-01-31"}, {"content": "x"}, {"kind": "fact"}, '
        '{"content": "Владелец живёт в Ташкенте", "kind": "bogus", "confidence": "high"}]'
    )
    found = parse_candidates(raw)
    assert len(found) == 1
    assert found[0].kind == "preference" and found[0].subject == "alpha reports"
    assert found[0].valid_until == "2027-01-31T23:59:59Z"
    assert parse_candidates("[]") == [] and parse_candidates("nothing to keep") == []


# ---------------------------------------------------------------- secret and CG-1 scan (acceptance 6)


@pytest.mark.parametrize(
    "text",
    [
        f"Мой ключ OpenAI {SYNTHETIC_KEY}",
        f"Карта для оплаты {SYNTHETIC_CARD}",
        "password=Synthetic-Pass-9931",
        "Токен Bearer abcDEF123456ghiJKL789",
        "Пароль от почты: Synthetic-Pass-9931",
        "мой пин-код: 4821",
        "Pochta paroli — Sintetik2024",
        "my email password is Synthetic-Pass-9931",
    ],
)
async def test_secrets_are_never_stored(env: Env, text: str) -> None:
    result = await _write(env, text)
    assert result.action == "rejected_secret"
    assert await env.session.scalar(select(func.count()).select_from(MemoryItem)) == 0
    entry = await env.session.scalar(select(AuditEntry).where(AuditEntry.action == "memory.rejected"))
    assert entry is not None
    with sqlite3.connect(env.db_path) as connection:
        dump = "\n".join(connection.iterdump())
    assert SYNTHETIC_KEY not in dump and SYNTHETIC_CARD not in dump and "Synthetic-Pass-9931" not in dump


@pytest.mark.parametrize(
    "text",
    [f"Паспорт клиента {SYNTHETIC_PASSPORT}", f"ПИНФЛ {SYNTHETIC_PINFL}", "Паспорт клиента [PASSPORT]"],
)
async def test_client_identifiers_are_never_stored(env: Env, text: str) -> None:
    assert (await _write(env, text)).action == "rejected_client_data"
    assert await env.session.scalar(select(func.count()).select_from(MemoryItem)) == 0


def test_clean_text_passes_the_scan() -> None:
    assert scan.rejection_reason("Отчёты для компании Альфа делаются в Excel, валюта UZS") is None
    assert scan.rejection_reason("Meeting at 10:30 on 2026-12-08, room 4") is None


# ---------------------------------------------------------------- write, dedupe, policy


async def test_explicit_write_is_active_with_vector_fts_and_audit(env: Env) -> None:
    result = await _write(env, "Отчёты для компании Альфа делаю в Excel")
    assert result.action == "created" and result.item is not None
    item = result.item
    assert (item.status, item.source_type, item.confidence) == ("active", "user_explicit", 1.0)
    assert item.embedding_model == HashEmbedder.name
    embedding = await env.session.get(MemoryEmbedding, item.id)
    assert embedding is not None and embedding.dim == 256
    with sqlite3.connect(env.db_path) as connection:
        rows = connection.execute("SELECT item_id, tokens FROM memory_fts").fetchall()
    assert [r[0] for r in rows] == [item.id]
    assert "Альфа" not in rows[0][1] and "excel" not in rows[0][1].lower()  # blind tokens only
    audit = await env.session.scalar(select(AuditEntry).where(AuditEntry.action == "memory.write"))
    assert audit is not None and audit.target == item.id


async def test_same_fact_twice_is_not_duplicated(env: Env) -> None:
    first = await _write(env, "Мой любимый цвет синий")
    second = await _write(env, "мой любимый цвет — синий!")
    assert second.action == "duplicate" and second.item is not None and second.item.id == first.item.id  # type: ignore[union-attr]
    assert second.item.access_count == 1
    assert await env.session.scalar(select(func.count()).select_from(MemoryItem)) == 1


LONG = (
    "Склад компании Альфа находится в Ташкенте на улице Навои рядом с метро, "
    "работает с понедельника по пятницу с девяти утра до шести вечера без перерыва"
)


async def test_refinement_without_a_judge_supersedes_for_explicit(env: Env) -> None:
    old = await _write(env, LONG)
    new = await _write(env, LONG + " кроме праздников")
    assert new.action == "superseded" and new.replaced_id == old.item.id  # type: ignore[union-attr]
    await env.session.refresh(old.item)
    assert old.item.status == "superseded"  # type: ignore[union-attr]
    assert new.item.supersedes_id == old.item.id  # type: ignore[union-attr]


async def test_near_duplicate_from_a_guess_waits_for_review(env: Env) -> None:
    old = await _write(env, LONG)
    new = await _write(env, LONG + " кроме праздников", source="user_implicit", confidence=0.95)
    assert new.action == "pending_review"
    await env.session.refresh(old.item)
    assert old.item.status == "active"  # type: ignore[union-attr]


@pytest.mark.parametrize(
    ("source", "confidence", "status"),
    [
        ("user_implicit", 0.9, "active"),
        ("user_implicit", 0.6, "pending_review"),
        ("web", 1.0, "pending_review"),
        ("document", 1.0, "pending_review"),
        ("task_result", 0.5, "active"),
    ],
)
async def test_policy(env: Env, source: str, confidence: float, status: str) -> None:
    result = await _write(
        env, "Поставщик бумаги для офиса компания Бета", source=source, confidence=confidence
    )
    assert result.item is not None and result.item.status == status


async def test_daily_limit_for_automatic_writes(env: Env) -> None:
    for _ in range(DAILY_AUTO_LIMIT):
        text = f"Факт {_unique_words()}"
        result = await _write(env, text, source="user_implicit", confidence=0.9)
        assert result.action == "created" and result.item is not None and result.item.status == "active"
    over = await _write(env, "Ещё один синтетический факт про склад", source="user_implicit", confidence=0.9)
    assert over.item is not None and over.item.status == "pending_review"
    explicit = await _write(env, "Явный факт владельца сверх лимита")
    assert explicit.item is not None and explicit.item.status == "active"  # the limit is for automatic writes


# ---------------------------------------------------------------- retrieval and isolation (acceptance 2)


async def test_search_finds_by_words_and_scopes_to_workspace(env: Env) -> None:
    mine = await _write(env, "Отчёты для компании Альфа делаю в Excel, валюта UZS")
    await _write(env, "Отчёты для компании Альфа делаю в Google Sheets", ws=env.b)
    hits = await env.service.search(env.session, env.a.id, "в каком формате отчёты для Альфы?")
    assert [h.item.id for h in hits] == [mine.item.id]  # type: ignore[union-attr]
    assert hits[0].item.access_count == 1
    with pytest.raises(ValueError):
        await env.service.search(env.session, "", "отчёты")


async def test_search_skips_inactive_and_expired(env: Env) -> None:
    pending = await _write(env, "Возможно второй филиал в Самарканде", source="user_implicit", confidence=0.5)
    expired = await _write(env, "Акция на доставку филиал до конца года", valid_until="2020-01-01T00:00:00Z")
    deleted = await _write(env, "Старый адрес филиала на Чиланзаре")
    deleted.item.status = "deleted"  # type: ignore[union-attr]
    await env.session.commit()
    assert pending.item.status == "pending_review"  # type: ignore[union-attr]
    assert expired.item is not None
    assert await env.service.search(env.session, env.a.id, "филиал") == []


async def test_unrelated_query_returns_nothing(env: Env) -> None:
    await _write(env, "Мой любимый цвет синий")
    assert await env.service.search(env.session, env.a.id, "сколько стоит доставка") == []


async def test_mmr_and_budget_limit_the_block(env: Env) -> None:
    for _ in range(30):
        await _write(env, f"Проект Гамма: этап {_unique_words()} закрыт " + "подробности " * 30)
    hits = await env.service.search(env.session, env.a.id, "проект Гамма этап", budget_tokens=500)
    assert hits and sum(len(h.item.content) // 3 + 13 for h in hits) <= 500
    block = format_block(hits)
    assert block.startswith("<memory>\n[fact, ") and ", user_explicit, conf 1.0] Проект Гамма" in block
    assert block.endswith("</memory>")


def test_query_words_drop_question_words() -> None:
    assert query_words("Где мой склад? What is the Alpha warehouse? Qayerda ombor?") == [
        "склад",
        "alpha",
        "warehouse",
        "ombor",
    ]
    assert query_words("а и в") == []


# ---------------------------------------------------------------- encryption at rest (D-15)


async def test_nothing_readable_reaches_the_database_file(env: Env) -> None:
    secret_words = ("Малика", "Чиланзар", "Kapitalbank", "peanuts")
    for text in (
        "Дочь владельца зовут Малика",
        "Офис на Чиланзаре, третий этаж",
        "Asosiy bank Kapitalbank",
        "The owner is allergic to peanuts",
    ):
        await _write(env, text, subject="private subject")
    item = (await env.service.search(env.session, env.a.id, "как зовут дочь?"))[0].item
    item.status = "outdated"  # a flush of a loaded (decrypted) item must not write plaintext back
    await env.session.commit()
    await env.session.close()
    raw = env.db_path.read_bytes() + (
        env.db_path.with_name(env.db_path.name + "-wal").read_bytes()
        if env.db_path.with_name(env.db_path.name + "-wal").exists()
        else b""
    )
    for word in (*secret_words, "private subject"):
        assert word.encode() not in raw and word.lower().encode() not in raw
    with sqlite3.connect(env.db_path) as connection:
        contents = [r[0] for r in connection.execute("SELECT content FROM memory_items")]
    assert all(c.startswith("v1:") for c in contents)


async def test_search_and_read_back_decrypt(env: Env) -> None:
    written = await _write(env, "Встреча с бухгалтером по вторникам", subject="accountant")
    hits = await env.service.search(env.session, env.a.id, "когда встреча с бухгалтером?")
    assert [h.item.content for h in hits] == ["Встреча с бухгалтером по вторникам"]
    assert hits[0].item.subject == "accountant"
    workspace_id, item_id = env.a.id, written.item.id  # type: ignore[union-attr]
    env.session.expire_all()  # reload from the row: ciphertext again, decrypted on read
    again = await env.service.get(env.session, workspace_id, item_id)
    assert again is not None and again.content == "Встреча с бухгалтером по вторникам"


async def test_another_key_cannot_read_and_locks(env: Env) -> None:
    await _write(env, "Мой любимый цвет синий")
    other = MemoryService(HashEmbedder(), MemoryCipher(new_master_key()))
    with pytest.raises(Exception):  # noqa: B017 (DecryptError surfaces from the store)
        await other.search(env.session, env.a.id, "любимый цвет")

    store = MemorySecretStore()
    store.set(KEY_SECRET_NAME, new_master_key())
    cipher, reason = await keys.load_cipher(env.session, store)
    assert cipher is None and reason == "key_mismatch"


async def test_key_is_created_once_and_never_replaced(env: Env) -> None:
    store = MemorySecretStore()
    cipher, reason = await keys.load_cipher(env.session, store)  # empty memory: a key is created
    assert cipher is not None and reason is None
    key = store.get(KEY_SECRET_NAME)
    service = MemoryService(HashEmbedder(), cipher)
    await service.write(env.session, env.a, Candidate(content="Склад в Ташкенте"), "user_explicit")
    await env.session.commit()

    again, _ = await keys.load_cipher(env.session, store)
    assert again is not None and store.get(KEY_SECRET_NAME) == key

    lost = MemorySecretStore()  # memory exists but the key is gone: locked, nothing created
    cipher, reason = await keys.load_cipher(env.session, lost)
    assert cipher is None and reason == "key_missing" and lost.get(KEY_SECRET_NAME) is None
    locked = MemoryService(HashEmbedder(), None, lock_reason=reason)
    assert (await locked.write(env.session, env.a, Candidate(content="x y z"), "user_explicit")).action == (
        "unavailable"
    )
    assert await locked.search(env.session, env.a.id, "склад") == []
    assert locked.status()["available"] is False


# ---------------------------------------------------------------- vectors and re-index


async def test_reindex_after_model_change_and_missing_vectors(env: Env) -> None:
    await _write(env, "Мой любимый цвет синий")
    plain = MemoryService(None, env.cipher)
    await plain.write(env.session, env.a, Candidate(content="Склад в Ташкенте"), "user_explicit")
    await env.session.commit()

    switched = MemoryService(OtherHashEmbedder(), env.cipher)
    assert await switched.reindex(env.session) == 2
    models = set((await env.session.scalars(select(MemoryEmbedding.model))).all())
    assert models == {OtherHashEmbedder.name}
    assert await switched.reindex(env.session) == 0
    assert await switched.search(env.session, env.a.id, "любимый цвет")


async def test_full_text_only_when_no_embedder(env: Env) -> None:
    plain = MemoryService(None, env.cipher)
    await plain.write(
        env.session, env.a, Candidate(content="Отчёты для компании Альфа в Excel"), "user_explicit"
    )
    await env.session.commit()
    again = await plain.write(
        env.session, env.a, Candidate(content="Отчёты для компании Альфа в Excel."), "user_explicit"
    )
    assert again.action == "duplicate"
    hits = await plain.search(env.session, env.a.id, "отчёты Альфа")
    assert len(hits) == 1 and hits[0].similarity is None
    assert plain.status()["embedder"] == "off" and plain.status()["vector_store"] == "numpy-encrypted"


async def test_a_profile_without_memory_items_keeps_its_key(env: Env) -> None:
    """F-50: the key check looks at every encrypted table, not only the memory items.

    A lost key with an encrypted profile (and no memory items) must lock, never create a new key
    that would leave the profile unreadable; a different key is a mismatch; the right key works.
    """
    from app.db.models import ProfileVersion

    store = MemorySecretStore()
    key = new_master_key()
    store.set(KEY_SECRET_NAME, key)
    cipher = MemoryCipher(key)
    row = ProfileVersion(
        id=new_id(),
        profile="owner",
        version=1,
        status="active",
        fields_enc="",
        source="settings",
        created_at=now_iso(),
        decided_at=now_iso(),
    )
    row.fields_enc = cipher.encrypt_text('{"name": "Синтетический владелец"}', row.id) or ""
    env.session.add(row)
    await env.session.commit()
    assert await env.session.scalar(select(func.count()).select_from(MemoryItem)) == 0

    lost = MemorySecretStore()
    locked, reason = await keys.load_cipher(env.session, lost)
    assert locked is None and reason == "key_missing" and lost.get(KEY_SECRET_NAME) is None

    other = MemorySecretStore()
    other.set(KEY_SECRET_NAME, new_master_key())
    locked, reason = await keys.load_cipher(env.session, other)
    assert locked is None and reason == "key_mismatch"

    ok, reason = await keys.load_cipher(env.session, store)
    assert ok is not None and reason is None and store.get(KEY_SECRET_NAME) == key
