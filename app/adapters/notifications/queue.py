"""Transactional default-off notification projection; no HTTP in core requests."""
from __future__ import annotations

import hashlib
import logging
import re
from collections.abc import Sequence
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import SQLAlchemyError

from app.adapters.notifications.audit import delivery_event_on
from app.adapters.notifications.message import TEAMS, TITLES, build_message
from app.adapters.reasoning.context import LOG_PATTERNS
from app.adapters.storage.outbox import Outbox
from app.core.domain.enums import HistoryEventType
from app.extension_flags import telegram_enabled

logger = logging.getLogger(__name__)


def one(conn: Connection, sql: str, **params: Any) -> dict[str, Any] | None:
    row = conn.execute(text(sql), params).mappings().one_or_none()
    return dict(row) if row is not None else None


def project(conn: Connection, event_id: str, kind: str, entity: str,
            after: dict[str, Any]) -> tuple[str, str, str]:
    incident = one(conn, """
        SELECT i.*,s.owning_team,r.adapter_mode FROM incidents i
        LEFT JOIN services s ON s.id=i.service_id
        LEFT JOIN fixture_runs r ON r.run_id=i.run_id WHERE i.id=:id
    """, id=entity)
    if incident is None:
        if kind not in {"kill_switch_activated", "telegram_test_requested", "guardrail_triggered"}:
            raise ValueError("Missing incident")
        health: tuple[str, str] | None = None
        if kind == "guardrail_triggered" and "alert_name" in after:
            health = (after["alert_name"], after["state"])
        return "fallback", "recorded", build_message(kind, event_id, None, self_alert=health)
    alias = incident["owning_team"]
    if alias not in TEAMS:
        alias = "fallback"
    basis = "fixture_replay" if incident["adapter_mode"] == "fixture" else "recorded"
    action = one(conn, """
        SELECT a.* FROM remediation_actions a JOIN remediation_plans p ON p.id=a.plan_id
        WHERE a.incident_id=:id ORDER BY p.created_at DESC,p.id DESC,
            CASE WHEN a.execution_state='PROPOSED' THEN 0 ELSE 1 END,a.action_number
        LIMIT 1
    """, id=entity)
    if after.get("notification_action_id") is not None:
        action = one(conn, "SELECT * FROM remediation_actions WHERE id=:id AND incident_id=:inc",
                     id=after["notification_action_id"], inc=entity)
        if action is None:
            raise ValueError("Exact action missing")
    report = None
    if kind == "twin_report_recorded":
        report = one(conn, """
            SELECT t.* FROM twin_runs t JOIN remediation_actions a ON a.id=t.action_id
            WHERE t.id=:report AND t.incident_id=:id
            AND t.candidate_args_digest=a.args_digest
        """, report=after.get("report_id"), id=entity)
        if report is None:
            raise ValueError("Exact simulation missing")
        action = one(conn, "SELECT * FROM remediation_actions WHERE id=:id",
                     id=report["action_id"])
    elif action is not None:
        report = one(conn, """
            SELECT * FROM twin_runs WHERE incident_id=:id AND action_id=:action
            AND candidate_args_digest=:digest ORDER BY completed_at DESC,id DESC LIMIT 1
        """, id=entity, action=action["id"], digest=action["args_digest"])
    # Prefer exact topology ownership of the affected configuration object.
    target = action["target"] if action is not None else None
    claim = incident.get("attributed_cause")
    if target is None and isinstance(claim, dict) and (
        incident["decision_state"] in {"CONFIRMED", "OVERRIDDEN"}
    ):
        target = f'{claim["object_kind"]}/{claim["object_name"]}'
    if target is not None:
        owners: Sequence[str] = conn.execute(text("""
            SELECT DISTINCT owning_team FROM services
            WHERE control_plane_objects @> jsonb_build_array(CAST(:target AS text))
            ORDER BY owning_team LIMIT 2
        """), {"target": target}).scalars().all()
        alias = owners[0] if len(owners) == 1 and owners[0] in TEAMS else "fallback"
    verification = None
    if kind == "recovery_verified":
        verification = one(conn, """
            SELECT * FROM verifications WHERE incident_id=:id AND id=:verification
        """, id=entity, verification=after.get("notification_verification_id"))
    approval = None
    if action is not None:
        approval = one(conn, """
            SELECT decision FROM approvals WHERE action_id=:id AND args_digest=:digest
            ORDER BY decided_at DESC,id DESC LIMIT 1
        """, id=action["id"], digest=action["args_digest"])
    counts = None
    categories: set[str] = set()
    if incident["run_id"]:
        row = one(conn, """
            SELECT count(*) AS total,count(*) FILTER (WHERE outcome='error') AS errors
            FROM (
              SELECT DISTINCT ON (coalesce(request_identity,raw_req_id)) outcome
              FROM request_observations WHERE run_id=:run AND service=:service
              AND attempt_number=1 AND NOT is_canary AND NOT mesh_rejected
              ORDER BY coalesce(request_identity,raw_req_id),timestamp,id LIMIT 100001
            ) q
        """, run=incident["run_id"], service=incident["service_id"])
        if row is not None and row["total"] <= 100000:
            counts = (int(row["total"]), int(row["errors"]))
        for log in conn.execute(text("""
            SELECT l.message FROM log_lines l JOIN incident_observations o
            ON o.observation_id=l.id WHERE o.incident_id=:id AND o.observation_kind='log'
            AND l.run_id=:run ORDER BY l.id LIMIT 100
        """), {"id": entity, "run": incident["run_id"]}).mappings():
            categories.update(name for name, pattern in LOG_PATTERNS.items()
                              if re.search(pattern, str(log["message"])[:4096], re.I))
    message = build_message(kind, event_id, incident, action=action, report=report,
                            verification=verification, counts=counts,
                            categories=tuple(sorted(categories)), approval=approval, basis=basis,
                            provider=after.get("notification_provider"))
    return str(alias), basis, message


