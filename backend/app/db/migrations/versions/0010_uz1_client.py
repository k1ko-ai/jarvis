"""UZ-1 part 2: the model role ``client`` for replies to clients (D-79, D-82).

Revision ID: 0010_uz1_client
Revises: 0009_uz1
Create Date: 2026-12-27

In a workspace marked «Ответы клиентам» JARVIS answers with the role ``client``: Claude Opus 5.5,
chosen by the owner after the Uzbek text test (D-79); Claude Sonnet 5.5 is not used for clients.
The role gets Opus 5.5 of the first enabled Anthropic provider, if there is one, and no fallback:
when Opus 5.5 is down the reply fails with «Повторить» instead of going to another model.

``model_roles`` lists its roles in a CHECK, so the table is rebuilt. ``agent_profiles`` refers to it,
so it is never renamed (SQLite would rewrite that reference): its rows go to a copy, the table is
dropped and made again under the same name, and the foreign-key check waits for the end of the
transaction (``defer_foreign_keys``), when every role is back.
"""

from alembic import op

revision = "0010_uz1_client"
down_revision = "0009_uz1"
branch_labels = None
depends_on = None

OLD_ROLES = (
    "'main','reasoning','coding','research','fast','summarization','voice_stt','voice_tts','embedding','vision'"
)
COLUMNS = (
    "role, provider_id, model, params_json, fallback_provider_id, fallback_model, fallback_policy, "
    "model_status, model_checked_at, updated_at"
)


def _create(roles: str) -> str:
    return f"""
    CREATE TABLE model_roles (
      role TEXT PRIMARY KEY CHECK (role IN ({roles})),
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
    """


def _rebuild(roles: str, keep: str) -> None:
    op.execute(f"CREATE TABLE model_roles_copy AS SELECT {COLUMNS} FROM model_roles WHERE {keep}")
    # A data statement first: it opens the transaction that the deferred check belongs to.
    op.execute("DELETE FROM model_roles_copy WHERE 0")
    op.execute("PRAGMA defer_foreign_keys=ON")
    op.execute("DROP TABLE model_roles")
    op.execute(_create(roles))
    op.execute(f"INSERT INTO model_roles ({COLUMNS}) SELECT {COLUMNS} FROM model_roles_copy")
    op.execute("DROP TABLE model_roles_copy")


def upgrade() -> None:
    _rebuild(f"{OLD_ROLES},'client'", "1")
    op.execute(
        "INSERT INTO model_roles (role, provider_id, model, fallback_policy, updated_at) "
        "VALUES ('client', (SELECT id FROM providers WHERE kind = 'anthropic' AND enabled = 1 "
        "ORDER BY is_default DESC, created_at LIMIT 1), "
        "CASE WHEN EXISTS (SELECT 1 FROM providers WHERE kind = 'anthropic' AND enabled = 1) "
        "THEN 'claude-opus-5-5' END, 'never', strftime('%Y-%m-%dT%H:%M:%fZ','now'))"
    )


def downgrade() -> None:
    _rebuild(OLD_ROLES, "role <> 'client'")
