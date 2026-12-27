"""ORM mappings. The schema itself is owned by Alembic migrations (0001–0006)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import Integer, String, literal_column, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    pass


class AppUser(Base):
    __tablename__ = "app_user"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    display_name: Mapped[str]
    pin_hash: Mapped[str | None]
    ui_language: Mapped[str]
    timezone: Mapped[str]
    created_at: Mapped[str]


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String, primary_key=True)
    value_json: Mapped[str]
    updated_at: Mapped[str]


class Device(Base):
    __tablename__ = "devices"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str]
    token_hash: Mapped[str]
    created_at: Mapped[str]
    last_seen_at: Mapped[str | None]
    revoked_at: Mapped[str | None]


class AuditEntry(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[str]
    actor: Mapped[str]
    action: Mapped[str]
    target: Mapped[str | None]
    level: Mapped[int | None]
    decision: Mapped[str | None]
    data_json: Mapped[str | None]
    task_id: Mapped[str | None]
    prev_hash: Mapped[str]
    hash: Mapped[str]


class Workspace(Base):
    __tablename__ = "workspaces"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str]
    kind: Mapped[str]
    color: Mapped[str]
    language: Mapped[str]
    currency: Mapped[str]
    contains_client_pii: Mapped[int]
    archived: Mapped[int]
    created_at: Mapped[str]
    client_chat: Mapped[int] = mapped_column(default=0)  # UZ-1: replies here go to clients


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    workspace_id: Mapped[str]
    name: Mapped[str]
    description: Mapped[str | None]
    status: Mapped[str]
    created_at: Mapped[str]


class Task(Base):
    __tablename__ = "tasks"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    workspace_id: Mapped[str]
    project_id: Mapped[str | None]
    title: Mapped[str]
    description: Mapped[str | None]
    status: Mapped[str] = mapped_column(default="inbox")
    status_reason: Mapped[str | None]
    priority: Mapped[str] = mapped_column(default="normal")
    deadline: Mapped[str | None]
    assigned_agent: Mapped[str] = mapped_column(default="owner")
    follow_up: Mapped[str | None]
    follow_up_at: Mapped[str | None]
    origin: Mapped[str] = mapped_column(default="manual")
    conversation_id: Mapped[str | None] = mapped_column(default=None)
    client_task_id: Mapped[str | None] = mapped_column(default=None)  # Phase 3M: the phone's outbox id
    created_at: Mapped[str]
    started_at: Mapped[str | None]
    completed_at: Mapped[str | None]
    updated_at: Mapped[str]


# ---------------------------------------------------------------- Phase 2


class Provider(Base):
    __tablename__ = "providers"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    kind: Mapped[str]
    display_name: Mapped[str]
    base_url: Mapped[str | None]
    secret_ref: Mapped[str]
    enabled: Mapped[int] = mapped_column(default=1)
    is_default: Mapped[int] = mapped_column(default=0)
    settings_json: Mapped[str | None]
    pricing_json: Mapped[str | None]
    monthly_budget_usd: Mapped[float | None]
    models_json: Mapped[str | None]
    models_fetched_at: Mapped[str | None]
    status: Mapped[str] = mapped_column(default="unknown")
    status_error: Mapped[str | None]
    status_checked_at: Mapped[str | None]
    created_at: Mapped[str]
    updated_at: Mapped[str]


class ModelRole(Base):
    __tablename__ = "model_roles"
    role: Mapped[str] = mapped_column(String, primary_key=True)
    provider_id: Mapped[str | None]
    model: Mapped[str | None]
    params_json: Mapped[str | None]
    fallback_provider_id: Mapped[str | None]
    fallback_model: Mapped[str | None]
    fallback_policy: Mapped[str] = mapped_column(default="ask")
    model_status: Mapped[str] = mapped_column(default="unknown")
    model_checked_at: Mapped[str | None]
    updated_at: Mapped[str]


class WorkspaceProvider(Base):
    __tablename__ = "workspace_providers"
    workspace_id: Mapped[str] = mapped_column(String, primary_key=True)
    provider_id: Mapped[str] = mapped_column(String, primary_key=True)


class AgentProfile(Base):
    __tablename__ = "agent_profiles"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    display_name: Mapped[str]
    instructions_md: Mapped[str]
    instructions_version: Mapped[int] = mapped_column(default=1)
    model_role: Mapped[str]
    allowed_tools_json: Mapped[str]
    max_level: Mapped[int] = mapped_column(default=1)
    enabled: Mapped[int] = mapped_column(default=1)
    available_from_phase: Mapped[int]
    updated_at: Mapped[str]


class LlmUsage(Base):
    __tablename__ = "llm_usage"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    ts: Mapped[str]
    provider_id: Mapped[str]
    model: Mapped[str]
    role: Mapped[str]
    tokens_in: Mapped[int]
    tokens_out: Mapped[int]
    cost_usd: Mapped[float | None]
    latency_ms: Mapped[int | None]
    ok: Mapped[int]
    error_code: Mapped[str | None]
    fallback: Mapped[int] = mapped_column(default=0)
    run_id: Mapped[str | None]
    agent_id: Mapped[str | None]
    task_id: Mapped[str | None]
    conversation_id: Mapped[str | None]
    workspace_id: Mapped[str | None]
    purpose: Mapped[str | None] = mapped_column(default=None)  # L-1: "learning" for background calls


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    workspace_id: Mapped[str]
    project_id: Mapped[str | None]
    title: Mapped[str | None]
    agent_id: Mapped[str] = mapped_column(default="personal_assistant")
    override_provider_id: Mapped[str | None]
    override_model: Mapped[str | None]
    summary: Mapped[str | None]
    summary_upto_message_id: Mapped[str | None]
    archived: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[str]
    updated_at: Mapped[str]


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    conversation_id: Mapped[str]
    client_msg_id: Mapped[str | None]
    role: Mapped[str]
    content: Mapped[str]
    status: Mapped[str] = mapped_column(default="done")
    error_code: Mapped[str | None] = mapped_column(default=None)
    language: Mapped[str | None] = mapped_column(default=None)
    modality: Mapped[str] = mapped_column(default="text")
    tool_calls_json: Mapped[str | None] = mapped_column(default=None)
    attachments_json: Mapped[str | None] = mapped_column(default=None)
    agent_id: Mapped[str | None] = mapped_column(default=None)
    provider_id: Mapped[str | None] = mapped_column(default=None)
    model: Mapped[str | None] = mapped_column(default=None)
    model_role: Mapped[str | None] = mapped_column(default=None)
    used_json: Mapped[str | None] = mapped_column(default=None)
    tokens_in: Mapped[int | None] = mapped_column(default=None)
    tokens_out: Mapped[int | None] = mapped_column(default=None)
    run_id: Mapped[str | None] = mapped_column(default=None)
    created_at: Mapped[str]


# Insertion order of messages (ULIDs are not ordered within one millisecond).
MESSAGE_ROWID: Any = literal_column("messages.rowid")


def message_rowid_of(message_id: str) -> Any:
    return (
        select(literal_column("rowid")).select_from(Message).where(Message.id == message_id).scalar_subquery()
    )


class Upload(Base):
    __tablename__ = "uploads"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    workspace_id: Mapped[str]
    name: Mapped[str]
    mime: Mapped[str]
    size: Mapped[int]
    sha256: Mapped[str]
    message_id: Mapped[str | None] = mapped_column(default=None)
    created_at: Mapped[str]
    expires_at: Mapped[str | None]


class FeedbackEvent(Base):
    __tablename__ = "feedback_events"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    workspace_id: Mapped[str]
    kind: Mapped[str]
    message_id: Mapped[str | None]
    conversation_id: Mapped[str | None]
    task_id: Mapped[str | None] = mapped_column(default=None)
    skill_id: Mapped[str | None] = mapped_column(default=None)
    content: Mapped[str | None]
    agent_id: Mapped[str | None]
    provider_id: Mapped[str | None]
    model: Mapped[str | None]
    model_role: Mapped[str | None]
    processed: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[str]


# ---------------------------------------------------------------- Phase 3


class MemoryItem(Base):
    __tablename__ = "memory_items"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    workspace_id: Mapped[str]
    project_id: Mapped[str | None] = mapped_column(default=None)
    type: Mapped[str] = mapped_column(default="semantic")
    category: Mapped[str] = mapped_column(default="personal")
    kind: Mapped[str] = mapped_column(default="fact")
    content: Mapped[str]
    subject: Mapped[str | None] = mapped_column(default=None)
    confidence: Mapped[float] = mapped_column(default=1.0)
    status: Mapped[str]
    source_type: Mapped[str]
    source_ref: Mapped[str | None] = mapped_column(default=None)
    valid_from: Mapped[str | None] = mapped_column(default=None)
    valid_until: Mapped[str | None] = mapped_column(default=None)
    importance: Mapped[int] = mapped_column(default=3)
    access_count: Mapped[int] = mapped_column(default=0)
    last_accessed_at: Mapped[str | None] = mapped_column(default=None)
    supersedes_id: Mapped[str | None] = mapped_column(default=None)
    embedding_model: Mapped[str | None] = mapped_column(default=None)
    created_at: Mapped[str]
    updated_at: Mapped[str]


class MemoryEmbedding(Base):
    __tablename__ = "memory_embeddings"
    item_id: Mapped[str] = mapped_column(String, primary_key=True)
    model: Mapped[str]
    dim: Mapped[int]
    vector: Mapped[bytes]
    created_at: Mapped[str]


class LearningProposal(Base):
    """L-1: a card «Принять / Отклонить»; its text is in ``body_enc`` (memory key), evidence is ids only."""

    __tablename__ = "learning_proposals"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    workspace_id: Mapped[str]
    kind: Mapped[str]
    body_enc: Mapped[str]
    evidence_json: Mapped[str]
    risk: Mapped[str]
    status: Mapped[str]  # pending | accepted | rejected | rolled_back | expired
    topic_hash: Mapped[str]
    run_id: Mapped[str | None] = mapped_column(default=None)
    applied_json: Mapped[str | None] = mapped_column(default=None)
    created_at: Mapped[str]
    decided_at: Mapped[str | None] = mapped_column(default=None)
    expires_at: Mapped[str]


class LearningRun(Base):
    __tablename__ = "learning_runs"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    trigger: Mapped[str]  # nightly | manual
    started_at: Mapped[str]
    finished_at: Mapped[str | None] = mapped_column(default=None)
    signals: Mapped[int] = mapped_column(default=0)
    proposals: Mapped[int] = mapped_column(default=0)
    cost_usd: Mapped[float] = mapped_column(default=0.0)
    status: Mapped[str]  # running | ok | no_signals | daily_cap | limit_reached | no_model | failed
    error_code: Mapped[str | None] = mapped_column(default=None)


class ProfileVersion(Base):
    """L-2: one version of the owner's or the DREAMS profile, or the interview draft (``interview``).

    The field texts are in ``fields_enc`` (memory key, bound to the row id); ``changed_fields`` is names only.
    """

    __tablename__ = "profile_versions"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    profile: Mapped[str]  # owner | dreams | interview
    version: Mapped[int]
    status: Mapped[str]  # active | superseded | draft | confirmed | discarded | expired
    fields_enc: Mapped[str]
    source: Mapped[str]  # settings | interview | rollback:<version>
    changed_fields: Mapped[str] = mapped_column(default="[]")
    conversation_id: Mapped[str | None] = mapped_column(default=None)
    created_at: Mapped[str]
    decided_at: Mapped[str | None] = mapped_column(default=None)
    expires_at: Mapped[str | None] = mapped_column(default=None)


# --- CRM-1 (D-74): clients, cases, 9 stages, payments, debts -------------------------------------
# Names, phones, notes and close comments are encrypted with the memory key, bound to the row id.
# ``phone_hmac`` is an HMAC of the normalised phone (the index key), unique: duplicates are found
# without storing the phone in the clear.


class CrmClient(Base):
    __tablename__ = "crm_clients"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name_enc: Mapped[str]
    phone_enc: Mapped[str]
    phone_hmac: Mapped[str]
    country: Mapped[str]
    language: Mapped[str]  # ru | uz | en
    source: Mapped[str]  # telegram | instagram | facebook | site | referral | call | office | other
    note_enc: Mapped[str | None] = mapped_column(default=None)
    archived: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[str]
    updated_at: Mapped[str]


class CrmManager(Base):
    __tablename__ = "crm_managers"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str]
    active: Mapped[int] = mapped_column(default=1)
    user_id: Mapped[int | None] = mapped_column(default=None)  # CRM-3: the manager's own sign-in
    created_at: Mapped[str]


class CrmCase(Base):
    __tablename__ = "crm_cases"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    client_id: Mapped[str]
    brand: Mapped[str]  # dreams | goforvisa
    direction: Mapped[str]  # visa | study | other
    visa_country: Mapped[str]
    visa_type: Mapped[str]
    manager_id: Mapped[str | None] = mapped_column(default=None)
    stage: Mapped[int] = mapped_column(default=1)  # 1..9
    outcome: Mapped[str | None] = mapped_column(default=None)  # stage 8: visa | refusal
    price_minor: Mapped[int | None] = mapped_column(default=None)
    price_currency: Mapped[str | None] = mapped_column(default=None)
    note_enc: Mapped[str | None] = mapped_column(default=None)
    closed_at: Mapped[str | None] = mapped_column(default=None)
    close_reason: Mapped[str | None] = mapped_column(default=None)
    close_comment_enc: Mapped[str | None] = mapped_column(default=None)
    closed_stage: Mapped[int | None] = mapped_column(default=None)
    lead_status_id: Mapped[int | None] = mapped_column(default=None)  # CRM-2: outcome of the last call
    call_date: Mapped[str | None] = mapped_column(default=None)  # CRM-2: «Gaplashilgan sana», YYYY-MM-DD
    doc_template_id: Mapped[str | None] = mapped_column(default=None)  # CRM-2: the checklist's template
    created_at: Mapped[str]
    updated_at: Mapped[str]


class CrmCaseEvent(Base):
    __tablename__ = "crm_case_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[str]
    ts: Mapped[str]
    actor: Mapped[str]
    kind: Mapped[str]  # created | stage | closed | reopened
    from_stage: Mapped[int | None] = mapped_column(default=None)
    to_stage: Mapped[int | None] = mapped_column(default=None)
    data_json: Mapped[str | None] = mapped_column(default=None)


class CrmPayment(Base):
    __tablename__ = "crm_payments"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    case_id: Mapped[str]
    kind: Mapped[str]  # service | consular_fee
    label: Mapped[str]
    amount_minor: Mapped[int]  # USD in cents, UZS in whole sums
    currency: Mapped[str]  # USD | UZS
    due_date: Mapped[str]  # YYYY-MM-DD
    status: Mapped[str] = mapped_column(default="expected")  # expected | received
    received_date: Mapped[str | None] = mapped_column(default=None)
    usd_rate: Mapped[str | None] = mapped_column(default=None)  # UZS per 1 USD, decimal text
    rate_source: Mapped[str | None] = mapped_column(default=None)  # cbu | manual
    rate_date: Mapped[str | None] = mapped_column(default=None)  # the date the CBU set the rate
    usd_minor: Mapped[int | None] = mapped_column(default=None)  # fixed on the day it was received
    created_at: Mapped[str]
    updated_at: Mapped[str]


class CrmFxRate(Base):
    __tablename__ = "crm_fx_rates"
    date: Mapped[str] = mapped_column(String, primary_key=True)  # the day asked for
    currency: Mapped[str] = mapped_column(String, primary_key=True)
    rate: Mapped[str]  # UZS per 1 unit, decimal text
    set_date: Mapped[str]  # the date the CBU set it
    fetched_at: Mapped[str]


# CRM-2 (phase-plans/phase-crm2.md): document checklists, study abroad (university commissions,
# owner only, Personal only), money settings and lead statuses.


class CrmDocTemplate(Base):
    __tablename__ = "crm_doc_templates"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    country: Mapped[str]
    direction: Mapped[str]  # visa | study | other
    visa_type: Mapped[str]
    archived: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[str]
    updated_at: Mapped[str]


class CrmDocTemplateItem(Base):
    __tablename__ = "crm_doc_template_items"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    template_id: Mapped[str]
    position: Mapped[int]
    title: Mapped[str]
    required: Mapped[int] = mapped_column(default=1)
    has_expiry: Mapped[int] = mapped_column(default=0)


class CrmCaseDoc(Base):
    __tablename__ = "crm_case_docs"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    case_id: Mapped[str]
    template_item_id: Mapped[str | None] = mapped_column(default=None)  # None: the owner's own item
    position: Mapped[int]
    title: Mapped[str]
    required: Mapped[int] = mapped_column(default=1)
    has_expiry: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(default="missing")  # missing | present | not_needed
    valid_until: Mapped[str | None] = mapped_column(default=None)
    note_enc: Mapped[str | None] = mapped_column(default=None)
    created_at: Mapped[str]
    updated_at: Mapped[str]


class CrmUniversity(Base):
    __tablename__ = "crm_universities"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str]
    country: Mapped[str]
    kind: Mapped[str]  # percent | fixed
    percent_bp: Mapped[int | None] = mapped_column(default=None)  # 10 % = 1000
    fixed_minor: Mapped[int | None] = mapped_column(default=None)
    currency: Mapped[str | None] = mapped_column(default=None)
    note_enc: Mapped[str | None] = mapped_column(default=None)
    archived: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[str]
    updated_at: Mapped[str]


class CrmCommission(Base):
    __tablename__ = "crm_commissions"
    id: Mapped[str] = mapped_column(String, primary_key=True)
    case_id: Mapped[str]
    university_id: Mapped[str]
    kind: Mapped[str]  # percent | fixed
    percent_bp: Mapped[int | None] = mapped_column(default=None)
    tuition_minor: Mapped[int | None] = mapped_column(default=None)  # in ``currency``
    amount_minor: Mapped[int]  # expected, in ``currency``
    currency: Mapped[str]  # USD | UZS | EUR | CAD | GBP
    due_date: Mapped[str]
    status: Mapped[str] = mapped_column(default="expected")  # expected | received
    received_date: Mapped[str | None] = mapped_column(default=None)
    received_minor: Mapped[int | None] = mapped_column(default=None)
    currency_rate: Mapped[str | None] = mapped_column(default=None)  # UZS per 1 unit of ``currency``
    usd_rate: Mapped[str | None] = mapped_column(default=None)  # UZS per 1 USD
    rate_source: Mapped[str | None] = mapped_column(default=None)  # cbu | manual
    rate_date: Mapped[str | None] = mapped_column(default=None)
    usd_minor: Mapped[int | None] = mapped_column(default=None)  # fixed on the day it was received
    partner_name: Mapped[str | None] = mapped_column(default=None)
    partner_kind: Mapped[str | None] = mapped_column(default=None)  # percent | fixed
    partner_value: Mapped[int | None] = mapped_column(default=None)  # basis points or minor units
    note_enc: Mapped[str | None] = mapped_column(default=None)
    created_at: Mapped[str]
    updated_at: Mapped[str]


class CrmLeadStatus(Base):
    __tablename__ = "crm_lead_statuses"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str]
    hint: Mapped[str]
    color: Mapped[str]
    group_code: Mapped[str]
    position: Mapped[int]
    archived: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[str]


class CrmSetting(Base):
    __tablename__ = "crm_settings"
    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[str]
