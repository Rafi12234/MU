"""Bounded Telegram report projection, never raw logs or model free text."""
from __future__ import annotations

import hashlib
import html
import math
import re
from collections.abc import Mapping
from typing import Any

from app.adapters.storage.privacy_sanitizer import Denied, sanitize_for_purpose
from app.core.domain.enums import Role

TITLES = {
    "incident_detected": "INCIDENT DETECTED",
    "cause_declined": "REVIEW REQUIRED - cause unconfirmed",
    "cause_attributed": "ATTRIBUTION RECORDED",
    "plan_proposed": "APPROVAL REQUIRED - proposed solution",
    "approval_requested": "APPROVAL REQUIRED - next scope",
    "approval_decided": "APPROVAL DECISION RECORDED",
    "action_executed": "ACTION EXECUTED - verification pending",
    "action_refused": "ACTION REFUSED - review required",
    "incident_escalated": "ESCALATED - engineer needed",
    "guardrail_triggered": "GUARDRAIL TRIGGERED",
    "kill_switch_activated": "KILL SWITCH ACTIVATED",
    "expansion_held": "RECOVERY HELD",
    "recovery_verified": "VERIFICATION RESULT",
    "incident_resolved": "HUMAN CLOSURE RECORDED",
    "twin_report_recorded": "DIGITAL TWIN SIMULATION",
    "telegram_test_requested": "TEST - CHA-BAGAN OPS AI",
}
SILENT = frozenset({"action_executed", "incident_resolved", "cause_attributed"})
TEAMS = frozenset({"TEAM-PLATFORM", "TEAM-PAYMENTS", "TEAM-LEDGER",
                   "TEAM-RISK", "TEAM-SETTLEMENT"})
SAFE_ID = re.compile(r"^[A-Za-z0-9_.:/-]{1,100}$")
SAFE_VALUE = re.compile(r"^(?:-?\d{1,9}(?:\.\d{1,6})?|true|false|enabled|disabled)$", re.I)
TOKEN = re.compile(r"\b\d{5,}:[A-Za-z0-9_-]{20,}\b")
MAX_CHARS = 1500
SELF_ALERTS = frozenset({"MuApiBurn", "MuWorkerStall", "MuSelfHealConflict", "MuObserverMissing"})


def identifier(value: Any) -> str:
    if isinstance(value, str) and SAFE_ID.fullmatch(value):
        return value
    raise ValueError("Unsafe identifier")


def number(value: Any) -> float:
    if isinstance(value, bool) or value is None:
        raise ValueError("Missing numeric metric")
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Invalid numeric metric")
    return result


def numeric_value(value: Any) -> str:
    value = str(value)
    return value if SAFE_VALUE.fullmatch(value) else "[non-numeric value withheld]"


def twin_line(report: Mapping[str, Any] | None) -> str:
    if report is None:
        return "Digital Twin: no matching recorded simulation."
    verdict = report["risk_result"]
    if verdict not in {"PASS", "RISK", "INCONCLUSIVE"}:
        raise ValueError("Unknown simulation verdict")
    lines = [f"Digital Twin: {verdict} (simulated, not measured recovery)."]
    for key, label, scale, suffix in (
        ("error_rate", "Error", 100, "%"), ("p99_seconds", "P99", 1000, " ms"),
    ):
        values = []
        for side in ("baseline_metrics", "candidate_metrics"):
            rows = report[side]["per_seed"]
            if not isinstance(rows, list) or not 1 <= len(rows) <= 10:
                raise ValueError("Invalid simulation seeds")
            values.append(sum(number(row[key]) for row in rows) / len(rows) * scale)
        lines.append(f"{label}: {values[0]:.2f}{suffix} -> {values[1]:.2f}{suffix} (seed mean)")
    if report.get("assumptions"):
        lines.append("Assumptions present; review in dashboard.")
    return "\n".join(lines)


