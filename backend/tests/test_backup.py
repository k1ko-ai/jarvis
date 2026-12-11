"""Phase 3 backups (D-17): encrypted file format, wrong password, verification, rotation,
pre-migration copy, the API with a write-only password, and the backup → restore round trip
(acceptance 7), including a restore on a "new computer" that has no memory key yet.
Synthetic data only; the backup password here is a test value."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.db.engine import upgrade_database
from app.main import create_app
from app.memory.crypto import KEY_SECRET_NAME
from app.ops import backup
from app.platform.secrets import MemorySecretStore
from app.services import backups as backup_service
from tests.conftest import TEST_PIN, Device, FakeClock, make_settings, pair_device

TEST_PASSWORD = "synthetic-backup-pass-42"
BUSINESS_TABLES = (
    "tasks",
    "projects",
    "memory_items",
    "memory_embeddings",
    "memory_fts",
    "workspaces",
    "devices",
)


def _counts(database: Path, tables: tuple[str, ...] = BUSINESS_TABLES) -> dict[str, int]:
    with sqlite3.connect(database) as connection:
        result = {t: connection.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in tables}  # noqa: S608
    connection.close()
    return result


@pytest.fixture
def secrets() -> MemorySecretStore:
    return MemorySecretStore()


def _app(data_dir: Path, clock: FakeClock, secrets: MemorySecretStore) -> Any:
    return create_app(make_settings(data_dir), secret_store=secrets, clock=clock, embedder=None)


@pytest.fixture
def client(data_dir: Path, clock: FakeClock, secrets: MemorySecretStore) -> Iterator[TestClient]:
    with TestClient(_app(data_dir, clock, secrets)) as test_client:
        yield test_client


@pytest.fixture
def me(client: TestClient) -> Device:
    return pair_device(client, "Laptop")


def _ws(client: TestClient, me: Device) -> str:
    items = client.get("/api/v1/workspaces", headers=me.headers).json()["items"]
    return str(next(w["id"] for w in items if w["kind"] == "personal"))


def _set_password(client: TestClient, me: Device) -> None:
    response = client.put(
        "/api/v1/backups/password", json={"password": TEST_PASSWORD, "pin": TEST_PIN}, headers=me.headers
    )
    assert response.status_code == 200, response.text


def _seed(client: TestClient, me: Device) -> str:
    ws = _ws(client, me)
    headers = {**me.headers, "X-Workspace-Id": ws}
    assert (
        client.post("/api/v1/tasks", json={"title": "Синтетическая задача"}, headers=headers).status_code
        == 201
    )
    added = client.post("/api/v1/memory", json={"content": "Любимый чай зелёный"}, headers=headers)
    assert added.status_code == 201, added.text
    return ws


# ---------------------------------------------------------------- file format


def test_backup_file_is_encrypted_and_opens_only_with_its_password(tmp_path: Path) -> None:
    database = tmp_path / "jarvis.db"
    upgrade_database(database)
    item = backup.create(
        database, tmp_path / "b", TEST_PASSWORD, kind="manual", app_version="t", memory_key="KEY-synthetic"
    )
    raw = (tmp_path / "b" / item.id).read_bytes()
    assert raw.startswith(backup.MAGIC)
    assert b"SQLite format" not in raw and b"KEY-synthetic" not in raw and b"alembic_version" not in raw

    opened = backup.open_backup(tmp_path / "b" / item.id, TEST_PASSWORD)
    assert opened.database.startswith(b"SQLite format 3")
    assert opened.secrets == {"memory.key": "KEY-synthetic"}
    assert opened.manifest["schema_revision"] == "0004_phase3m_mobile"
    assert opened.manifest["counts"]["alembic_version"] == 1

    with pytest.raises(backup.WrongPassword) as wrong:
        backup.open_backup(tmp_path / "b" / item.id, "not-the-right-password")
    assert wrong.value.code == "backup_wrong_password" and "Wrong backup password" in wrong.value.message


def test_a_changed_header_or_body_is_refused(tmp_path: Path) -> None:
    database = tmp_path / "jarvis.db"
    upgrade_database(database)
    item = backup.create(
        database, tmp_path / "b", TEST_PASSWORD, kind="manual", app_version="t", memory_key=None
    )
    path = tmp_path / "b" / item.id
    data = bytearray(path.read_bytes())
    data[-5] ^= 1  # flip one bit of the ciphertext
    path.write_bytes(bytes(data))
    with pytest.raises(backup.BackupError):
        backup.open_backup(path, TEST_PASSWORD)
    path.write_bytes(b"not a backup")
    with pytest.raises(backup.BackupError) as invalid:
        backup.open_backup(path, TEST_PASSWORD)
    assert invalid.value.code == "backup_invalid"


def test_verify_records_the_result(tmp_path: Path) -> None:
    database = tmp_path / "jarvis.db"
    upgrade_database(database)
    item = backup.create(
        database, tmp_path / "b", TEST_PASSWORD, kind="daily", app_version="t", memory_key=None
    )
    checked = backup.verify(tmp_path / "b" / item.id, TEST_PASSWORD)
    assert checked.verified is True and checked.error is None
    assert backup.list_backups(tmp_path / "b")[0].verified is True
    assert not any(
        p.name.startswith(".tmp") for p in (tmp_path / "b").iterdir()
    )  # nothing decrypted left behind


def test_rotation_keeps_7_daily_4_weekly_6_monthly_and_30_days_of_special_copies() -> None:
    now = datetime(2026, 12, 7, 12, tzinfo=UTC)
    names = [f"jarvis-{now - timedelta(days=d):%Y%m%d}-030000-daily.jbak" for d in range(200)]
    names += [f"jarvis-{now - timedelta(days=d):%Y%m%d}-120000-pre_restore.jbak" for d in (1, 40)]
    names += [
        f"pre-migration-{now - timedelta(days=d):%Y%m%d}-010000-0002_phase2_chat.db" for d in (2, 31, 90)
    ]
    names += ["notes.txt"]
    victims = set(backup.rotation_victims(names, now))
    kept = [n for n in names if n not in victims and n != "notes.txt"]
    daily = [n for n in kept if n.endswith("daily.jbak")]
    assert len(daily) <= 7 + 4 + 6 and len(daily) >= 7 + 3 + 4  # periods overlap at their edges
    assert all(f"jarvis-{now - timedelta(days=d):%Y%m%d}-030000-daily.jbak" in daily for d in range(7))
    assert "jarvis-20261206-120000-pre_restore.jbak" in kept
    assert not any("pre_restore" in n and "2026102" in n for n in kept)  # 40 days old
    assert [n for n in kept if n.startswith("pre-migration")] == [
        f"pre-migration-{now - timedelta(days=2):%Y%m%d}-010000-0002_phase2_chat.db"
    ]
    assert "notes.txt" not in victims  # only JARVIS's own files are touched


def test_newest_special_copy_is_kept_even_when_old() -> None:
    now = datetime(2026, 12, 7, tzinfo=UTC)
    assert backup.rotation_victims(["pre-migration-20260101-000000-0001_phase1_core.db"], now) == []


def test_pre_migration_copy_is_made_only_when_a_migration_is_pending(tmp_path: Path) -> None:
    database = tmp_path / "jarvis.db"
    upgrade_database(database, "0002_phase2_chat")
    copy = backup.pre_migration_copy(database, tmp_path / "b", "0004_phase3m_mobile")
    assert copy is not None and copy.name.endswith("-0002_phase2_chat.db")
    with sqlite3.connect(copy) as connection:
        assert backup.schema_revision(connection) == "0002_phase2_chat"
    connection.close()
    upgrade_database(database)
    assert backup.pre_migration_copy(database, tmp_path / "b", "0004_phase3m_mobile") is None
    assert backup.pre_migration_copy(tmp_path / "missing.db", tmp_path / "b", "x") is None


def test_startup_copies_the_database_before_migrating(
    data_dir: Path, clock: FakeClock, secrets: MemorySecretStore
) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    upgrade_database(data_dir / "jarvis.db", "0002_phase2_chat")
    with TestClient(_app(data_dir, clock, secrets)):
        pass
    copies = [p.name for p in (data_dir / "backups").iterdir()]
    assert (
        len(copies) == 1
        and copies[0].startswith("pre-migration-")
        and copies[0].endswith("0002_phase2_chat.db")
    )


def test_daily_is_due_once_per_day() -> None:
    now = datetime(2026, 12, 7, 12, tzinfo=UTC)
    today = backup.BackupInfo("x", "daily", "2026-12-07T11:00:00Z", 1, verified=True)
    unverified = backup.BackupInfo("y", "manual", "2026-12-07T11:00:00Z", 1, verified=False)
    restore = backup.BackupInfo("z", "pre_restore", "2026-12-07T11:00:00Z", 1, verified=True)
    assert backup_service.due_daily([today], now) is False
    assert backup_service.due_daily([unverified, restore], now) is True
    assert backup_service.due_daily([], now) is True


# ---------------------------------------------------------------- API


def test_password_is_write_only_and_needs_the_pin(
    client: TestClient, me: Device, secrets: MemorySecretStore
) -> None:
    status = client.get("/api/v1/backups", headers=me.headers).json()
    assert status["password_set"] is False and status["items"] == [] and status["stale"] is True
    refused = client.post("/api/v1/backups", headers=me.headers)
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "backup_password_not_set"

    wrong_pin = client.put(
        "/api/v1/backups/password", json={"password": TEST_PASSWORD, "pin": "000000"}, headers=me.headers
    )
    assert wrong_pin.status_code == 401
    short = client.put(
        "/api/v1/backups/password", json={"password": "short", "pin": TEST_PIN}, headers=me.headers
    )
    assert short.status_code == 422
    _set_password(client, me)
    status = client.get("/api/v1/backups", headers=me.headers)
    assert status.json()["password_set"] is True and TEST_PASSWORD not in status.text
    assert secrets.get("backup.password") == TEST_PASSWORD
    # the generic secrets API cannot read, list or replace it
    listed = client.get("/api/v1/secrets", headers=me.headers).text
    assert "backup.password" not in listed


def test_manual_backup_is_verified_and_audited(client: TestClient, me: Device, data_dir: Path) -> None:
    _seed(client, me)
    _set_password(client, me)
    created = client.post("/api/v1/backups", headers=me.headers)
    assert created.status_code == 201, created.text
    item = created.json()
    assert item["verified"] is True and item["kind"] == "manual" and item["counts"]["memory_items"] == 1
    status = client.get("/api/v1/backups", headers=me.headers).json()
    assert [i["id"] for i in status["items"]] == [item["id"]] and status["stale"] is False

    again = client.post(f"/api/v1/backups/{item['id']}/verify", json={}, headers=me.headers)
    assert again.status_code == 200 and again.json()["verified"] is True
    with sqlite3.connect(data_dir / "jarvis.db") as connection:
        actions = [r[0] for r in connection.execute("SELECT action FROM audit_log")]
    assert "backup.create" in actions and "backup.password" in actions


def test_wrong_password_gives_a_clear_error(client: TestClient, me: Device) -> None:
    """Acceptance 7, second half."""
    _set_password(client, me)
    item = client.post("/api/v1/backups", headers=me.headers).json()
    response = client.post(
        f"/api/v1/backups/{item['id']}/verify", json={"password": "someone-elses-pass"}, headers=me.headers
    )
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "backup_wrong_password" and "Wrong backup password" in error["message"]


def test_backup_ids_cannot_escape_the_folder(client: TestClient, me: Device) -> None:
    _set_password(client, me)
    for bad in ("..%2Fjarvis.db", "jarvis.db", "jarvis-20261207-000000-manual.jbak"):
        response = client.post(f"/api/v1/backups/{bad}/verify", json={}, headers=me.headers)
        assert response.status_code in (404, 405), bad  # 405: the router rejects the decoded path


def test_restore_needs_the_pin(client: TestClient, me: Device, data_dir: Path) -> None:
    _set_password(client, me)
    item = client.post("/api/v1/backups", headers=me.headers).json()
    refused = client.post(f"/api/v1/backups/{item['id']}/restore", json={"pin": "000000"}, headers=me.headers)
    assert refused.status_code == 401
    assert backup.pending_restore(data_dir) is None
    staged = client.post(f"/api/v1/backups/{item['id']}/restore", json={"pin": TEST_PIN}, headers=me.headers)
    assert staged.status_code == 202 and staged.json()["restart_required"] is True
    assert client.get("/api/v1/backups", headers=me.headers).json()["pending_restore"]["backup"] == item["id"]
    assert client.delete("/api/v1/backups/restore", headers=me.headers).json() == {"cancelled": True}
    assert backup.pending_restore(data_dir) is None


def test_backup_restore_round_trip_preserves_all_counts(
    data_dir: Path, clock: FakeClock, secrets: MemorySecretStore
) -> None:
    """Acceptance 7: data after a restore equals the backup; the replaced state is kept."""
    with TestClient(_app(data_dir, clock, secrets)) as client:
        me = pair_device(client, "Laptop")
        ws = _seed(client, me)
        _set_password(client, me)
        item = client.post("/api/v1/backups", headers=me.headers).json()
        expected = _counts(data_dir / "jarvis.db")
        # changes after the backup that the restore must undo
        headers = {**me.headers, "X-Workspace-Id": ws}
        client.post("/api/v1/tasks", json={"title": "Задача после бэкапа"}, headers=headers)
        client.post("/api/v1/memory", json={"content": "Факт после бэкапа"}, headers=headers)
        assert _counts(data_dir / "jarvis.db") != expected
        staged = client.post(
            f"/api/v1/backups/{item['id']}/restore", json={"pin": TEST_PIN}, headers=me.headers
        )
        assert staged.status_code == 202
        token = me.device_token

    with TestClient(_app(data_dir, clock, secrets)) as client:  # the restart applies it
        assert _counts(data_dir / "jarvis.db") == expected
        session = client.post("/api/v1/auth/session", json={"device_token": token, "pin": TEST_PIN})
        me = Device(me.device_id, token, session.json()["session_token"])
        system = client.get("/api/v1/system/status", headers=me.headers).json()
        assert system["kill_switch"]["active"] is True  # safe mode until the owner checks the data
        status = client.get("/api/v1/backups", headers=me.headers).json()
        assert status["last_restore"]["ok"] is True and status["pending_restore"] is None
        kinds = sorted(i["kind"] for i in status["items"])
        assert kinds == ["manual", "pre_restore"]  # the replaced state is kept, encrypted
        pre = next(i for i in status["items"] if i["kind"] == "pre_restore")
        assert pre["verified"] is True  # F-5: checked like any other copy
        memory = client.get("/api/v1/memory", headers={**me.headers, "X-Workspace-Id": ws}).json()
        assert [i["content"] for i in memory["items"]] == ["Любимый чай зелёный"]


def test_restore_on_a_new_computer_brings_the_memory_key(
    data_dir: Path, tmp_path: Path, clock: FakeClock
) -> None:
    old = MemorySecretStore()
    with TestClient(_app(data_dir, clock, old)) as client:
        me = pair_device(client, "Laptop")
        ws = _seed(client, me)
        _set_password(client, me)
        item = client.post("/api/v1/backups", headers=me.headers).json()
        token = me.device_token

    new_dir = tmp_path / "new-computer"
    (new_dir / "backups").mkdir(parents=True)
    (new_dir / "backups" / item["id"]).write_bytes((data_dir / "backups" / item["id"]).read_bytes())
    fresh = MemorySecretStore()
    fresh.set("backup.password", TEST_PASSWORD)  # the owner types it on the new computer
    backup.stage_restore(new_dir, item["id"], "setup")
    with TestClient(_app(new_dir, clock, fresh)) as client:
        assert fresh.get(KEY_SECRET_NAME) == old.get(KEY_SECRET_NAME)
        session = client.post("/api/v1/auth/session", json={"device_token": token, "pin": TEST_PIN})
        me = Device(me.device_id, token, session.json()["session_token"])
        memory = client.get("/api/v1/memory", headers={**me.headers, "X-Workspace-Id": ws})
        assert memory.status_code == 200 and [i["content"] for i in memory.json()["items"]] == [
            "Любимый чай зелёный"
        ]


class _ReadOnlyStore(MemorySecretStore):
    """Like the env backend on Linux hosts: values come from JARVIS_SECRET_* and cannot be set."""

    backend = "env"
    writable = False

    def set(self, name: str, value: str) -> None:
        raise AssertionError(f"a read-only store must not be written ({name})")


@pytest.mark.parametrize("same_key", [True, False])
def test_restore_into_a_read_only_secret_store(
    data_dir: Path, tmp_path: Path, clock: FakeClock, same_key: bool
) -> None:
    """Phase 3M portability: a host whose secrets are environment variables can restore."""
    old = MemorySecretStore()
    with TestClient(_app(data_dir, clock, old)) as client:
        me = pair_device(client, "Laptop")
        ws = _seed(client, me)
        _set_password(client, me)
        item = client.post("/api/v1/backups", headers=me.headers).json()
        token = me.device_token

    new_dir = tmp_path / "linux-host"
    (new_dir / "backups").mkdir(parents=True)
    (new_dir / "backups" / item["id"]).write_bytes((data_dir / "backups" / item["id"]).read_bytes())
    fresh = _ReadOnlyStore()
    MemorySecretStore.set(fresh, "backup.password", TEST_PASSWORD)
    if same_key:  # the owner copied the key into the host settings
        MemorySecretStore.set(fresh, KEY_SECRET_NAME, old.get(KEY_SECRET_NAME) or "")
    backup.stage_restore(new_dir, item["id"], "setup")
    with TestClient(_app(new_dir, clock, fresh)) as client:  # type: ignore[arg-type]
        state = client.app.state.runtime.restore_state  # type: ignore[attr-defined]
        assert state["ok"] is True
        assert state["memory_key"] == ("kept" if same_key else "not_storable")
        session = client.post("/api/v1/auth/session", json={"device_token": token, "pin": TEST_PIN})
        me = Device(me.device_id, token, session.json()["session_token"])
        tasks = client.get("/api/v1/tasks", headers={**me.headers, "X-Workspace-Id": ws})
        assert tasks.status_code == 200  # the data itself is back either way
        memory = client.get("/api/v1/memory", headers={**me.headers, "X-Workspace-Id": ws})
        if same_key:
            assert [i["content"] for i in memory.json()["items"]] == ["Любимый чай зелёный"]
        else:
            # locked, never wrong: nothing is read or written until the owner sets the key
            assert memory.json()["error"]["code"] == "memory_locked", memory.text


def test_restore_with_a_wrong_password_leaves_the_database_alone(
    data_dir: Path, clock: FakeClock, secrets: MemorySecretStore
) -> None:
    with TestClient(_app(data_dir, clock, secrets)) as client:
        me = pair_device(client, "Laptop")
        _seed(client, me)
        _set_password(client, me)
        item = client.post("/api/v1/backups", headers=me.headers).json()
        client.post(f"/api/v1/backups/{item['id']}/restore", json={"pin": TEST_PIN}, headers=me.headers)
    before = _counts(data_dir / "jarvis.db")
    secrets.set("backup.password", "a-different-password-now")
    with TestClient(_app(data_dir, clock, secrets)) as client:
        assert _counts(data_dir / "jarvis.db") == before
        state = client.app.state.runtime.restore_state  # type: ignore[attr-defined]
        assert state["ok"] is False and state["error"] == "backup_wrong_password"
    assert backup.pending_restore(data_dir) is None  # a failing restore does not loop
    assert json.loads(json.dumps(state))  # plain data for the status endpoint


def test_a_pre_restore_copy_that_fails_its_check_stops_the_restore(
    data_dir: Path, clock: FakeClock, secrets: MemorySecretStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """F-5: the copy of the replaced state is verified before anything is replaced."""
    with TestClient(_app(data_dir, clock, secrets)) as client:
        me = pair_device(client, "Laptop")
        ws = _seed(client, me)
        _set_password(client, me)
        item = client.post("/api/v1/backups", headers=me.headers).json()
        client.post(
            "/api/v1/memory",
            json={"content": "Факт после бэкапа"},
            headers={**me.headers, "X-Workspace-Id": ws},
        )
        client.post(f"/api/v1/backups/{item['id']}/restore", json={"pin": TEST_PIN}, headers=me.headers)
    before = _counts(data_dir / "jarvis.db")

    def broken_verify(path: Path, password: str) -> backup.BackupInfo:
        raise backup.BackupError("backup_corrupt", "synthetic failure of the pre-restore copy")

    monkeypatch.setattr(backup, "verify", broken_verify)
    with TestClient(_app(data_dir, clock, secrets)) as client:
        assert _counts(data_dir / "jarvis.db") == before  # nothing was replaced
        state = client.app.state.runtime.restore_state  # type: ignore[attr-defined]
        assert state["ok"] is False and state["error"] == "backup_corrupt"
    assert backup.pending_restore(data_dir) is None
