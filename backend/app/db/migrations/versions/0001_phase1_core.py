"""Phase 1 core schema: user, settings, devices, audit, grants, workspaces, projects, tasks.

Revision ID: 0001_phase1_core
Revises:
Create Date: 2026-12-05
"""

from alembic import op

revision = "0001_phase1_core"
down_revision = None
branch_labels = None
depends_on = None

UPGRADE = [
    # Phase 0 created a placeholder table; the real schema starts here.
    "DROP TABLE IF EXISTS app_meta",
    """
    CREATE TABLE app_user (
      id INTEGER PRIMARY KEY CHECK (id = 1),
      display_name TEXT NOT NULL,
      pin_hash TEXT,
      ui_language TEXT NOT NULL DEFAULT 'ru' CHECK (ui_language IN ('ru','en','uz')),
      timezone TEXT NOT NULL DEFAULT 'Asia/Tashkent',
      created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE settings (
      key TEXT PRIMARY KEY,
      value_json TEXT NOT NULL CHECK (json_valid(value_json)),
      updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE devices (
      id TEXT PRIMARY KEY,
      name TEXT NOT NULL,
      token_hash TEXT NOT NULL UNIQUE,
      created_at TEXT NOT NULL,
      last_seen_at TEXT,
      revoked_at TEXT
    )
    """,
    """
    CREATE TABLE audit_log (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      ts TEXT NOT NULL,
      actor TEXT NOT NULL,
      action TEXT NOT NULL,
      target TEXT,
      level INTEGER,
      decision TEXT,
      data_json TEXT CHECK (data_json IS NULL OR json_valid(data_json)),
      task_id TEXT,
      prev_hash TEXT NOT NULL,
      hash TEXT NOT NULL
    )
    """,
    "CREATE TRIGGER audit_no_update BEFORE UPDATE ON audit_log "
    "BEGIN SELECT RAISE(ABORT,'audit_log is append-only'); END",
    "CREATE TRIGGER audit_no_delete BEFORE DELETE ON audit_log "
    "BEGIN SELECT RAISE(ABORT,'audit_log is append-only'); END",
    "CREATE INDEX ix_audit_ts ON audit_log(ts)",
    "CREATE INDEX ix_audit_task ON audit_log(task_id)",
    """
    CREATE TABLE permission_grants (
      id TEXT PRIMARY KEY,
      tool TEXT NOT NULL,
      scope_json TEXT NOT NULL CHECK (json_valid(scope_json)),
      max_level INTEGER NOT NULL,
      expires_at TEXT,
      created_at TEXT NOT NULL,
      revoked_at TEXT
    )
    """,
    """
    CREATE TABLE workspaces (
      id TEXT PRIMARY KEY,
      name TEXT NOT NULL UNIQUE,
      kind TEXT NOT NULL CHECK (kind IN ('personal','company','brand','project_group')),
      color TEXT NOT NULL DEFAULT '#5B8DEF',
      language TEXT NOT NULL DEFAULT 'ru',
      currency TEXT NOT NULL DEFAULT 'UZS',
      contains_client_pii INTEGER NOT NULL DEFAULT 0,
      archived INTEGER NOT NULL DEFAULT 0,
      created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE projects (
      id TEXT PRIMARY KEY,
      workspace_id TEXT NOT NULL REFERENCES workspaces(id),
      name TEXT NOT NULL,
      description TEXT,
      status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','paused','done','archived')),
      created_at TEXT NOT NULL,
      UNIQUE (workspace_id, name)
    )
    """,
    """
    CREATE TABLE tasks (
      id TEXT PRIMARY KEY,
      workspace_id TEXT NOT NULL REFERENCES workspaces(id),
      project_id TEXT REFERENCES projects(id),
      title TEXT NOT NULL,
      description TEXT,
      goal TEXT,
      success_criteria_json TEXT CHECK (success_criteria_json IS NULL OR json_valid(success_criteria_json)),
      status TEXT NOT NULL DEFAULT 'inbox' CHECK (status IN ('inbox','planned','in_progress','waiting',
        'needs_approval','blocked','completed','failed','cancelled')),
      status_reason TEXT,
      priority TEXT NOT NULL DEFAULT 'normal' CHECK (priority IN ('low','normal','high','urgent')),
      deadline TEXT,
      assigned_agent TEXT NOT NULL DEFAULT 'owner',
      executable INTEGER NOT NULL DEFAULT 0,
      progress INTEGER NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
      follow_up TEXT,
      follow_up_at TEXT,
      plan_json TEXT CHECK (plan_json IS NULL OR json_valid(plan_json)),
      plan_version INTEGER NOT NULL DEFAULT 0,
      origin TEXT NOT NULL CHECK (origin IN ('chat','voice','automation','workflow','manual','api')),
      tainted INTEGER NOT NULL DEFAULT 0,
      result_summary TEXT,
      result_refs_json TEXT,
      error TEXT,
      verification TEXT CHECK (verification IN ('passed','failed','partial','skipped')),
      budget_tokens INTEGER,
      used_tokens INTEGER NOT NULL DEFAULT 0,
      budget_steps INTEGER NOT NULL DEFAULT 50,
      used_steps INTEGER NOT NULL DEFAULT 0,
      created_at TEXT NOT NULL,
      started_at TEXT,
      completed_at TEXT,
      updated_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX ix_tasks_status ON tasks(status, priority)",
    "CREATE INDEX ix_tasks_ws ON tasks(workspace_id, created_at)",
    "CREATE INDEX ix_tasks_deadline ON tasks(workspace_id, deadline)",
    "CREATE INDEX ix_projects_ws ON projects(workspace_id)",
]

DOWNGRADE = [
    "DROP TABLE tasks",
    "DROP TABLE projects",
    "DROP TABLE workspaces",
    "DROP TABLE permission_grants",
    "DROP TRIGGER audit_no_delete",
    "DROP TRIGGER audit_no_update",
    "DROP TABLE audit_log",
    "DROP TABLE devices",
    "DROP TABLE settings",
    "DROP TABLE app_user",
]


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
