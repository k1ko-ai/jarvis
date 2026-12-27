"""UZ-1 «Узбекский язык и голос для клиентов» (phase-plans/phase-uz1.md, D-76).

Revision ID: 0009_uz1
Revises: 0008_crm2
Create Date: 2026-12-27

A workspace can be marked «Ответы клиентам»: there JARVIS answers as the DREAMS assistant talks to a
client (short, warm, a question and the next step, never a visa guarantee). Off everywhere by
default, and Personal can never be marked.
"""

from alembic import op

revision = "0009_uz1"
down_revision = "0008_crm2"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE workspaces ADD COLUMN client_chat INTEGER NOT NULL DEFAULT 0 CHECK (client_chat IN (0, 1))"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE workspaces DROP COLUMN client_chat")
