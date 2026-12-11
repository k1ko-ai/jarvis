"""Phase 3M schema: tasks made offline on the phone carry the phone's own id.

Revision ID: 0004_phase3m_mobile
Revises: 0003_phase3_memory
Create Date: 2026-12-10

The phone's outbox may send the same new task twice (the answer was lost on the way): the
``client_task_id`` it made (a ULID) is unique per workspace, so a repeat returns the stored task
instead of creating a second one, like ``client_msg_id`` for chat messages (D-08).
"""

from alembic import op

revision = "0004_phase3m_mobile"
down_revision = "0003_phase3_memory"
branch_labels = None
depends_on = None

UPGRADE = [
    "ALTER TABLE tasks ADD COLUMN client_task_id TEXT",
    """
    CREATE UNIQUE INDEX ux_tasks_client_task_id ON tasks (workspace_id, client_task_id)
      WHERE client_task_id IS NOT NULL
    """,
]

DOWNGRADE = [
    "DROP INDEX IF EXISTS ux_tasks_client_task_id",
    "ALTER TABLE tasks DROP COLUMN client_task_id",
]


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
