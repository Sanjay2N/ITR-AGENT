"""Repository layer: persistence for journeys, documents, and audit events.

Each repository wraps the SQLite connection with domain-specific CRUD operations.
The JourneyRepository serializes/deserializes JourneyContext as JSON.
"""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from app.ingestion.models import DocumentRecord
from app.orchestration.audit import JourneyEvent
from app.orchestration.context import JourneyContext
from app.orchestration.journey import Journey
from app.orchestration.states import JourneyState
from app.storage.database import Database, _now_iso

__all__ = ["JourneyRepository", "DocumentRepository", "AuditRepository"]


class JourneyRepository:
    """Persist and retrieve Journey objects with their full context."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def create(self, journey: Journey) -> None:
        """Create a new journey record and persist its audit events."""
        ctx = journey.context
        with self._db._connect() as conn:
            conn.execute(
                "INSERT INTO journeys (id, state, context_json, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    journey.id,
                    ctx.current_state.value,
                    ctx.model_dump_json(exclude_none=False),
                    _now_iso(),
                    _now_iso(),
                ),
            )
            self._save_audit_events(conn, journey)
            conn.commit()

    def get(self, journey_id: str) -> Journey:
        """Retrieve a journey by ID, restoring context + audit trail."""
        with self._db._connect() as conn:
            row = conn.execute(
                "SELECT id, state, context_json, created_at, updated_at FROM journeys WHERE id = ?",
                (journey_id,),
            ).fetchone()

        if row is None:
            raise KeyError(f"Journey not found: {journey_id}")

        ctx = JourneyContext.model_validate_json(row["context_json"])
        journey = Journey(journey_id=row["id"], context=ctx)

        # Restore audit events from DB
        events = self._load_audit_events(journey_id)
        journey.audit.restore_events(events)

        return journey

    def exists(self, journey_id: str) -> bool:
        """Check whether a journey exists by ID."""
        with self._db._connect() as conn:
            row = conn.execute("SELECT 1 FROM journeys WHERE id = ?", (journey_id,)).fetchone()
        return row is not None

    def update_context(self, journey_id: str, context: JourneyContext) -> None:
        """Serialize and persist the journey context. Atomic update of state + context."""
        with self._db._connect() as conn:
            conn.execute(
                "UPDATE journeys SET state = ?, context_json = ?, updated_at = ? WHERE id = ?",
                (
                    context.current_state.value,
                    context.model_dump_json(exclude_none=False),
                    _now_iso(),
                    journey_id,
                ),
            )
            conn.commit()

    def update_journey(self, journey: Journey) -> None:
        """Persist context + any new audit events. Call after each journey operation."""
        ctx = journey.context
        with self._db._connect() as conn:
            conn.execute(
                "UPDATE journeys SET state = ?, context_json = ?, updated_at = ? WHERE id = ?",
                (
                    ctx.current_state.value,
                    ctx.model_dump_json(exclude_none=False),
                    _now_iso(),
                    journey.id,
                ),
            )
            self._save_audit_events(conn, journey)
            conn.commit()

    def update_state(self, journey_id: str, state: JourneyState) -> None:
        """Update only the journey's state (lighter than full context update)."""
        with self._db._connect() as conn:
            conn.execute(
                "UPDATE journeys SET state = ?, updated_at = ? WHERE id = ?",
                (state.value, _now_iso(), journey_id),
            )
            conn.commit()

    def save(self, journey: Journey) -> None:
        """Insert or update a journey, including audit events."""
        ctx = journey.context
        with self._db._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO journeys (id, state, context_json, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (
                    journey.id,
                    ctx.current_state.value,
                    ctx.model_dump_json(exclude_none=False),
                    _now_iso(),
                    _now_iso(),
                ),
            )
            self._save_audit_events(conn, journey)
            conn.commit()

    def _save_audit_events(self, conn: sqlite3.Connection, journey: Journey) -> None:
        """Persist only audit events not already in the database."""
        existing = conn.execute(
            "SELECT event_id FROM audit_events WHERE journey_id = ?",
            (journey.id,),
        ).fetchall()
        existing_ids = {row[0] for row in existing}

        for event in journey.audit.events:
            if event.event_id in existing_ids:
                continue
            conn.execute(
                "INSERT INTO audit_events (event_id, journey_id, step, action, "
                "timestamp, actor, data_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    event.event_id,
                    event.journey_id,
                    event.step,
                    event.action,
                    event.timestamp.isoformat(),
                    event.actor,
                    json.dumps(event.data, default=str),
                ),
            )

    def _load_audit_events(self, journey_id: str) -> list[JourneyEvent]:
        """Load all audit events for a journey from the database."""
        with self._db._connect() as conn:
            rows = conn.execute(
                "SELECT event_id, journey_id, step, action, timestamp, actor, data_json "
                "FROM audit_events WHERE journey_id = ? ORDER BY timestamp ASC",
                (journey_id,),
            ).fetchall()
        return [
            JourneyEvent(
                event_id=row["event_id"],
                journey_id=row["journey_id"],
                step=row["step"],
                action=row["action"],
                timestamp=_parse_iso(row["timestamp"]),
                actor=row["actor"],
                data=json.loads(row["data_json"]) if row["data_json"] else {},
            )
            for row in rows
        ]

    def list_journeys(self, limit: int = 100) -> list[tuple[str, str]]:
        """Return (id, state) pairs for all journeys."""
        with self._db._connect() as conn:
            rows = conn.execute(
                "SELECT id, state FROM journeys ORDER BY updated_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [(row["id"], row["state"]) for row in rows]

    def get_events(self, journey_id: str) -> list[JourneyEvent]:
        """Retrieve all audit events for a journey."""
        return self._load_audit_events(journey_id)


class DocumentRepository:
    """Persist and retrieve DocumentRecord metadata."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def create(self, doc: DocumentRecord) -> None:
        """Store a document record. Does not store the file bytes — they live on disk."""
        with self._db._connect() as conn:
            conn.execute(
                "INSERT INTO documents (id, journey_id, file_hash, mime_type, "
                "original_name, storage_path, file_size, document_type, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    doc.id,
                    doc.journey_id,
                    doc.file_hash,
                    doc.mime_type,
                    doc.original_name,
                    doc.storage_path,
                    doc.file_size,
                    doc.document_type.value,
                    doc.status.value,
                    doc.created_at,
                ),
            )
            conn.commit()

    def get(self, doc_id: str) -> DocumentRecord | None:
        """Retrieve a document record by ID."""
        with self._db._connect() as conn:
            row = conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()

        if row is None:
            return None

        return DocumentRecord(
            id=row["id"],
            journey_id=row["journey_id"],
            file_hash=row["file_hash"],
            original_name=row["original_name"],
            mime_type=row["mime_type"],
            file_size=row["file_size"],
            document_type=_parse_document_type(row["document_type"]),
            status=_parse_document_status(row["status"]),
            storage_path=row["storage_path"],
            storage_filename=row["file_hash"],
            created_at=row["created_at"],
        )

    def list_by_journey(self, journey_id: str) -> list[DocumentRecord]:
        """Return all documents for a journey."""
        with self._db._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM documents WHERE journey_id = ? ORDER BY created_at ASC",
                (journey_id,),
            ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def update_status(self, doc_id: str, status: str) -> None:
        """Update a document's status."""
        with self._db._connect() as conn:
            conn.execute("UPDATE documents SET status = ? WHERE id = ?", (status, doc_id))
            conn.commit()

    def update_text(self, doc_id: str, text: str, confidence: str) -> None:
        """Update extracted text and confidence for a document."""
        with self._db._connect() as conn:
            conn.execute(
                "UPDATE documents SET status = ? WHERE id = ?",
                ("text_extracted", doc_id),
            )
            conn.commit()

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> DocumentRecord:
        from app.ingestion.models import DocumentStatus, DocumentType

        return DocumentRecord(
            id=row["id"],
            journey_id=row["journey_id"],
            file_hash=row["file_hash"],
            original_name=row["original_name"],
            mime_type=row["mime_type"],
            file_size=row["file_size"],
            document_type=DocumentType(row["document_type"])
            if row["document_type"]
            else DocumentType.OTHER,
            status=DocumentStatus(row["status"]) if row["status"] else DocumentStatus.UPLOADED,
            storage_path=row["storage_path"],
            storage_filename=row["file_hash"],
            created_at=row["created_at"],
        )


class AuditRepository:
    """Append-only persistence for audit events."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def append(self, event: JourneyEvent) -> None:
        """Append a new audit event. Never updates or deletes."""
        with self._db._connect() as conn:
            conn.execute(
                "INSERT INTO audit_events (event_id, journey_id, step, action, "
                "timestamp, actor, data_json) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    event.event_id,
                    event.journey_id,
                    event.step,
                    event.action,
                    event.timestamp.isoformat(),
                    event.actor,
                    json.dumps(event.data, default=str),
                ),
            )
            conn.commit()

    def list_events(self, journey_id: str) -> list[JourneyEvent]:
        """Retrieve all audit events for a journey, ordered by timestamp."""
        with self._db._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_events WHERE journey_id = ? ORDER BY timestamp ASC",
                (journey_id,),
            ).fetchall()
        return [
            JourneyEvent(
                event_id=row["event_id"],
                journey_id=row["journey_id"],
                step=row["step"],
                action=row["action"],
                timestamp=_parse_iso(row["timestamp"]),
                actor=row["actor"],
                data=json.loads(row["data_json"]) if row["data_json"] else {},
            )
            for row in rows
        ]


def _parse_iso(ts: str) -> Any:
    from datetime import datetime

    return datetime.fromisoformat(ts)


def _parse_document_type(raw: str | None) -> Any:
    from app.ingestion.models import DocumentType

    return DocumentType(raw) if raw else DocumentType.OTHER


def _parse_document_status(raw: str | None) -> Any:
    from app.ingestion.models import DocumentStatus

    return DocumentStatus(raw) if raw else DocumentStatus.UPLOADED


# Re-export for backward compat
__all__ = ["JourneyRepository", "DocumentRepository", "AuditRepository"]
