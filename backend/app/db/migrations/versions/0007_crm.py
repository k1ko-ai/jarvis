"""CRM-1 «Дела, 9 этапов, платежи и долги» (D-74).

Revision ID: 0007_crm
Revises: 0006_profiles
Create Date: 2026-12-23

Clients (name, phone and note encrypted with the memory key; ``phone_hmac`` unique for duplicates),
managers (names only until CRM-3), cases with 9 stages and their history, payments in USD/UZS with
the Central Bank rate fixed on the day a UZS payment is received, and the rates already fetched.
"""

from alembic import op

revision = "0007_crm"
down_revision = "0006_profiles"
branch_labels = None
depends_on = None

UPGRADE = [
    """
    CREATE TABLE crm_clients (
      id TEXT PRIMARY KEY,
      name_enc TEXT NOT NULL,
      phone_enc TEXT NOT NULL,
      phone_hmac TEXT NOT NULL,
      country TEXT NOT NULL,
      language TEXT NOT NULL,
      source TEXT NOT NULL,
      note_enc TEXT,
      archived INTEGER NOT NULL DEFAULT 0,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    )
    """,
    "CREATE UNIQUE INDEX ux_crm_clients_phone ON crm_clients (phone_hmac)",
    """
    CREATE TABLE crm_managers (
      id TEXT PRIMARY KEY,
      name TEXT NOT NULL,
      active INTEGER NOT NULL DEFAULT 1,
      user_id INTEGER,
      created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE crm_cases (
      id TEXT PRIMARY KEY,
      client_id TEXT NOT NULL REFERENCES crm_clients(id),
      brand TEXT NOT NULL,
      direction TEXT NOT NULL,
      visa_country TEXT NOT NULL,
      visa_type TEXT NOT NULL,
      manager_id TEXT REFERENCES crm_managers(id),
      stage INTEGER NOT NULL DEFAULT 1 CHECK (stage BETWEEN 1 AND 9),
      outcome TEXT,
      price_minor INTEGER,
      price_currency TEXT,
      note_enc TEXT,
      closed_at TEXT,
      close_reason TEXT,
      close_comment_enc TEXT,
      closed_stage INTEGER,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX ix_crm_cases_client ON crm_cases (client_id)",
    "CREATE INDEX ix_crm_cases_stage ON crm_cases (closed_at, stage)",
    """
    CREATE TABLE crm_case_events (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      case_id TEXT NOT NULL REFERENCES crm_cases(id),
      ts TEXT NOT NULL,
      actor TEXT NOT NULL,
      kind TEXT NOT NULL,
      from_stage INTEGER,
      to_stage INTEGER,
      data_json TEXT
    )
    """,
    "CREATE INDEX ix_crm_case_events_case ON crm_case_events (case_id, id)",
    """
    CREATE TABLE crm_payments (
      id TEXT PRIMARY KEY,
      case_id TEXT NOT NULL REFERENCES crm_cases(id),
      kind TEXT NOT NULL,
      label TEXT NOT NULL,
      amount_minor INTEGER NOT NULL CHECK (amount_minor > 0),
      currency TEXT NOT NULL,
      due_date TEXT NOT NULL,
      status TEXT NOT NULL DEFAULT 'expected',
      received_date TEXT,
      usd_rate TEXT,
      rate_source TEXT,
      rate_date TEXT,
      usd_minor INTEGER,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX ix_crm_payments_case ON crm_payments (case_id)",
    "CREATE INDEX ix_crm_payments_due ON crm_payments (status, due_date)",
    """
    CREATE TABLE crm_fx_rates (
      date TEXT NOT NULL,
      currency TEXT NOT NULL,
      rate TEXT NOT NULL,
      set_date TEXT NOT NULL,
      fetched_at TEXT NOT NULL,
      PRIMARY KEY (date, currency)
    )
    """,
]

DOWNGRADE = [
    "DROP TABLE IF EXISTS crm_fx_rates",
    "DROP INDEX IF EXISTS ix_crm_payments_due",
    "DROP INDEX IF EXISTS ix_crm_payments_case",
    "DROP TABLE IF EXISTS crm_payments",
    "DROP INDEX IF EXISTS ix_crm_case_events_case",
    "DROP TABLE IF EXISTS crm_case_events",
    "DROP INDEX IF EXISTS ix_crm_cases_stage",
    "DROP INDEX IF EXISTS ix_crm_cases_client",
    "DROP TABLE IF EXISTS crm_cases",
    "DROP TABLE IF EXISTS crm_managers",
    "DROP INDEX IF EXISTS ux_crm_clients_phone",
    "DROP TABLE IF EXISTS crm_clients",
]


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