def record_on(conn: Connection, event_id: str, event_type: HistoryEventType,
              entity: str, after: dict[str, Any]) -> None:
    if not telegram_enabled() or event_type.value not in TITLES:
        return
    kind = event_type.value
    key = hashlib.sha256(f"telegram:{event_id}:{kind}".encode()).hexdigest()
    identifier = "TG-" + key
    try:
        with conn.begin_nested():
            try:
                alias, basis, projected = project(conn, event_id, kind, entity, after)
                message: str | None = projected
            except (ValueError, TypeError, KeyError, OverflowError):
                alias, basis, message = "fallback", "recorded", None
            state = "PENDING" if message is not None else "BLOCKED"
            digest = hashlib.sha256((message or "blocked").encode()).hexdigest()
            inserted: str | None = conn.execute(text("""
                INSERT INTO notifications(id,event_id,kind,recipient_alias,dispatch_key,
                    channel,state,payload_digest,time_basis,last_error)
                VALUES (:id,:event,:kind,:alias,:key,'telegram',:state,:digest,:basis,:error)
                ON CONFLICT(dispatch_key) DO NOTHING RETURNING id
            """), {"id": identifier, "event": event_id, "kind": kind, "alias": alias,
                   "key": key, "state": state, "digest": digest, "basis": basis,
                   "error": None if message is not None else "privacy_or_projection_denied"}
            ).scalar_one_or_none()
            if inserted is not None:
                if message is not None:
                    Outbox.enqueue_on(conn, identifier, key, "send_notification", event_id,
                                      {"notification_id": identifier, "message": message,
                                       "kind": kind, "recipient_alias": alias})
                else:
                    delivery_event_on(conn, identifier, event_id, kind, alias, digest,
                                      "BLOCKED", 0, "privacy_or_projection_denied")
    except (SQLAlchemyError, ValueError):
        logger.warning("Telegram projection unavailable; core event retained")
