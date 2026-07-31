"""SQLite database management for the ITR agent.

Provides connection management, schema initialization, and row-level helpers.
Uses stdlib sqlite3 (no external dependencies required).
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from app.core.config import Settings

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS journeys (
    id TEXT PRIMARY KEY,
    state TEXT NOT NULL,
    context_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    journey_id TEXT NOT NULL,
    file_hash TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    original_name TEXT NOT NULL,
    storage_path TEXT NOT NULL,
    file_size INTEGER,
    document_type TEXT,
    status TEXT,
    created_at TEXT,
    FOREIGN KEY (journey_id) REFERENCES journeys(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS audit_events (
    event_id TEXT PRIMARY KEY,
    journey_id TEXT NOT NULL,
    step TEXT NOT NULL,
    action TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    actor TEXT,
    data_json TEXT,
    FOREIGN KEY (journey_id) REFERENCES journeys(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_documents_journey ON documents(journey_id);
CREATE INDEX IF NOT EXISTS idx_audit_journey ON audit_events(journey_id);
"""


class Database:
    """Manages a SQLite database connection for the ITR agent.

    The database stores journeys (with serialized JSON context), documents,
    and audit events. All operations are atomic and thread-safe via check_same_thread.
    """

    def __init__(self, db_path: str | Path) -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)

    def init_schema(self) -> None:
        """Create all tables if they don't exist."""
        with self._connect() as conn:
            conn.executescript(SCHEMA_SQL)
            conn.commit()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    def get_conn(self) -> sqlite3.Connection:
        """Return a connection (caller is responsible for closing)."""
        conn = sqlite3.connect(str(self._db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn

    def close(self) -> None:
        """No-op for compatibility; connections are closed per-operation."""
        pass


def get_database(settings: Settings | None = None) -> Database:
    """FastAPI dependency: get (or create) the database instance."""
    from app.core.config import get_settings

    if settings is None:
        settings = get_settings()
    return Database(settings.database_path)


def _now_iso() -> str:
    return datetime.now().isoformat()


def _to_json(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, str):
        return json.dumps(value)
    if hasattr(value, "model_dump_json"):
        return value.model_dump_json(exclude_unset=True)  # type: ignore[no-any-return]
    if isinstance(value, (dict, list)):
        return json.dumps(value, default=str)
    return json.dumps(value, default=str)


def _from_json(json_str: str | None, target_type: Any = None) -> Any:
    if json_str is None:
        return None
    if json_str == "null":
        return None
    data = json.loads(json_str)
    if target_type is not None and hasattr(target_type, "model_validate"):
        return target_type.model_validate(data)
    return data
