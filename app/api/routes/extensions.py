"""Bounded read-only B15 evidence; never returns encrypted checkpoint material."""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from sqlalchemy import text

from app.adapters.storage.privacy_sanitizer import Denied, sanitize_for_purpose
from app.api.auth import CurrentPrincipal
from app.api.routes.read import State
from app.extension_flags import load_b15_flags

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
        repo.get_on(conn, "incidents", id=id)
        reports = conn.execute(text("""
            SELECT id,action_id,snapshot_id,target_revision,simulator_version,
                   baseline_metrics,candidate_metrics,risk_result,assumptions,seeds,
                   result_reason,created_at
            FROM twin_runs WHERE incident_id=:id ORDER BY created_at DESC,id LIMIT 101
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
        "truncated": len(reports) > 100 or len(steps) > 100,
    }
