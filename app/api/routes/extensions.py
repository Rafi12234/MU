"""Bounded read-only B15 evidence; never returns encrypted checkpoint material."""
from __future__ import annotations

import re
from typing import Any

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import text

from app.adapters.storage.privacy_sanitizer import Denied, sanitize_for_purpose
from app.adapters.storage.progressive import eligible_partitions
from app.adapters.storage.twin_snapshot import load_snapshot
from app.adapters.storage.twin_store import record_rollback_simulation
from app.api.auth import CurrentPrincipal
from app.api.routes.commands import Command, locked, require_actor
from app.api.routes.read import State, event_on
from app.core.domain.enums import HistoryEventType
from app.core.domain.errors import InvalidInputError
from app.extension_flags import load_b15_flags, offline_feature_flags, telegram_enabled

router = APIRouter()
METRICS = (
    "requests", "failed", "attempts", "pending_overflows", "p95_seconds", "p99_seconds",
    "max_pending", "peak_downstream_utilization", "error_rate", "retry_amplification",
)


def numeric_metrics(payload: Any) -> list[dict[str, int | float]]:
    if not isinstance(payload, dict) or not isinstance(payload.get("per_seed"), list):
        return []
    return [
        {key: value for key, value in row.items()
         if key in METRICS and type(value) in (int, float)}
        for row in payload["per_seed"][:5] if isinstance(row, dict)
    ]


@router.get("/incidents/{id}/extension-evidence")
def extension_evidence(id: str, principal: CurrentPrincipal, app: State) -> dict[str, Any]:
    principal.require("read")
    repo = app.repositories()
    flags = load_b15_flags()
    with repo.db.engine.connect() as conn:
        incident = repo.get_on(conn, "incidents", id=id)
        partitions = eligible_partitions(conn, repo, incident) if flags.checkpoints else []
        reports = conn.execute(text("""
            SELECT id,action_id,snapshot_id,target_revision,simulator_version,
                   baseline_metrics,candidate_metrics,risk_result,assumptions,seeds,
                   result_reason,created_at
            FROM twin_runs WHERE incident_id=:id ORDER BY created_at DESC,id LIMIT 101
        """), {"id": id}).mappings().all()
        models = conn.execute(text("""
            SELECT family,version,status,sha256 FROM model_versions
            ORDER BY created_at DESC,id LIMIT 101
        """)).mappings().all()
        anchors = conn.execute(text("""
            SELECT DISTINCT b.batch_id,b.status,b.chain_id,b.tx_hash,b.block_number,
                b.first_seq,b.last_seq,b.verification_status
            FROM audit_batches b JOIN audit_batch_events m ON m.batch_id=b.batch_id
            JOIN domain_events e ON e.id=m.event_id WHERE e.entity_id=:id
            ORDER BY b.first_seq LIMIT 101
        """), {"id": id}).mappings().all()
        steps = conn.execute(text("""
            SELECT c.id AS checkpoint_id,c.action_id,c.expires_at,s.step_number,s.status,
                   s.hold_seconds
            FROM checkpoints c JOIN remediation_actions a ON a.id=c.action_id
            JOIN progress_steps s ON s.checkpoint_id=c.id
            WHERE a.incident_id=:id ORDER BY c.id,s.step_number LIMIT 101
        """), {"id": id}).mappings().all()
    output = []
    for row in reports[:100]:
        item = {
            "id": row["id"], "action_id": row["action_id"],
            "snapshot_id": row["snapshot_id"], "target_revision": row["target_revision"],
            "simulator_version": row["simulator_version"], "risk_result": row["risk_result"],
            "assumptions": row["assumptions"], "seeds": row["seeds"],
            "result_reason": row["result_reason"],
            "baseline": numeric_metrics(row["baseline_metrics"]),
            "candidate": numeric_metrics(row["candidate_metrics"]),
            "created_at": row["created_at"].isoformat(),
        }
        clean = sanitize_for_purpose(item, principal.role, "internal_ui", "twin evidence")
        if not isinstance(clean, Denied):
            output.append(clean.data)
    return {
        "twin_enabled": flags.twin, "synthesis_enabled": flags.synthesis,
        "checkpoints_enabled": flags.checkpoints, "advisory_only": True,
        "twin_reports": output,
        "withheld_reports": min(100, len(reports)) - len(output),
        "checkpoint_steps": [dict(row) for row in steps[:100]],
        "progressive_candidates": partitions,
        "offline_status": {
            "configured": {**offline_feature_flags(), "telegram": telegram_enabled()},
            "active_learning_model": False, "automatic_anchor_worker": False,
            "model_records": [
                dict(row) for row in models[:100]
                if row["family"] in {"RL", "FL"}
                and row["status"] in {"CANDIDATE", "APPROVED", "FROZEN", "RETIRED"}
                and re.fullmatch(r"[0-9a-fA-F]{64}", row["sha256"])
            ],
            "audit_batches": [
                dict(row) for row in anchors[:100]
                if re.fullmatch(r"[0-9a-f]{64}", row["batch_id"])
                and (row["tx_hash"] is None
                     or re.fullmatch(r"0x[0-9a-fA-F]{64}", row["tx_hash"]))
            ],
            "truncated": len(models) > 100 or len(anchors) > 100,
        },
        "truncated": len(reports) > 100 or len(steps) > 100,
    }