def build_message(
    kind: str, event_id: str, incident: Mapping[str, Any] | None, *,
    action: Mapping[str, Any] | None = None, report: Mapping[str, Any] | None = None,
    verification: Mapping[str, Any] | None = None,
    counts: tuple[int, int] | None = None, categories: tuple[str, ...] = (),
    approval: Mapping[str, Any] | None = None, basis: str = "recorded",
    provider: str | None = None,
    self_alert: tuple[str, str] | None = None,
) -> str:
    if kind not in TITLES:
        raise ValueError("Unsupported notification kind")
    lines = ["CHA-BAGAN OPS AI", TITLES[kind]]
    if self_alert is not None:
        name, state = self_alert
        if name not in SELF_ALERTS or state not in {"FIRING", "CLEARED"}:
            raise ValueError("Unknown health alert")
        lines.append(f"Platform health: {name} - {state}")
    if incident is not None:
        lines += [f"Incident: {identifier(incident['id'])}",
                  f"Service: {identifier(incident['service_id'])}",
                  f"{identifier(incident['severity'])} | {identifier(incident['status'])}"]
        blast = incident.get("blast_radius")
        if isinstance(blast, dict):
            affected = blast.get("affected_services")
            if isinstance(affected, list) and affected:
                names = [identifier(item) for item in affected[:8]]
                lines.append("Affected services: " + ", ".join(names))
        if provider is not None and provider in {"gemini", "unavailable_or_rules"}:
            lines.append("Reasoning provider: " + provider)
        if counts is not None and counts[0]:
            total, errors = counts
            if not 0 <= errors <= total <= 100000:
                raise ValueError("Invalid request counts")
            lines.append(f"Eligible first-attempt errors: {errors}/{total} "
                         f"({100*errors/total:.2f}%)")
        if categories:
            lines.append("Observed log categories: " + ", ".join(identifier(c) for c in categories))
        claim = incident.get("attributed_cause")
        if isinstance(claim, dict) and incident["decision_state"] in {"CONFIRMED", "OVERRIDDEN"}:
            lines.append("Recorded cause (human-confirmed/overridden): "
                         + identifier(claim["object_kind"]) + "/"
                         + identifier(claim["object_name"]))
            lines.append(f"{identifier(claim['field'])}: "
                         f"{numeric_value(claim['previous_value'])} -> "
                         f"{numeric_value(claim['current_value'])}")
        else:
            lines.append("Cause not confirmed; review AI/evidence in dashboard.")
        if isinstance(blast, dict) and blast.get("budget_basis") == "unknown":
            lines.append("Eligible edge budget: unknown (metric-only evidence).")
        else:
            lines.append("Error budget remaining (recorded): "
                         f"{number(incident['error_budget_remaining']):.6f}")
        if action is not None:
            args = action["args"]
            lines.append(f"Proposed action: {identifier(action['action'])} "
                         f"{identifier(action['target'])}")
            if action["action"] == "roll_back":
                lines.append(f"Restore {identifier(args['field'])} to "
                             f"{numeric_value(args['previous_value'])}")
            lines.append("Action ID: " + identifier(action["id"]))
            lines.append("Action state: " + identifier(action["execution_state"]))
            lines.append("Dry run: " + identifier(action["dry_run_verdict"] or "not_run"))
            if approval is not None:
                lines.append("Approval: " + identifier(approval["decision"]) +
                             " (check expiry and exact version in app)")
            elif action["requires_approval"]:
                lines.append("Human approval required in app.")
        lines.append(twin_line(report))
        if kind == "recovery_verified":
            if (verification is not None and verification["verification_status"] == "VERIFIED"
                    and verification["cause_removed"] is True
                    and verification["symptom_resolved"] is True):
                lines.append("Verified action scope: cause removed and symptoms resolved.")
            else:
                lines.append("Recovery NOT verified; review or escalate.")
            if verification is not None:
                lines.append(f"Hold {int(verification['hold_seconds'])}s; "
                             f"coverage {number(verification['coverage_pct']):.2f}%")
        lines.append("Open dashboard incident; no chat approval or execution.")
    else:
        lines.append("Review operator dashboard.")
    lines.append("Time basis: " + identifier(basis))
    if basis == "fixture_replay":
        lines.append("Synthetic fixture data; not live production recovery.")
    lines.append("ref " + hashlib.sha256(event_id.encode()).hexdigest()[:12])
    plain = "\n".join(lines)
    if TOKEN.search(plain):
        raise ValueError("Credential pattern blocked")
    clean = sanitize_for_purpose({"summary": plain}, Role.SRE,
                                 "chat_notification", "operator_alert")
    if isinstance(clean, Denied) or clean.data != {"summary": plain}:
        raise ValueError("Notification privacy gate denied")
    escaped = html.escape(plain, quote=True)
    if len(escaped) > MAX_CHARS:
        raise ValueError("Notification too long")
    return escaped
