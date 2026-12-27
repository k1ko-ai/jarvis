import sqlite3
from pathlib import Path

import pytest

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


PHASE2_TABLES = {
    "providers",
    "model_roles",
    "workspace_providers",
    "agent_profiles",
    "llm_usage",
    "conversations",
    "messages",
    "uploads",
    "feedback_events",
}


def _columns(path: Path, table: str) -> set[str]:
    with sqlite3.connect(path) as connection:
        return {row[1] for row in connection.execute(f"PRAGMA table_info({table})")}


def test_phase2_tables_roles_and_task_link(tmp_path: Path) -> None:
    db = tmp_path / "jarvis.db"
    upgrade_database(db)
    assert PHASE2_TABLES <= _tables(db)
    assert "conversation_id" in _columns(db, "tasks")
    with sqlite3.connect(db) as connection:
        roles = dict(connection.execute("SELECT role, fallback_policy FROM model_roles").fetchall())
        unassigned = connection.execute(
            "SELECT count(*) FROM model_roles WHERE provider_id IS NULL"
        ).fetchone()
    assert roles == {
        "main": "ask",
        "reasoning": "ask",
        "coding": "ask",
        "research": "ask",
        "fast": "auto",
        "summarization": "auto",
        "voice_stt": "ask",
        "voice_tts": "ask",
        "embedding": "never",
        "vision": "ask",
        "client": "never",  # 0010 (D-79): Opus 5.5 or nothing, never another model
    }
    assert unassigned == (11,)  # no providers yet: the client role has no model either


def test_phase2_downgrade_keeps_phase1_data(tmp_path: Path) -> None:
    db = tmp_path / "jarvis.db"
    upgrade_database(db)
    with sqlite3.connect(db) as connection:
        connection.execute(
            "INSERT INTO workspaces (id, name, kind, created_at) "
            "VALUES ('w1', 'Synthetic', 'personal', 'now')"
        )
        connection.execute(
            "INSERT INTO tasks (id, workspace_id, title, origin, created_at, updated_at) "
            "VALUES ('t1', 'w1', 'Synthetic task', 'manual', 'now', 'now')"
        )

    downgrade_database(db, "0001_phase1_core")

    assert not PHASE2_TABLES & _tables(db)
    assert "conversation_id" not in _columns(db, "tasks")
    with sqlite3.connect(db) as connection:
        assert connection.execute("SELECT title FROM tasks").fetchall() == [("Synthetic task",)]
        indexes = {row[1] for row in connection.execute("PRAGMA index_list(tasks)")}
        status_check = connection.execute("SELECT sql FROM sqlite_master WHERE name='tasks'").fetchone()[0]
    assert {"ix_tasks_status", "ix_tasks_ws", "ix_tasks_deadline"} <= indexes
    assert "needs_approval" in status_check  # CHECK constraints survived the rebuild

    upgrade_database(db)
    assert PHASE2_TABLES <= _tables(db)


def test_feedback_and_message_constraints(tmp_path: Path) -> None:
    db = tmp_path / "jarvis.db"
    upgrade_database(db)
    with sqlite3.connect(db) as connection:
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute(
            "INSERT INTO workspaces (id, name, kind, created_at) "
            "VALUES ('w1', 'Synthetic', 'personal', 'now')"
        )
        connection.execute(
            "INSERT INTO agent_profiles (id, display_name, instructions_md, model_role, allowed_tools_json, "
            "available_from_phase, updated_at) "
            "VALUES ('personal_assistant', 'PA', '-', 'main', '[]', 2, 'now')"
        )
        connection.execute(
            "INSERT INTO conversations (id, workspace_id, created_at, updated_at) "
            "VALUES ('c1', 'w1', 'now', 'now')"
        )
        insert = (
            "INSERT INTO messages (id, conversation_id, client_msg_id, role, content, created_at) "
            "VALUES (?, 'c1', 'client-1', 'user', 'hi', 'now')"
        )
        connection.execute(insert, ("m1",))
        with pytest.raises(sqlite3.IntegrityError):  # client_msg_id is unique per conversation
            connection.execute(insert, ("m2",))
        with pytest.raises(sqlite3.IntegrityError):  # openai_compatible needs base_url
            connection.execute(
                "INSERT INTO providers (id, kind, display_name, secret_ref, created_at, updated_at) "
                "VALUES ('local', 'openai_compatible', 'Local', 'provider.local.api_key', 'now', 'now')"
            )
