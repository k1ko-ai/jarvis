"""ORM mappings for the Phase 1 tables. The schema itself is owned by Alembic migrations."""

from __future__ import annotations

from sqlalchemy import Integer, String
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
    created_at: Mapped[str]
    started_at: Mapped[str | None]
    completed_at: Mapped[str | None]
    updated_at: Mapped[str]
