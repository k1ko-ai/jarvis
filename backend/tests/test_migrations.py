import sqlite3
from pathlib import Path

from app.db.engine import downgrade_database, upgrade_database

PHASE1_TABLES = {
    "app_user",
    "settings",
    "devices",
    "audit_log",
    "permission_grants",
    "workspaces",
    "projects",
    "tasks",
}


def _tables(path: Path) -> set[str]:
    with sqlite3.connect(path) as connection:
        return {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def test_migrations_go_up_down_and_up_again(tmp_path: Path) -> None:
    db = tmp_path / "jarvis.db"

    upgrade_database(db)
    assert PHASE1_TABLES <= _tables(db)

    downgrade_database(db, "base")
    assert not PHASE1_TABLES & _tables(db)

    upgrade_database(db)
    assert PHASE1_TABLES <= _tables(db)


def test_phase0_placeholder_database_is_upgraded(tmp_path: Path) -> None:
    db = tmp_path / "jarvis.db"
    with sqlite3.connect(db) as connection:
        connection.execute("CREATE TABLE app_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")

    upgrade_database(db)

    tables = _tables(db)
    assert "app_meta" not in tables
    assert PHASE1_TABLES <= tables


def test_task_dependencies_is_not_created_in_phase1(tmp_path: Path) -> None:
    db = tmp_path / "jarvis.db"
    upgrade_database(db)
    assert "task_dependencies" not in _tables(db)


def test_wal_mode_is_set(tmp_path: Path) -> None:
    db = tmp_path / "jarvis.db"
    upgrade_database(db)
    with sqlite3.connect(db) as connection:
        assert connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"


def test_seed_creates_only_personal_workspace(client, owner) -> None:  # type: ignore[no-untyped-def]
    items = client.get("/api/v1/workspaces", headers=owner.headers).json()["items"]
    assert [(w["name"], w["kind"]) for w in items] == [("Personal", "personal")]
    tasks = client.get("/api/v1/tasks", headers={**owner.headers, "X-Workspace-Id": items[0]["id"]})
    assert tasks.json()["items"] == []
