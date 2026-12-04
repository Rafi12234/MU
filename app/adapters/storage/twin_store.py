"""B15 internal persistence for advisory twin results; not an execution authority."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from datetime import UTC, datetime
from typing import Any

from extensions.twin.simulator import Candidate, Metrics, Snapshot, compare
from sqlalchemy import select, text
from sqlalchemy.engine import Connection

from app.adapters.storage.repositories import Repositories

SIMULATOR_VERSION = "queue-v1"
CONNECTION_FIELDS = frozenset({
    "spec.trafficPolicy.connectionPool.tcp.maxConnections",
    "trafficPolicy.connectionPool.tcp.maxConnections",
})


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _metrics(values: tuple[Metrics, ...]) -> list[dict[str, Any]]:
    return [
        {**asdict(m), "error_rate": m.error_rate, "retry_amplification": m.retry_amplification}
        for m in values
    ]


def record_rollback_simulation(
    conn: Connection, repo: Repositories, *, incident_id: str, plan_id: str,
    action_id: str, expected_args_digest: str, snapshot: Snapshot, candidate: Candidate,
    enabled: bool = False,
) -> dict[str, Any]:
    """Internal fixture-only report persistence against one exact stored rollback.

    The caller must supply a trusted snapshot; this function cannot establish the
    truth of observed model inputs or grant approval. It never writes action state.
    """
    if not enabled:
        raise ValueError("Twin disabled")
    incident = repo.get_on(conn, "incidents", id=incident_id)
    table = repo.table("remediation_actions")
    action = conn.execute(select(table).where(
        table.c.id == action_id, table.c.plan_id == plan_id, table.c.incident_id == incident_id,
    ).with_for_update()).mappings().one_or_none()
    if action is None or action["args_digest"] != expected_args_digest:
        raise ValueError("Unknown or changed action")
    run = repo.get_on(conn, "fixture_runs", run_id=incident["run_id"])
    if run["adapter_mode"] != "fixture" or action["execution_state"] != "PROPOSED":
        raise ValueError("Only proposed fixture actions are supported")
    args = action["args"]
    revision = repo.get_on(conn, "config_revisions", id=args.get("revision_id"))
    if (revision["run_id"] != incident["run_id"] or action["action"] != "roll_back"
            or revision["field"] not in CONNECTION_FIELDS or args.get("field") != revision["field"]
            or action["target"] != f'{revision["object_kind"]}/{revision["object_name"]}'
            or snapshot.target != action["target"] or snapshot.target_revision != revision["id"]
            or candidate.knob != "connections"
            or args.get("current_value") != revision["current_value"]
            or args.get("previous_value") != revision["previous_value"]):
        raise ValueError("Unsupported or mismatched modeled rollback")
    try:
        current = int(revision["current_value"])
        previous = int(revision["previous_value"])
    except (TypeError, ValueError) as exc:
        raise ValueError("Modeled connection limits must be integers") from exc
    if snapshot.connections != current or type(candidate.value) is not int:
        raise ValueError("Snapshot or proposal is not the exact rollback")
    if candidate.value != previous:
        raise ValueError("Snapshot or proposal is not the exact rollback")
    # Run the model here; no caller-supplied verdict or metrics are accepted.
    started = datetime.now(UTC)
    report = compare(snapshot, candidate, enabled=True)
    report_id = "TWIN-" + hashlib.sha256(canonical([
        SIMULATOR_VERSION, action_id, expected_args_digest, report.baseline_digest,
        report.proposal_digest, report.limits,
    ]).encode()).hexdigest()
    baseline = {
        "simulated": True, "per_seed": _metrics(report.baseline),
        "snapshot": asdict(snapshot), "limits": report.limits,
    }
    proposed = {
        "simulated": True, "per_seed": _metrics(report.candidate),
        "candidate_snapshot_digest": report.candidate_digest,
        "proposal_digest": report.proposal_digest, "proposal": asdict(candidate),
    }
    baseline_json, candidate_json = canonical(baseline), canonical(proposed)
    params = {
        "id": report_id, "incident": incident_id, "plan": plan_id, "action": action_id,
        "snapshot": snapshot.snapshot_id, "revision": snapshot.target_revision,
        "input_digest": report.baseline_digest, "args_digest": expected_args_digest,
        "version": SIMULATOR_VERSION, "baseline": baseline_json,
        "candidate": candidate_json, "risk": report.verdict,
        "assumptions": canonical(report.assumptions), "seeds": canonical(report.seeds),
        "reason": report.reason, "created": started, "completed": datetime.now(UTC),
    }
    conn.execute(text("""
        INSERT INTO twin_runs (
            id, incident_id, plan_id, action_id, snapshot_id, target_revision,
            input_digest, candidate_args_digest, simulator_version, baseline_metrics,
            candidate_metrics, risk_result, assumptions, seeds, result_reason,
            created_at, completed_at
        ) VALUES (
            :id, :incident, :plan, :action, :snapshot, :revision, :input_digest,
            :args_digest, :version, CAST(:baseline AS jsonb), CAST(:candidate AS jsonb),
            :risk, CAST(:assumptions AS jsonb), CAST(:seeds AS jsonb), :reason,
            :created, :completed
        ) ON CONFLICT (id) DO NOTHING
    """), params)
    saved = conn.execute(text("SELECT * FROM twin_runs WHERE id=:id"), {
        "id": report_id,
    }).mappings().one()
    if (saved["candidate_args_digest"] != expected_args_digest
            or saved["baseline_metrics"] != json.loads(baseline_json)
            or saved["candidate_metrics"] != json.loads(candidate_json)
            or saved["risk_result"] != report.verdict):
        raise ValueError("Stored twin report does not match computed result")
    return dict(saved)
