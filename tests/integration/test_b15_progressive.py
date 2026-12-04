"""Isolated PostgreSQL and versioned fixture partition integration."""
from __future__ import annotations

import base64
import json
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from app.adapters.git_remediation.simulated import SimulatedCluster
from app.adapters.storage.postgres import Database
from app.adapters.storage.repositories import Repositories
from app.api.main import create_app
from app.worker.runner import Worker
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url


@pytest.mark.parametrize("outcome", ["success", "bad_hold", "concurrent_edit"])
def test_partition_expansion(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, outcome: str,
) -> None:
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
    now = datetime.now(UTC)
    inc, run = "INC-" + suffix, "RUN-" + suffix
    targets = ["DestinationRule/route-a", "DestinationRule/route-b"]
    routes = ["/a", "/b"]
    field = "trafficPolicy.connectionPool.tcp.maxConnections"
    ids = ["REV-" + suffix + str(i) for i in range(2)]
    flags = tmp_path / "extensions.yaml"
    flags.write_text("extensions: {checkpoints_progressive: true, twin: {enabled: true}}")
    monkeypatch.setenv("EXTENSIONS_CONFIG_PATH", str(flags))
    telegram_test = os.getenv("B18_INTEGRATED_TEST") == "1"
    if telegram_test:
        monkeypatch.setenv("TELEGRAM_ENABLED", "true")
    monkeypatch.setenv("APP_ENCRYPTION_KEY", base64.b64encode(b"x" * 32).decode())
    monkeypatch.setenv("APP_ENCRYPTION_KEY_ID", "test-only")
    monkeypatch.setenv("AUTH_DEMO_ENABLED", "true")
    monkeypatch.setenv("AUTH_SIGNING_SECRET", "test-only-secret-0123456789-abcdef")
    sim = SimulatedCluster.create(
        tmp_path / "cluster.json", {f"{target}:{field}": "2" for target in targets},
        revisions={f"{target}:{field}": rev for target, rev in zip(targets, ids, strict=True)},
    )

    def add_run(run_id: str, begin: datetime, code: str, bad_route: str = "") -> None:
        with db.transaction() as conn:
            repo.insert_on(conn, "fixture_runs", {
                "run_id": run_id, "scenario_code": code, "adapter_mode": "fixture",
                "window_start": begin, "window_end": begin + timedelta(minutes=2),
                "source_digest": "a" * 64,
            })
            for index, route in enumerate(routes):
                for j in range(12):
                    identifier = f"{run_id}-OBS-{index}-{j}"
                    bad = ((code == "initial" or (code == "partial" and route == "/b"))
                           and j == 0) or route == bad_route
                    repo.insert_on(conn, "request_observations", {
                        "id": identifier, "run_id": run_id, "raw_req_id": identifier,
                        "timestamp": begin + timedelta(seconds=1+j*10), "route": route,
                        "service": "payments-api", "latency_ms": 10,
                        "outcome": "error" if bad else "success", "attempt_number": 1,
                    })

    try:
        add_run(run, now - timedelta(minutes=2), "initial")
        with db.transaction() as conn:
            repo.insert_on(conn, "incidents", {
                "id": inc, "run_id": run, "service_id": "payments-api",
                "summary": "fixture partition test", "severity": "SEV-2",
                "severity_reason": "test", "status": "ATTRIBUTING",
                "autonomy_level": "L2", "error_budget_remaining": 1,
            })
            for i, (target, route, revision) in enumerate(zip(targets, routes, ids, strict=True)):
                repo.insert_on(conn, "config_revisions", {
                    "id": revision, "run_id": run, "external_id": revision,
                    "source_type": "k8s_audit", "object_kind": "DestinationRule",
                    "object_name": target.split("/")[1], "field": field,
                    "previous_value": "25", "current_value": "2",
                    "service_account": "fixture-bot", "committed_at": now,
                    "controller_type": "none", "message": "synthetic partition change",
                    "provenance": {"progressive_partition": {"group": "fixture", "route": route}},
                })
                for kind, identifier in (("revision", revision), ("request", f"{run}-OBS-{i}-0")):
                    repo.insert_on(conn, "incident_observations", {
                        "incident_id": inc, "observation_kind": kind, "observation_id": identifier,
                    })
        with TestClient(create_app(db)) as client:
            auth = client.post("/auth/switch-role", json={"role": "platform_engineer"})
            assert auth.status_code == 200
            token = auth.json()["token"]
            headers = {"Authorization": "Bearer " + token}
            actor = {"actor": "platform-demo"}
            endpoint = f"/incidents/{inc}"
            response = client.post(endpoint + "/attribution", headers=headers, json={
                **actor, "object_kind": "DestinationRule", "object_name": "route-a",
                "field": field, "previous_value": "25", "current_value": "2",
                "change_event": ids[0],
            })
            assert response.status_code == 200, response.text
            ext = client.get(endpoint + "/extension-evidence", headers=headers)
            assert ext.status_code == 200, ext.text
            assert [r["revision_id"] for r in ext.json()["progressive_candidates"]] == ids
            response = client.post(endpoint + "/plans", headers=headers, json={
                **actor, "progressive_revision_ids": ids,
                "actions": [{"action": "roll_back", "target": target} for target in targets],
            })
            assert response.status_code == 200, response.text
            plan = response.json()
            actions = plan["actions"]

            def approve(index: int) -> int:
                action = actions[index]
                return client.post(endpoint + "/approvals", headers=headers, json={
                    **actor, "plan_id": plan["plan_id"], "action_id": action["id"],
                    "args_digest": action["args_digest"], "decision": "approved",
                    "rationale": "exact fixture partition test",
                }).status_code

            assert approve(1) == 409
            before = sim.path.read_bytes()
            response = client.post(endpoint + "/simulate-plan", headers=headers, json={
                **actor, "plan_id": plan["plan_id"], "action_id": actions[0]["id"],
                "args_digest": actions[0]["args_digest"],
            })
            assert response.status_code == 200, response.text
            assert response.json()["risk_result"] == "INCONCLUSIVE"
            assert sim.path.read_bytes() == before
            if telegram_test:
                repeat = client.post(endpoint + "/simulate-plan", headers=headers, json={
                    **actor, "plan_id": plan["plan_id"], "action_id": actions[0]["id"],
                    "args_digest": actions[0]["args_digest"],
                })
                assert repeat.status_code == 200 and repeat.json() == response.json()
            worker = Worker(db, sim, "test-progressive-" + suffix)
            for i, action in enumerate(actions):
                assert approve(i) == 200
                if i == 1 and outcome == "concurrent_edit":
                    data = json.loads(sim.path.read_text())
                    data["revisions"][f"{targets[0]}:{field}"] = "human-new-revision"
                    sim.path.write_text(json.dumps(data))
                command = {
                    **actor, "plan_id": plan["plan_id"], "action_id": action["id"],
                    "action": action["action"], "target": action["target"],
                    "idempotency_key": action["idempotency_key"],
                }
                queued = client.post(endpoint + "/actions", headers=headers, json=command)
                assert queued.status_code == 200, queued.text
                assert worker.run_once()
                assert not worker.run_once()
                if i == 1 and outcome == "concurrent_edit":
                    data = json.loads(sim.path.read_text())
                    assert data["fields"][f"{targets[1]}:{field}"] == "2"
                    assert len(data["operations"]) == 1
                    break
                replay = client.post(endpoint + "/actions", headers=headers, json=command)
                assert replay.status_code == 200 and replay.json()["replayed"]
                later = "LATER-" + suffix + str(i)
                begin = now + timedelta(minutes=i*2)
                bad = routes[1] if i == 1 and outcome == "bad_hold" else ""
                add_run(later, begin, "partial" if i == 0 else "later", bad)
                with db.transaction() as conn:
                    for j in range(i+1):
                        repo.insert_on(conn, "config_revisions", {
                            "id": later + "-REV-" + str(j), "run_id": later,
                            "external_id": later + "-REV-" + str(j), "source_type": "k8s_audit",
                            "object_kind": "DestinationRule",
                            "object_name": targets[j].split("/")[1], "field": field,
                            "previous_value": "2", "current_value": "25",
                            "service_account": "fixture-bot", "committed_at": begin,
                            "message": "synthetic observed effect",
                        })
                verified = client.post(endpoint + "/verification", headers=headers, json={
                    **actor, "verification_run_id": later,
                })
                assert verified.status_code == 200, verified.text
                if i == 0:
                    assert verified.json()["verified"] is True
                    assert verified.json()["status"] == "AWAITING_APPROVAL"
                    assert client.post(endpoint + "/closure", headers=headers, json={
                        **actor, "note": "too early",
                    }).status_code == 409
                elif outcome == "bad_hold":
                    assert verified.json()["verified"] is False
                    assert verified.json()["status"] == "ESCALATED"
                else:
                    assert verified.json()["verified"] is True
            closed = client.post(endpoint + "/closure", headers=headers, json={
                **actor, "note": "human reviewed partition outcome",
            })
            assert closed.status_code == (200 if outcome == "success" else 409), closed.text
            with db.engine.connect() as conn:
                steps = conn.execute(text("""
                    SELECT s.step_number,s.status FROM progress_steps s
                    JOIN checkpoints c ON c.id=s.checkpoint_id
                    JOIN remediation_actions a ON a.id=c.action_id
                    WHERE a.incident_id=:id ORDER BY s.step_number
                """), {"id": inc}).all()
                expected = {"success": "VERIFIED", "bad_hold": "VERIFICATION_HELD",
                            "concurrent_edit": "HELD"}[outcome]
                assert steps == [(1, "VERIFIED"), (2, expected)]
            if telegram_test:
                with db.engine.connect() as conn:
                    messages = conn.execute(text("""
                        SELECT n.kind,n.state,j.payload FROM notifications n
                        JOIN domain_events e ON e.id=n.event_id
                        LEFT JOIN outbox_jobs j ON j.id=n.id
                        WHERE e.entity_id=:id AND n.channel='telegram'
                        ORDER BY e.audit_seq
                    """), {"id": inc}).mappings().all()
                assert all(m["state"] == "PENDING" for m in messages), messages
                twin = [m["payload"]["message"] for m in messages
                        if m["kind"] == "twin_report_recorded"]
                assert len(twin) == 1 and "Digital Twin: INCONCLUSIVE" in twin[0]
                assert "P99:" in twin[0] and "seed mean" in twin[0]
                assert any("Restore" in m["payload"]["message"] for m in messages
                           if m["kind"] == "plan_proposed")
                holds = [m["payload"]["message"] for m in messages
                         if m["kind"] == "recovery_verified"]
                assert "Verified action scope" in holds[0]
                if outcome == "bad_hold":
                    assert "Recovery NOT verified" in holds[-1]
                if outcome == "concurrent_edit":
                    assert any(m["kind"] == "action_refused" for m in messages)
                if outcome == "success":
                    assert len(holds) == 2 and "Verified action scope" in holds[1]
                    assert any(m["kind"] == "incident_resolved" for m in messages)
            if outcome == "success" and os.getenv("T04_INTEGRATED_TEST") == "1":
                from t04_bridge import verify_offline_extension_bridge

                verify_offline_extension_bridge(db, inc)
                ext = client.get(endpoint + "/extension-evidence", headers=headers)
                assert ext.status_code == 200, ext.text
                assert ext.json()["offline_status"]["audit_batches"]
                assert ext.json()["offline_status"]["active_learning_model"] is False
    finally:
        db.close()
