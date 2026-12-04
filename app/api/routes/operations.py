"""Authenticated operator projections and bounded, sanitized audit reports."""
from __future__ import annotations

import os
from datetime import UTC, datetime
from typing import Any

import httpx
from fastapi import APIRouter
from sqlalchemy import select, text

from app.adapters.storage.privacy_sanitizer import Denied, sanitize_for_purpose
from app.api.auth import CurrentPrincipal
from app.api.routes.read import State, encoded, event_on
from app.core.domain.enums import HistoryEventType, Role
from app.core.domain.errors import ForbiddenError, InvalidInputError
from app.extension_flags import telegram_enabled
from app.worker.observer import ALERTS, rules_states, snapshot

router = APIRouter()
REPORT_LIMIT = 1000

FIELDS = {
    "incident": ("id", "run_id", "service_id", "summary", "severity", "status",
                 "decision_state", "autonomy_level", "error_budget_remaining",
                 "error_budget_consumed", "created_at", "updated_at", "version"),
    "trajectory": ("id", "agent_run_id", "step_number", "model_version", "input_digest",
                   "reasoning_summary", "tool_name", "tool_args", "tool_result",
                   "guardrail_decisions", "token_count", "duration_ms", "created_at"),
    "plans": ("id", "ladder_level", "approval_state", "plan_digest", "created_at"),
    "actions": ("id", "plan_id", "action", "target", "args_digest", "execution_state",
                "dry_run_verdict", "created_at"),
    "approvals": ("id", "action_id", "plan_id", "args_digest", "target_version", "decision",
                  "approver_actor", "approver_role", "rationale", "expires_at", "decided_at"),
    "verification": ("id", "action_id", "verification_status", "cause_removed",
                     "symptom_resolved", "coverage_pct", "before_sli", "after_sli",
                     "evidence_ids", "hold_seconds", "verified_by", "created_at"),
    "corrections": ("id", "failure_mechanism", "actor", "rationale", "policy_version",
                    "previous_claim", "corrected_claim", "created_at"),
    "queries": ("id", "backend", "result_count", "result_ids", "gap_reason", "executed_at"),
    "timeline": ("audit_seq", "id", "stream_seq", "event_type", "stage", "actor", "role",
                 "timestamp", "note", "evidence_ids"),
}


def report_row(row: dict[str, Any], section: str, role: Role) -> dict[str, Any]:
    """Allowlist fields and inspect each value; never emit raw snapshots or credentials."""
    result: dict[str, Any] = {}
    for key in FIELDS[section]:
        if key not in row:
            continue
        value = encoded(row[key])
        checked = sanitize_for_purpose({key: value}, role, "audit_export", "incident report")
        result[key] = "[withheld by privacy gate]" if isinstance(checked, Denied) else value
    return result


@router.get("/platform/health")
def platform_health(principal: CurrentPrincipal, app: State) -> dict[str, Any]:
    principal.require("read")
    db = app.database()
    stats = snapshot(db)
    alerts = app.repositories().list("self_alerts", limit=REPORT_LIMIT)
    observed: dict[str, bool] = {}
    reachable = False
    try:
        response = httpx.get(
            (os.getenv("PROMETHEUS_URL") or "http://metrics:9090").rstrip("/")
            + "/api/v1/rules", timeout=2,
        ).raise_for_status().json()
        observed = rules_states(response)
        reachable = response.get("status") == "success"
    except (httpx.HTTPError, ValueError, TypeError, AttributeError):
        pass
    return {
        "observed_at": datetime.now(UTC), "database": True, **stats,
        "worker_required": os.getenv("REQUIRE_WORKER", "false").lower() == "true",
        "prometheus_reachable": reachable,
        "rules": [{"name": name, "state": (
            "FIRING" if observed[name] else "INACTIVE"
        ) if name in observed else "UNKNOWN"} for name in ALERTS],
        "recorded_alerts": alerts,
        "history_limit": REPORT_LIMIT,
    }


