"""Persist a minimal in-app inbox entry in the same event transaction."""
from __future__ import annotations

import hashlib

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.core.domain.enums import HistoryEventType

RECIPIENTS = {
    HistoryEventType.INCIDENT_DETECTED: ("sre-demo", "platform-demo"),
    HistoryEventType.CAUSE_DECLINED: ("sre-demo", "platform-demo"),
    HistoryEventType.PLAN_PROPOSED: ("platform-demo",),
    HistoryEventType.APPROVAL_DECIDED: ("sre-demo", "platform-demo"),
    HistoryEventType.INCIDENT_RESOLVED: ("sre-demo", "platform-demo", "manager-demo"),
    HistoryEventType.INCIDENT_ESCALATED: ("sre-demo", "platform-demo", "manager-demo"),
    HistoryEventType.KILL_SWITCH_ACTIVATED: ("sre-demo", "platform-demo"),
}


def record_inapp(conn: Connection, event_id: str, event_type: HistoryEventType) -> None:
    for recipient in RECIPIENTS.get(event_type, ()):
        digest = hashlib.sha256(f"{event_id}:{event_type.value}:{recipient}".encode()).hexdigest()
        conn.execute(text("""
            INSERT INTO notifications
                (id,event_id,kind,recipient_alias,dispatch_key,channel,state,payload_digest,time_basis)
            VALUES (:id,:event,:kind,:recipient,:key,'inapp','SENT',:digest,'recorded')
            ON CONFLICT (dispatch_key) DO NOTHING
        """), {"id": "INAPP-" + digest, "event": event_id, "kind": event_type.value,
                "recipient": recipient, "key": digest, "digest": digest})
