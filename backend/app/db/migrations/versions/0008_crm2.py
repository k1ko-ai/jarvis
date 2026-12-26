"""CRM-2 «Документы, учёба, деньги» (phase-plans/phase-crm2.md).

Revision ID: 0008_crm2
Revises: 0007_crm
Create Date: 2026-12-24

Document checklist templates and the checklist of each case; universities and their commissions
(owner only, Personal only); the money settings (goal and its start); lead statuses — the outcome of
the last call before the consultation, apart from the 9 stages — with the owner's starting list;
on a case: its lead status, the date of the call and the checklist's template.
"""

from alembic import op

revision = "0008_crm2"
down_revision = "0007_crm"
branch_labels = None
depends_on = None

# The starting list (owner 2026-12-24): name, hint, colour, group, position.
LEAD_STATUSES = [
    ("O'ylab ko'radi", "подумает", "light_blue", "thinking"),
    ("Ko'tarmadi", "не взял трубку", "yellow", "no_answer"),
    ("Noto'g'ri raqam", "неверный номер", "red", "lost"),
    ("Uzoq muddat", "долгий срок", "brown", "thinking"),
    ("Programmani o'tkazvoldi", "пропустил программу", "light_red", "lost"),
    ("O'chiq", "выключен", "black", "no_answer"),
    ("Band", "занят", "dark_blue", "no_answer"),
    ("1 hafta ichida olishi rejalashtirvoti", "купит в течение недели", "purple", "hot"),
    ("Boshqa viloyat", "другая область", "dark_teal", "other_region"),
    ("Ma'lumot berildi", "информация дана", "light_gray", "info_given"),
]

UPGRADE = [
    "ALTER TABLE crm_cases ADD COLUMN lead_status_id INTEGER",
    "ALTER TABLE crm_cases ADD COLUMN call_date TEXT",
    "ALTER TABLE crm_cases ADD COLUMN doc_template_id TEXT",
    """
    CREATE TABLE crm_doc_templates (
      id TEXT PRIMARY KEY,
      country TEXT NOT NULL,
      direction TEXT NOT NULL CHECK (direction IN ('visa', 'study', 'other')),
      visa_type TEXT NOT NULL,
      archived INTEGER NOT NULL DEFAULT 0,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE crm_doc_template_items (
      id TEXT PRIMARY KEY,
      template_id TEXT NOT NULL REFERENCES crm_doc_templates (id),
      position INTEGER NOT NULL,
      title TEXT NOT NULL,
      required INTEGER NOT NULL DEFAULT 1,
      has_expiry INTEGER NOT NULL DEFAULT 0
    )
    """,
    "CREATE INDEX ix_crm_doc_template_items_template ON crm_doc_template_items (template_id)",
    """
    CREATE TABLE crm_case_docs (
      id TEXT PRIMARY KEY,
      case_id TEXT NOT NULL REFERENCES crm_cases (id),
      template_item_id TEXT,
      position INTEGER NOT NULL,
      title TEXT NOT NULL,
      required INTEGER NOT NULL DEFAULT 1,
      has_expiry INTEGER NOT NULL DEFAULT 0,
      status TEXT NOT NULL DEFAULT 'missing' CHECK (status IN ('missing', 'present', 'not_needed')),
      valid_until TEXT,
      note_enc TEXT,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX ix_crm_case_docs_case ON crm_case_docs (case_id)",
    """
    CREATE TABLE crm_universities (
      id TEXT PRIMARY KEY,
      name TEXT NOT NULL,
      country TEXT NOT NULL,
      kind TEXT NOT NULL CHECK (kind IN ('percent', 'fixed')),
      percent_bp INTEGER,
      fixed_minor INTEGER,
      currency TEXT,
      note_enc TEXT,
      archived INTEGER NOT NULL DEFAULT 0,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE crm_commissions (
      id TEXT PRIMARY KEY,
      case_id TEXT NOT NULL REFERENCES crm_cases (id),
      university_id TEXT NOT NULL REFERENCES crm_universities (id),
      kind TEXT NOT NULL CHECK (kind IN ('percent', 'fixed')),
      percent_bp INTEGER,
      tuition_minor INTEGER,
      amount_minor INTEGER NOT NULL CHECK (amount_minor > 0),
      currency TEXT NOT NULL,
      due_date TEXT NOT NULL,
      status TEXT NOT NULL DEFAULT 'expected' CHECK (status IN ('expected', 'received')),
      received_date TEXT,
      received_minor INTEGER,
      currency_rate TEXT,
      usd_rate TEXT,
      rate_source TEXT,
      rate_date TEXT,
      usd_minor INTEGER,
      partner_name TEXT,
      partner_kind TEXT,
      partner_value INTEGER,
      note_enc TEXT,
      created_at TEXT NOT NULL,
      updated_at TEXT NOT NULL
    )
    """,
    "CREATE INDEX ix_crm_commissions_case ON crm_commissions (case_id)",
    """
    CREATE TABLE crm_lead_statuses (
      id INTEGER PRIMARY KEY AUTOINCREMENT,
      name TEXT NOT NULL,
      hint TEXT NOT NULL,
      color TEXT NOT NULL,
      group_code TEXT NOT NULL,
      position INTEGER NOT NULL,
      archived INTEGER NOT NULL DEFAULT 0,
      created_at TEXT NOT NULL
    )
    """,
    """
    CREATE TABLE crm_settings (
      key TEXT PRIMARY KEY,
      value TEXT NOT NULL
    )
    """,
]

DOWNGRADE = [
    "DROP TABLE IF EXISTS crm_settings",
    "DROP TABLE IF EXISTS crm_lead_statuses",
    "DROP INDEX IF EXISTS ix_crm_commissions_case",
    "DROP TABLE IF EXISTS crm_commissions",
    "DROP TABLE IF EXISTS crm_universities",
    "DROP INDEX IF EXISTS ix_crm_case_docs_case",
    "DROP TABLE IF EXISTS crm_case_docs",
    "DROP INDEX IF EXISTS ix_crm_doc_template_items_template",
    "DROP TABLE IF EXISTS crm_doc_template_items",
    "DROP TABLE IF EXISTS crm_doc_templates",
    "ALTER TABLE crm_cases DROP COLUMN doc_template_id",
    "ALTER TABLE crm_cases DROP COLUMN call_date",
    "ALTER TABLE crm_cases DROP COLUMN lead_status_id",
]


def upgrade() -> None:
    for statement in UPGRADE:
        op.execute(statement)
    table = op.get_bind()
    for position, (name, hint, color, group) in enumerate(LEAD_STATUSES, start=1):
        table.exec_driver_sql(
            "INSERT INTO crm_lead_statuses (name, hint, color, group_code, position, archived, created_at) "
            "VALUES (?, ?, ?, ?, ?, 0, strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))",
            (name, hint, color, group, position),
        )


def downgrade() -> None:
    for statement in DOWNGRADE:
        op.execute(statement)
