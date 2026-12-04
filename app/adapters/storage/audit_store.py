"""Transactional append-only AuditStore; allocate sequences within the caller transaction."""
from __future__ import annotations

import asyncio
import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection, RowMapping

from app.adapters.storage.postgres import Database
from app.core.domain.enums import HistoryEventType, Role
from app.core.domain.errors import InvalidStateTransitionError
from app.core.events.types import DomainEvent


class AuditStore:
    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def append_on(
        conn: Connection, events: tuple[DomainEvent, ...], expected_version: int | None = None
    ) -> None:
        if not events:
            return
        stream = events[0].stream_id
        if not stream or any(event.stream_id != stream for event in events):
            raise ValueError("Append must contain exactly one event stream")
        # Serialize allocation and stream sequence checks. Caller locks aggregate first.
        conn.execute(text(
            "SELECT last_seq FROM audit_sequence_state WHERE singleton_id=1 FOR UPDATE"
        ))
        previous = int(conn.execute(text(
            "SELECT coalesce(max(stream_seq),0) FROM domain_events WHERE stream_id=:stream"
        ), {"stream": stream}).scalar_one())
        if expected_version is not None and expected_version != previous:
            raise InvalidStateTransitionError("Stale event stream", "Reload current stream version")
        if any(event.sequence != previous + i + 1 for i, event in enumerate(events)):
            raise InvalidStateTransitionError(
                "Invalid event sequence", "Expected contiguous stream"
            )
        first = int(conn.execute(text("SELECT mu_allocate_audit_range(:count)"),
                                 {"count": len(events)}).scalar_one())
        for i, event in enumerate(events):
            conn.execute(text("""
                INSERT INTO domain_events
                (audit_seq,id,stream_id,stream_seq,entity_id,event_type,stage,actor,role,
                 timestamp,note,before_value,after_value,evidence_ids)
                VALUES (:seq,:id,:stream,:version,:entity,:type,:stage,:actor,:role,:ts,:note,
                        CAST(:before AS jsonb),CAST(:after AS jsonb),CAST(:evidence AS jsonb))
            """), {
                "seq": first+i, "id": event.event_id, "stream": stream,
                "version": event.sequence, "entity": event.entity_id,
                "type": event.event_type.value, "stage": event.stage, "actor": event.actor,
                "role": event.role.value, "ts": event.timestamp, "note": event.note,
                "before": json.dumps(event.before_value, allow_nan=False),
                "after": json.dumps(event.after_value, allow_nan=False),
                "evidence": json.dumps(event.evidence_ids, allow_nan=False),
            })

    def _append(self, events: tuple[DomainEvent, ...], expected_version: int | None) -> None:
        with self.db.transaction() as conn:
            self.append_on(conn, events, expected_version)

    async def append(
        self, events: tuple[DomainEvent, ...], expected_version: int | None = None
    ) -> None:
        await asyncio.to_thread(self._append, events, expected_version)

    @staticmethod
    def _event(row: RowMapping) -> DomainEvent:
        return DomainEvent(
            event_id=row["id"], stream_id=row["stream_id"], sequence=row["stream_seq"],
            entity_id=row["entity_id"], event_type=HistoryEventType(row["event_type"]),
            stage=row["stage"], actor=row["actor"], role=Role(row["role"]),
            timestamp=row["timestamp"], note=row["note"], before_value=row["before_value"],
            after_value=row["after_value"], evidence_ids=tuple(row["evidence_ids"]),
        )

    def _read_stream(self, stream_id: str) -> tuple[DomainEvent, ...]:
        with self.db.engine.connect() as conn:
            rows = conn.execute(text(
                "SELECT * FROM domain_events WHERE stream_id=:id ORDER BY stream_seq"
            ), {"id": stream_id}).mappings()
            return tuple(self._event(row) for row in rows)

    async def read_stream(self, stream_id: str) -> tuple[DomainEvent, ...]:
        return await asyncio.to_thread(self._read_stream, stream_id)

    def history(self, entity_id: str) -> list[dict[str, Any]]:
        with self.db.engine.connect() as conn:
            return [dict(row) for row in conn.execute(text(
                "SELECT * FROM domain_events WHERE entity_id=:id ORDER BY audit_seq"
            ), {"id": entity_id}).mappings()]

    def events_after(self, seq: int, limit: int = 100) -> list[dict[str, Any]]:
        if seq < 0 or not 1 <= limit <= 1000:
            raise ValueError("Invalid event pagination")
        with self.db.engine.connect() as conn:
            return [dict(row) for row in conn.execute(text(
                "SELECT * FROM domain_events WHERE audit_seq>:seq ORDER BY audit_seq LIMIT :lim"
            ), {"seq": seq, "lim": limit}).mappings()]
