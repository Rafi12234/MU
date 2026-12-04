"""B15 database report persistence against an isolated fixture plan."""
import os
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from app.adapters.storage.postgres import Database
from app.adapters.storage.repositories import Repositories
from app.adapters.storage.twin_store import record_rollback_simulation
from extensions.twin.simulator import Candidate, Snapshot
from sqlalchemy import text
from sqlalchemy.engine import make_url


def test_exact_advisory_report_persistence() -> None:
    url = os.getenv("POSTGRES_TEST_URL")
    if not url:
        pytest.skip("isolated PostgreSQL required")
    pytest.importorskip("simpy")
    parsed = make_url(url)
    assert parsed.host in {"localhost", "127.0.0.1", "::1"}
    assert parsed.database == "cha_bagan_test"
    db = Database(url)
    repo = Repositories(db)
    suffix = uuid.uuid4().hex
    run, incident, revision, plan, action = (
        prefix + suffix for prefix in ("RUN-", "INC-", "REV-", "PLAN-", "ACT-")
    )
    target = "DestinationRule/ledger"
    field = "spec.trafficPolicy.connectionPool.tcp.maxConnections"
    digest = "b" * 64
    now = datetime.now(UTC)
    try:
        with db.transaction() as conn:
            repo.insert_on(conn, "fixture_runs", {
                "run_id": run, "scenario_code": "test", "adapter_mode": "fixture",
                "window_start": now - timedelta(minutes=5), "window_end": now,
                "source_digest": "a" * 64,
            })
            repo.insert_on(conn, "incidents", {
                "id": incident, "run_id": run, "service_id": "payments-api",
                "summary": "synthetic twin test", "severity": "SEV-2",
                "severity_reason": "test", "status": "AWAITING_APPROVAL",
                "error_budget_remaining": 1,
            })
            repo.insert_on(conn, "config_revisions", {
                "id": revision, "run_id": run, "external_id": revision, "source_type": "git",
                "repository": "isolated", "path": "synthetic.yaml",
                "object_kind": "DestinationRule", "object_name": "ledger", "field": field,
                "previous_value": "25", "current_value": "2", "commit_sha": "a" * 40,
                "author": "fixture-bot", "committed_at": now, "message": "synthetic test",
            })
            repo.insert_on(conn, "remediation_plans", {
                "id": plan, "incident_id": incident, "ladder_level": "roll_back",
                "safety_verdict": {"requires_approval": True}, "plan_digest": digest,
            })
            repo.insert_on(conn, "remediation_actions", {
                "id": action, "plan_id": plan, "incident_id": incident,
                "ladder_level": "roll_back", "action": "roll_back", "target": target,
                "args": {"revision_id": revision, "field": field, "current_value": "2",
                         "previous_value": "25"},
                "args_digest": digest, "idempotency_key": "IDEM-" + suffix,
                "idempotency_class": "non_idempotent", "reversibility": "partially_reversible",
                "blast_radius": ["payments-api"], "requires_approval": True, "action_number": 1,
            })
            snapshot = Snapshot("SNAP-" + suffix, revision, target, 40, 2, 4, 30, 0.2, 1.0,
                                horizon_seconds=20, seeds=(11, 23),
                                assumptions=("Synthetic test workload, not observed traffic",))
            candidate = Candidate(snapshot.digest(), revision, target, "connections", 25)

            def record(*, enabled: bool, c: Candidate = candidate,
                       args_digest: str = digest) -> dict:
                return record_rollback_simulation(
                    conn, repo, incident_id=incident, plan_id=plan, action_id=action,
                    expected_args_digest=args_digest, snapshot=snapshot, candidate=c,
                    enabled=enabled,
                )

            with pytest.raises(ValueError, match="disabled"):
                record(enabled=False)
            with pytest.raises(ValueError, match="changed action"):
                record(enabled=True, args_digest="c" * 64)
            with pytest.raises(ValueError, match="exact rollback"):
                record(enabled=True, c=replace(candidate, value=26))
            with pytest.raises(ValueError, match="bind"):
                record(enabled=True, c=replace(candidate, snapshot_digest="c" * 64))
            saved = record(enabled=True)
            assert saved["risk_result"] == "INCONCLUSIVE"
            assert saved["candidate_args_digest"] == digest
            assert saved["baseline_metrics"]["simulated"] is True
            assert saved["candidate_metrics"]["simulated"] is True
            assert record(enabled=True)["id"] == saved["id"]
            assert conn.execute(text(
                "SELECT count(*) FROM twin_runs WHERE action_id=:id"
            ), {"id": action}).scalar_one() == 1
            assert repo.get_on(conn, "remediation_actions", id=action)["execution_state"] == (
                "PROPOSED"
            )
            assert repo.get_on(conn, "remediation_plans", id=plan)["approval_state"] == "PENDING"
        with db.engine.connect() as conn:
            assert conn.execute(text(
                "SELECT risk_result FROM twin_runs WHERE id=:id"
            ), {"id": saved["id"]}).scalar_one() == "INCONCLUSIVE"
    finally:
        db.close()
