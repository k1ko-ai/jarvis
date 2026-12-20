"""L-1 «Обучение-основа»: learning proposals, analysis runs and the background purpose of a model call.

Revision ID: 0005_learning
Revises: 0004_phase3m_mobile
Create Date: 2026-12-20

``learning_proposals`` holds the cards «Принять / Отклонить»: the rule, its reason and the
«было / станет» text are encrypted with the memory key (``body_enc``); ``evidence_json`` keeps
only ids and kinds of the signals, never their text. ``learning_runs`` records every analysis,
for the Journal and the learning limit. ``llm_usage.purpose`` marks background calls
(``learning``), so the learning limit counts only them; NULL for chat and the other calls.
"""

from alembic import op

revision = "0005_learning"
down_revision = "0004_phase3m_mobile"
branch_labels = None
depends_on = None

UPGRADE = [
    """
    CREATE TABLE learning_proposals (
      id TEXT PRIMARY KEY,
      workspace_id TEXT NOT NULL REFERENCES workspaces(id),
      kind TEXT NOT NULL,
      body_enc TEXT NOT NULL,
      evidence_json TEXT NOT NULL,
      risk TEXT NOT NULL,
      status TEXT NOT NULL,
      topic_hash TEXT NOT NULL,
      run_id TEXT,
      applied_json TEXT,
      created_at TEXT NOT NULL,
      decided_at TEXT,
      expires_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX ix_learning_proposals_status ON learning_proposals (workspace_id, status, created_at)",
    "CREATE INDEX ix_learning_proposals_topic ON learning_proposals (workspace_id, topic_hash)",
    """
    CREATE TABLE learning_runs (
      id TEXT PRIMARY KEY,
      trigger TEXT NOT NULL,
      started_at TEXT NOT NULL,
      finished_at TEXT,
      signals INTEGER NOT NULL DEFAULT 0,
      proposals INTEGER NOT NULL DEFAULT 0,
      cost_usd REAL NOT NULL DEFAULT 0,
      status TEXT NOT NULL,
      error_code TEXT
    )
    """,
    "CREATE INDEX ix_learning_runs_started ON learning_runs (started_at)",
    "ALTER TABLE llm_usage ADD COLUMN purpose TEXT",
]

DOWNGRADE = [
    "ALTER TABLE llm_usage DROP COLUMN purpose",
    "DROP INDEX IF EXISTS ix_learning_runs_started",
    "DROP TABLE IF EXISTS learning_runs",
    "DROP INDEX IF EXISTS ix_learning_proposals_topic",
    "DROP INDEX IF EXISTS ix_learning_proposals_status",
    "DROP TABLE IF EXISTS learning_proposals",
]


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