class SimulateInput(Command):
    plan_id: str = Field(min_length=1, max_length=100)
    action_id: str = Field(min_length=1, max_length=100)
    args_digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    snapshot_id: str | None = Field(default=None, max_length=100)


@router.post("/incidents/{id}/simulate-plan")
def simulate_plan(id: str, payload: SimulateInput, principal: CurrentPrincipal,
                  app: State) -> dict[str, Any]:
    """Read-only toward fixture state; only an advisory report is persisted."""
    principal.require("plan:write")
    require_actor(principal, payload.actor)
    if not load_b15_flags().twin:
        raise InvalidInputError("Twin disabled", "Enable only in isolated fixture mode")
    repo = app.repositories()
    with repo.db.transaction() as conn:
        incident = locked(conn, repo, id)
        action = repo.get_on(conn, "remediation_actions", id=payload.action_id,
                             incident_id=id, plan_id=payload.plan_id)
        if action["args_digest"] != payload.args_digest:
            raise InvalidInputError("Action changed", "Refresh exact proposed action")
        try:
            snapshot, candidate = load_snapshot(conn, repo, incident, action)
            if payload.snapshot_id is not None and payload.snapshot_id != snapshot.snapshot_id:
                raise ValueError("Snapshot changed")
            saved = record_rollback_simulation(
                conn, repo, incident_id=id, plan_id=payload.plan_id, action_id=payload.action_id,
                expected_args_digest=payload.args_digest, snapshot=snapshot, candidate=candidate,
                enabled=True,
            )
        except ImportError as exc:
            raise InvalidInputError(
                "Simulation dependency unavailable",
                "Rebuild the API with B15_INSTALL_EXTENSIONS=true to install SimPy",
            ) from exc
        except (ValueError, TypeError) as exc:
            raise InvalidInputError(
                "Simulation unavailable", "Unsupported or insufficient fixture snapshot",
            ) from exc
        existing: str | None = conn.execute(text("""
            SELECT id FROM domain_events WHERE entity_id=:id
            AND event_type='twin_report_recorded' AND after_value->>'report_id'=:report
            LIMIT 1
        """), {"id": id, "report": saved["id"]}).scalar_one_or_none()
        if existing is None:
            event_on(conn, id, HistoryEventType.TWIN_REPORT_RECORDED, principal,
                     "Recorded advisory simulation", {}, {"report_id": saved["id"]})
        return {"id": saved["id"], "snapshot_id": saved["snapshot_id"],
                "risk_result": saved["risk_result"], "advisory_only": True}
