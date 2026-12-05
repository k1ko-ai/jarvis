"""Phase 2 schema: providers, model roles, agent profiles, usage, chat, uploads, feedback (D-10).

Revision ID: 0002_phase2_chat
Revises: 0001_phase1_core
Create Date: 2026-12-05
"""

import importlib.util
from pathlib import Path

from alembic import op

revision = "0002_phase2_chat"
down_revision = "0001_phase1_core"
branch_labels = None
depends_on = None

ROLES = (
    "main", "reasoning", "coding", "research", "fast",
    "summarization", "voice_stt", "voice_tts", "embedding", "vision",
)
# MVP_PHASE_SPECS Phase 2 / D-03: never → error + Retry, ask → owner consent, auto → visible switch.
DEFAULT_POLICY = {"fast": "auto", "summarization": "auto", "embedding": "never"}

UPGRADE = [
    """
    CREATE TABLE providers (
      id TEXT PRIMARY KEY CHECK (length(id) BETWEEN 1 AND 40),
      kind TEXT NOT NULL CHECK (kind IN ('openai','anthropic','google','openai_compatible')),
      display_name TEXT NOT NULL,
      base_url TEXT,
      secret_ref TEXT NOT NULL,
      enabled INTEGER NOT NULL DEFAULT 1,
      is_default INTEGER NOT NULL DEFAULT 0,
      settings_json TEXT CHECK (settings_json IS NULL OR json_valid(settings_json)),
      pricing_json TEXT CHECK (pricing_json IS NULL OR json_valid(pricing_json)),
      monthly_budget_usd REAL CHECK (monthly_budget_usd IS NULL OR monthly_budget_usd >= 0),
      models_json TEXT CHECK (models_json IS NULL OR json_valid(models_json)),
      models_fetched_at TEXT,
      status TEXT NOT NULL DEFAULT 'unknown' CHECK (status IN ('unknown','ok','error','disabled')),
      status_error TEXT,
      status_checked_at TEXT,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL,
      CHECK (kind <> 'openai_compatible' OR base_url IS NOT NULL)
    )
    """,
    "CREATE UNIQUE INDEX ux_providers_default ON providers(is_default) WHERE is_default = 1",
    """
    CREATE TABLE model_roles (
      role TEXT PRIMARY KEY CHECK (role IN ('main','reasoning','coding','research','fast','summarization',
        'voice_stt','voice_tts','embedding','vision')),
      provider_id TEXT REFERENCES providers(id) ON DELETE SET NULL,
      model TEXT,
      params_json TEXT CHECK (params_json IS NULL OR json_valid(params_json)),
      fallback_provider_id TEXT REFERENCES providers(id) ON DELETE SET NULL,
      fallback_model TEXT,
      fallback_policy TEXT NOT NULL DEFAULT 'ask' CHECK (fallback_policy IN ('never','ask','auto')),
      model_status TEXT NOT NULL DEFAULT 'unknown' CHECK (model_status IN ('unknown','available','unavailable')),
      model_checked_at TEXT,
      updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE workspace_providers (
      workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
      provider_id TEXT NOT NULL REFERENCES providers(id) ON DELETE CASCADE,
      PRIMARY KEY (workspace_id, provider_id)
    )
    """,
    """
    CREATE TABLE agent_profiles (
      id TEXT PRIMARY KEY,
      display_name TEXT NOT NULL,
      instructions_md TEXT NOT NULL,
      instructions_version INTEGER NOT NULL DEFAULT 1,
      model_role TEXT NOT NULL REFERENCES model_roles(role),
      allowed_tools_json TEXT NOT NULL CHECK (json_valid(allowed_tools_json)),
      max_level INTEGER NOT NULL DEFAULT 1,
      enabled INTEGER NOT NULL DEFAULT 1,
      available_from_phase INTEGER NOT NULL,
      updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE llm_usage (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      ts TEXT NOT NULL,
      provider_id TEXT NOT NULL,
      model TEXT NOT NULL,
      role TEXT NOT NULL,
      tokens_in INTEGER NOT NULL,
      tokens_out INTEGER NOT NULL,
      cost_usd REAL,
      latency_ms INTEGER,
      ok INTEGER NOT NULL,
      error_code TEXT,
      fallback INTEGER NOT NULL DEFAULT 0,
      run_id TEXT,
      agent_id TEXT,
      task_id TEXT,
      conversation_id TEXT,
      workspace_id TEXT
    )
    """,
    "CREATE INDEX ix_usage_ts ON llm_usage(ts)",
    "CREATE INDEX ix_usage_provider_ts ON llm_usage(provider_id, ts)",
    """
    CREATE TABLE conversations (
      id TEXT PRIMARY KEY,
      workspace_id TEXT NOT NULL REFERENCES workspaces(id),
      project_id TEXT REFERENCES projects(id) ON DELETE SET NULL,
      title TEXT,
      agent_id TEXT NOT NULL DEFAULT 'personal_assistant' REFERENCES agent_profiles(id),
      override_provider_id TEXT REFERENCES providers(id) ON DELETE SET NULL,
      override_model TEXT,
      summary TEXT,
      summary_upto_message_id TEXT,
      archived INTEGER NOT NULL DEFAULT 0,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX ix_conv_ws ON conversations(workspace_id, updated_at)",
    """
    CREATE TABLE messages (
      id TEXT PRIMARY KEY,
      conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
      client_msg_id TEXT,
      role TEXT NOT NULL CHECK (role IN ('user','assistant','tool','system')),
      content TEXT NOT NULL,
      status TEXT NOT NULL DEFAULT 'done' CHECK (status IN ('streaming','done','cancelled','error')),
      error_code TEXT,
      language TEXT,
      modality TEXT NOT NULL DEFAULT 'text' CHECK (modality IN ('text','voice')),
      tool_calls_json TEXT CHECK (tool_calls_json IS NULL OR json_valid(tool_calls_json)),
      attachments_json TEXT CHECK (attachments_json IS NULL OR json_valid(attachments_json)),
      agent_id TEXT,
      provider_id TEXT,
      model TEXT,
      model_role TEXT,
      used_json TEXT CHECK (used_json IS NULL OR json_valid(used_json)),
      tokens_in INTEGER,
      tokens_out INTEGER,
      run_id TEXT,
      created_at TEXT NOT NULL,
      UNIQUE (conversation_id, client_msg_id)
    )
    """,
    "CREATE INDEX ix_messages_conv ON messages(conversation_id, created_at)",
    """
    CREATE TABLE uploads (
      id TEXT PRIMARY KEY,
      workspace_id TEXT NOT NULL REFERENCES workspaces(id),
      name TEXT NOT NULL,
      mime TEXT NOT NULL,
      size INTEGER NOT NULL CHECK (size >= 0),
      sha256 TEXT NOT NULL,
      message_id TEXT REFERENCES messages(id) ON DELETE SET NULL,
      created_at TEXT NOT NULL,
      expires_at TEXT
    )
    """,
    "CREATE INDEX ix_uploads_expiry ON uploads(expires_at)",
    """
    CREATE TABLE feedback_events (
      id TEXT PRIMARY KEY,
      workspace_id TEXT NOT NULL REFERENCES workspaces(id),
      kind TEXT NOT NULL CHECK (kind IN ('thumbs_up','thumbs_down','correction','edit','cancel',
        'reject_approval','retry_rephrase')),
      message_id TEXT REFERENCES messages(id) ON DELETE SET NULL,
      conversation_id TEXT,
      task_id TEXT,
      skill_id TEXT,
      content TEXT,
      agent_id TEXT,
      provider_id TEXT,
      model TEXT,
      model_role TEXT,
      processed INTEGER NOT NULL DEFAULT 0,
      created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX ix_feedback_ws ON feedback_events(workspace_id, created_at)",
    "ALTER TABLE tasks ADD COLUMN conversation_id TEXT REFERENCES conversations(id)",
]


def _phase1_tasks_ddl() -> list[str]:
    """The Phase 1 ``tasks`` table and indexes, taken from revision 0001 itself."""
    path = Path(__file__).with_name("0001_phase1_core.py")
    spec = importlib.util.spec_from_file_location("jarvis_migration_0001", path)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return [s for s in module.UPGRADE if "TABLE tasks" in s or " ON tasks(" in s]


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)
    for role in ROLES:
        policy = DEFAULT_POLICY.get(role, "ask")
        op.execute(
            "INSERT INTO model_roles (role, fallback_policy, updated_at) "
            f"VALUES ('{role}', '{policy}', strftime('%Y-%m-%dT%H:%M:%fZ','now'))"
        )


def downgrade() -> None:
    # SQLite cannot drop a column that carries a foreign key: rebuild tasks with the Phase 1 shape.
    op.execute("ALTER TABLE tasks RENAME TO tasks_phase2")
    for index in ("ix_tasks_status", "ix_tasks_ws", "ix_tasks_deadline"):
        op.execute(f"DROP INDEX IF EXISTS {index}")
    for statement in _phase1_tasks_ddl():
        op.execute(statement)
    columns = (
        "id, workspace_id, project_id, title, description, goal, success_criteria_json, status, "
        "status_reason, priority, deadline, assigned_agent, executable, progress, follow_up, "
        "follow_up_at, plan_json, plan_version, origin, tainted, result_summary, result_refs_json, "
        "error, verification, budget_tokens, used_tokens, budget_steps, used_steps, created_at, "
        "started_at, completed_at, updated_at"
    )
    op.execute(f"INSERT INTO tasks ({columns}) SELECT {columns} FROM tasks_phase2")
    op.execute("DROP TABLE tasks_phase2")
    for table in (
        "feedback_events", "uploads", "messages", "conversations", "llm_usage",
        "agent_profiles", "workspace_providers", "model_roles", "providers",
    ):
        op.execute(f"DROP TABLE {table}")
