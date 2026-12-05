"""Small SQLite bootstrap; product schemas and migrations belong to later phases."""

from __future__ import annotations

import sqlite3
from pathlib import Path


def initialize_database(data_dir: Path) -> Path:
    """Create the local database and a Phase 0 metadata table."""
    data_dir.mkdir(parents=True, exist_ok=True)
    database_path = data_dir / "jarvis.db"
    with sqlite3.connect(database_path, timeout=5) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("PRAGMA foreign_keys=ON")
        connection.execute("PRAGMA busy_timeout=5000")
        connection.execute(
            "CREATE TABLE IF NOT EXISTS app_meta ("
            "key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT OR IGNORE INTO app_meta (key, value) VALUES (?, ?)",
            ("schema_phase", "0"),
        )
    return database_path


def check_database(database_path: Path) -> bool:
    """Return whether SQLite can read the initialized database."""
    if not database_path.is_file():
        return False
    try:
        with sqlite3.connect(database_path, timeout=2) as connection:
            result = connection.execute("PRAGMA quick_check").fetchone()
        return result == ("ok",)
    except sqlite3.Error:
        return False
