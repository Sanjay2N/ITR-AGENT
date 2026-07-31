"""Append-only audit trail for journey events.

Every user action, system computation, and state transition is recorded
as an immutable JourneyEvent. This provides full explainability and
compliance auditing.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field

from app.core.logging import get_logger

log = get_logger(__name__)


class JourneyEvent(BaseModel):
    """An immutable audit event recorded during the journey."""

    event_id: str = Field(default_factory=lambda: __import__("uuid").uuid4().hex)
    journey_id: str
    step: str  # which journey step (e.g., "eligibility", "extraction", "tax")
    action: str  # what happened (e.g., "state_transition", "record_corrected", "tax_computed")
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    actor: str = "system"  # "user" or "system"
    data: dict[str, Any] = Field(default_factory=dict)

    def event_hash(self) -> str:
        """Compute a hash of the event for tamper detection."""
        import json

        content = json.dumps(
            {
                "event_id": self.event_id,
                "journey_id": self.journey_id,
                "step": self.step,
                "action": self.action,
                "timestamp": self.timestamp.isoformat(),
                "actor": self.actor,
                "data": self._sanitize_data(self.data),
            },
            sort_keys=True,
        )
        return hashlib.sha256(content.encode()).hexdigest()

    @staticmethod
    def _sanitize_data(data: dict[str, Any]) -> dict[str, Any]:
        """Remove PII from audit data before hashing."""
        import re

        pan_pattern = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
        sanitized = {}
        for key, value in data.items():
            if isinstance(value, str):
                sanitized[key] = pan_pattern.sub("REDACTED", value)
            elif isinstance(value, dict):
                sanitized[key] = JourneyEvent._sanitize_data(value)
            elif isinstance(value, list):
                sanitized[key] = [
                    JourneyEvent._sanitize_data(v)
                    if isinstance(v, dict)
                    else pan_pattern.sub("REDACTED", str(v))
                    if isinstance(v, str)
                    else v
                    for v in value
                ]
            else:
                sanitized[key] = value
        return sanitized


class AuditTrail:
    """In-memory audit trail (persisted by repository layer)."""

    def __init__(self, journey_id: str) -> None:
        self._journey_id = journey_id
        self._events: list[JourneyEvent] = []

    def record(
        self,
        step: str,
        action: str,
        data: dict[str, Any] | None = None,
        actor: str = "system",
    ) -> JourneyEvent:
        """Record a new audit event."""
        import re

        event = JourneyEvent(
            journey_id=self._journey_id,
            step=step,
            action=action,
            actor=actor,
            data=data or {},
        )

        # Sanitize PII from the stored data
        pan_pattern = re.compile(r"\b[A-Z]{5}[0-9]{4}[A-Z]\b")
        for key, value in list(event.data.items()):
            if isinstance(value, str):
                event.data[key] = pan_pattern.sub("REDACTED", value)

        self._events.append(event)
        log.info(
            "audit_event step=%s action=%s actor=%s",
            step,
            action,
            actor,
        )
        return event

    @property
    def events(self) -> list[JourneyEvent]:
        """Return read-only list of events."""
        return self._events.copy()

    def get_events_for_step(self, step: str) -> list[JourneyEvent]:
        """Return all events for a given step."""
        return [e for e in self._events if e.step == step]

    def to_dict_list(self) -> list[dict[str, Any]]:
        """Serialize all events for API response."""
        return [e.model_dump(mode="json") for e in self._events]

    def restore_events(self, events: list[JourneyEvent]) -> None:
        """Restore previously persisted events (called by repository on load)."""
        self._events.extend(events)
