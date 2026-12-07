"""Phase 3 schema: long-term memory (items, full-text index, embeddings).

Revision ID: 0003_phase3_memory
Revises: 0002_phase2_chat
Create Date: 2026-12-07

Memory is encrypted at rest (D-15): ``content``, ``subject`` and every embedding vector hold
AES-256-GCM ciphertext; ``memory_fts`` indexes HMAC tokens of word stems, never words. The
application keeps the index in step inside the same transaction (a trigger would only ever
see ciphertext). Vectors are BLOBs in a plain table, ranked by numpy after decryption (D-14).
"""

from alembic import op

revision = "0003_phase3_memory"
down_revision = "0002_phase2_chat"
branch_labels = None
depends_on = None

UPGRADE = [
    """
    CREATE TABLE memory_items (
      id TEXT PRIMARY KEY,
      workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
      project_id TEXT REFERENCES projects(id) ON DELETE SET NULL,
      type TEXT NOT NULL CHECK (type IN ('episodic','semantic','procedural')),
      category TEXT NOT NULL CHECK (category IN ('personal','business','project','operational','knowledge')),
      kind TEXT NOT NULL CHECK (kind IN ('fact','preference','assumption','instruction','event','decision')),
      content TEXT NOT NULL,            -- AES-256-GCM ciphertext "v1:<base64>" (D-15)
      subject TEXT,                     -- ciphertext as well
      confidence REAL NOT NULL DEFAULT 1.0 CHECK (confidence BETWEEN 0 AND 1),
      status TEXT NOT NULL CHECK (status IN ('active','pending_review','superseded','outdated','deleted')),
      source_type TEXT NOT NULL CHECK (source_type IN
        ('user_explicit','user_implicit','task_result','document','web','feedback')),
      source_ref TEXT,
      valid_from TEXT,
      valid_until TEXT,
      importance INTEGER NOT NULL DEFAULT 3 CHECK (importance BETWEEN 1 AND 5),
      access_count INTEGER NOT NULL DEFAULT 0,
      last_accessed_at TEXT,
      supersedes_id TEXT REFERENCES memory_items(id) ON DELETE SET NULL,
      embedding_model TEXT,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX ix_mem_scope ON memory_items(workspace_id, status, type, category)",
    "CREATE INDEX ix_mem_created ON memory_items(workspace_id, source_type, created_at)",
    # Blind full-text index: space-separated HMAC tokens of word stems (D-15).
    "CREATE VIRTUAL TABLE memory_fts USING fts5(tokens, item_id UNINDEXED, tokenize='ascii')",
    """
    CREATE TRIGGER memory_items_fts_ad AFTER DELETE ON memory_items BEGIN
      DELETE FROM memory_fts WHERE item_id = old.id;
    END
    """,
    """
    CREATE TABLE memory_embeddings (
      item_id TEXT PRIMARY KEY REFERENCES memory_items(id) ON DELETE CASCADE,
      model TEXT NOT NULL,
      dim INTEGER NOT NULL CHECK (dim > 0),
      vector BLOB NOT NULL,             -- nonce + AES-256-GCM(float32[dim]) (D-15)
      created_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX ix_mem_emb_model ON memory_embeddings(model)",
]

DOWNGRADE = [
    "DROP TABLE memory_embeddings",
    "DROP TRIGGER memory_items_fts_ad",
    "DROP TABLE memory_fts",
    "DROP TABLE memory_items",
]


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
