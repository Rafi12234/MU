"""Notification delivery audit; no bot token, chat identifier or message text."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.adapters.storage.audit_store import AuditStore
from app.core.domain.enums import HistoryEventType, Role
from app.core.events.types import DomainEvent


def delivery_event_on(
    conn: Connection, notification_id: str, source_event: str, kind: str,
    alias: str, digest: str, state: str, attempts: int, error: str | None,
) -> None:
    event_type = {
        "SENT": HistoryEventType.NOTIFICATION_SENT,
        "BLOCKED": HistoryEventType.NOTIFICATION_BLOCKED,
        "FAILED": HistoryEventType.NOTIFICATION_FAILED,
        "PENDING": HistoryEventType.NOTIFICATION_FAILED,
    }[state]
    entity = str(conn.execute(text(
        "SELECT entity_id FROM domain_events WHERE id=:id"
    ), {"id": source_event}).scalar_one())
    version = int(conn.execute(text("""
        SELECT coalesce(max(stream_seq),0) FROM domain_events WHERE stream_id=:id
    """), {"id": notification_id}).scalar_one())
    # Serialized by the notification/outbox row, not the incident stream.
    AuditStore.append_on(conn, (DomainEvent(
        event_id="EVT-" + uuid.uuid4().hex, stream_id=notification_id, sequence=version + 1,
        entity_id=entity, event_type=event_type, stage="notification",
        actor="telegram-notifier", role=Role.SRE, timestamp=datetime.now(UTC),
        note="Notify-only delivery status",
        after_value={"notification_id": notification_id, "source_event": source_event,
                     "kind": kind, "recipient_alias": alias, "payload_digest": digest,
                     "state": state, "attempts": attempts, "error_code": error},
    ),), expected_version=version)
