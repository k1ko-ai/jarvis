"""Alembic environment: synchronous sqlite3, URL supplied by app.db.engine.alembic_config."""

from __future__ import annotations

from alembic import context
from sqlalchemy import create_engine, event

from app.db.engine import apply_pragmas

config = context.config


def run_migrations_online() -> None:
    engine = create_engine(config.get_main_option("sqlalchemy.url") or "")

    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_connection, _record):  # type: ignore[no-untyped-def]
        apply_pragmas(dbapi_connection)

    with engine.connect() as connection:
        context.configure(connection=connection, render_as_batch=True)
        with context.begin_transaction():
            context.run_migrations()
    engine.dispose()


if context.is_offline_mode():
    raise RuntimeError("offline migrations are not supported")
run_migrations_online()
