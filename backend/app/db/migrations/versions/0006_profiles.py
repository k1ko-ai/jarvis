"""L-2 «Профиль владельца и DREAMS»: versions of the two profiles and the interview draft.

Revision ID: 0006_profiles
Revises: 0005_learning
Create Date: 2026-12-22

One table. Each save, confirm or rollback adds a version (``owner`` / ``dreams``); the version in use
has status ``active``, older ones ``superseded``. The interview keeps its answers in one row of
profile ``interview`` (status ``draft`` → ``confirmed`` / ``discarded`` / ``expired``, 7 days).
``fields_enc`` holds the field texts, encrypted with the memory key and bound to the row id;
``changed_fields`` holds only field names.
"""

from alembic import op

revision = "0006_profiles"
down_revision = "0005_learning"
branch_labels = None
depends_on = None

UPGRADE = [
    """
    CREATE TABLE profile_versions (
      id TEXT PRIMARY KEY,
      profile TEXT NOT NULL,
      version INTEGER NOT NULL,
      status TEXT NOT NULL,
      fields_enc TEXT NOT NULL,
      source TEXT NOT NULL,
      changed_fields TEXT NOT NULL DEFAULT '[]',
      conversation_id TEXT,
      created_at TEXT NOT NULL,
      decided_at TEXT,
      expires_at TEXT
    )
    """,
    "CREATE INDEX ix_profile_versions_profile ON profile_versions (profile, status, version)",
]

DOWNGRADE = [
    "DROP INDEX IF EXISTS ix_profile_versions_profile",
    "DROP TABLE IF EXISTS profile_versions",
]


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