@router.get("/incidents/{id}/audit-report")
def audit_report(id: str, principal: CurrentPrincipal, app: State) -> dict[str, Any]:
    principal.require("read")
    if principal.role == Role.VIEWER:
        raise ForbiddenError("Audit export forbidden", "Use an authorized reviewer")
    repo = app.repositories()
    sections: dict[str, Any] = {}
    truncated: list[str] = []
    # Repeatable read provides one coherent read-only snapshot of the stored records.
    with repo.db.engine.connect().execution_options(isolation_level="REPEATABLE READ") as conn:
        row = repo.get_on(conn, "incidents", id=id)
        sections["incident"] = report_row(row, "incident", principal.role)
        cause = encoded(row["attributed_cause"])
        check = sanitize_for_purpose({"attribution": cause}, principal.role,
                                     "audit_export", "incident report")
        sections["attribution"] = (
            "[withheld by privacy gate]" if isinstance(check, Denied) else cause
        )
        for section, name in (
            ("trajectory", "agent_trajectories"), ("plans", "remediation_plans"),
            ("actions", "remediation_actions"), ("verification", "verifications"),
            ("corrections", "operator_corrections"), ("queries", "query_records"),
        ):
            rows = repo.list_on(conn, name, {"incident_id": id}, limit=REPORT_LIMIT + 1)
            if len(rows) > REPORT_LIMIT:
                truncated.append(section)
            sections[section] = [report_row(r, section, principal.role)
                                 for r in rows[:REPORT_LIMIT]]
        plan = repo.table("remediation_plans")
        approval = repo.table("approvals")
        approvals = conn.execute(select(approval).join(
            plan, approval.c.plan_id == plan.c.id,
        ).where(plan.c.incident_id == id).order_by(approval.c.id)
            .limit(REPORT_LIMIT + 1)).mappings().all()
        events = conn.execute(text("""
            SELECT audit_seq,id,stream_seq,event_type,stage,actor,role,timestamp,note,evidence_ids
            FROM domain_events WHERE entity_id=:id ORDER BY audit_seq LIMIT :lim
        """), {"id": id, "lim": REPORT_LIMIT + 1}).mappings().all()
        for section, selected in (("approvals", approvals), ("timeline", events)):
            if len(selected) > REPORT_LIMIT:
                truncated.append(section)
            sections[section] = [report_row(dict(r), section, principal.role)
                                 for r in selected[:REPORT_LIMIT]]
    return {
        "schema": "mu-incident-audit-v1", "generated_at": datetime.now(UTC),
        "incident_id": id, "sections": sections, "truncated_sections": truncated,
        "limitations": [
            "Recorded evidence only; hypotheses are not confirmed attribution.",
            "Privacy-filtered projection, not a complete raw audit database dump.",
            "No blockchain attestation. Missing records are not proof of success.",
        ],
    }


@router.get("/notifications")
def notifications(principal: CurrentPrincipal, app: State) -> list[dict[str, Any]]:
    principal.require("read")
    with app.database().engine.connect() as conn:
        return [dict(row) for row in conn.execute(text("""
            SELECT n.id,n.event_id,n.kind,n.state,n.channel,n.created_at,e.entity_id,
                   n.attempts,n.recipient_alias,n.last_error
            FROM notifications n LEFT JOIN domain_events e ON e.id=n.event_id
            WHERE (n.channel='inapp' AND n.recipient_alias=:actor)
               OR (n.channel='telegram' AND :operator)
            ORDER BY n.created_at DESC,n.id DESC LIMIT 200
        """), {"actor": principal.actor_id,
                   "operator": principal.role in {Role.PLATFORM_ENGINEER, Role.SECURITY_REVIEWER}}
        ).mappings()]


@router.post("/notifications/test")
def test_notification(principal: CurrentPrincipal, app: State) -> dict[str, Any]:
    principal.require("agent:control")
    if not telegram_enabled():
        raise InvalidInputError("Telegram disabled", "Enable in isolated demo configuration")
    with app.database().transaction() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(6181802)"))
        recent: bool = conn.execute(text("""
            SELECT EXISTS(SELECT 1 FROM domain_events WHERE entity_id='TELEGRAM-TEST'
                AND event_type='telegram_test_requested'
                AND timestamp>now()-interval '30 seconds')
        """)).scalar_one()
        if recent:
            raise InvalidInputError("Recent test already queued", "Check notification status")
        event_id = event_on(conn, "TELEGRAM-TEST", HistoryEventType.TELEGRAM_TEST_REQUESTED,
                            principal, "Explicit operator notification test", {}, {})
        return {"event_id": event_id, "status": "recorded; inspect inbox for delivery"}
