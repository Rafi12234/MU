"""Isolated PostgreSQL and file-backed fixture simulator integration."""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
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


@pytest.mark.parametrize("checkpoints_enabled", [False, True])
def test_approval_queue_effect_and_replay(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, checkpoints_enabled: bool,
) -> None:
    url = os.getenv("POSTGRES_TEST_URL")
    if not url:
        pytest.skip("isolated PostgreSQL integration job required")
    parsed = make_url(url)
    assert parsed.host in {"localhost", "127.0.0.1", "::1"}
    assert parsed.database == "cha_bagan_test"
    db = Database(url)
    repo = Repositories(db)
    suffix = uuid.uuid4().hex
    now = datetime.now(UTC)
    incident, run, rev = "INC-" + suffix, "RUN-" + suffix, "REV-" + suffix
    with db.transaction() as conn:
        repo.insert_on(conn, "fixture_runs", {
            "run_id": run, "scenario_code": "test", "adapter_mode": "fixture",
            "window_start": now-timedelta(minutes=5), "window_end": now,
            "source_digest": "a"*64,
        })
        repo.insert_on(conn, "incidents", {
            "id": incident, "run_id": run, "service_id": "payments-api",
            "summary": "fixture test", "severity": "SEV-2", "severity_reason": "test",
            "status": "ATTRIBUTING", "autonomy_level": "L2", "error_budget_remaining": 1,
        })
        repo.insert_on(conn, "config_revisions", {
            "id": rev, "run_id": run, "external_id": rev, "source_type": "git",
            "repository": "isolated", "path": "deployment.yaml", "object_kind": "Deployment",
            "object_name": "payments-api", "field": "spec.replicas", "previous_value": "3",
            "current_value": "1", "commit_sha": "a"*40, "author": "fixture-bot",
            "service_account": "fixture-bot", "committed_at": now-timedelta(hours=1),
            "message": "synthetic change",
        })
        obs = "OBS-" + suffix
        repo.insert_on(conn, "request_observations", {
            "id": obs, "run_id": run, "raw_req_id": obs, "timestamp": now-timedelta(minutes=1),
            "route": "/pay", "service": "payments-api", "outcome": "error",
            "attempt_number": 1, "latency_ms": 1,
        })
        repo.insert_on(conn, "incident_observations", {
            "incident_id": incident, "observation_kind": "request", "observation_id": obs,
        })
    flags = tmp_path / "extensions.yaml"
    flags.write_text("extensions:\n  checkpoints_progressive: " +
                     str(checkpoints_enabled).lower() + "\n", encoding="utf-8")
    monkeypatch.setenv("EXTENSIONS_CONFIG_PATH", str(flags))
    monkeypatch.setenv("APP_ENCRYPTION_KEY", base64.b64encode(b"x" * 32).decode())
    monkeypatch.setenv("APP_ENCRYPTION_KEY_ID", "test-only")
    monkeypatch.setenv("AUTH_SIGNING_SECRET", "test-only-secret-0123456789-abcdef")
    monkeypatch.setenv("AUTH_DEMO_ENABLED", "true")
    sim = SimulatedCluster.create(tmp_path / "cluster.json", {
        "Deployment/payments-api:spec.replicas": "1",
    })
    with TestClient(create_app(db)) as client:
        token = client.post("/auth/switch-role", json={"role": "platform_engineer"}).json()["token"]
        headers = {"Authorization": "Bearer " + token}
        endpoint = f"/incidents/{incident}"
        actor = {"actor": "platform-demo"}
        response = client.post(endpoint+"/attribution", headers=headers, json={
            **actor, "object_kind": "Deployment", "object_name": "payments-api",
            "field": "spec.replicas", "previous_value": "3", "current_value": "1",
            "change_event": rev,
        })
        assert response.status_code == 200, response.text
        response = client.post(endpoint+"/plans", headers=headers, json={
            **actor, "actions": [{"action": "roll_back", "target": "Deployment/payments-api"}],
        })
        assert response.status_code == 200, response.text
        plan = response.json()
        a = plan["actions"][0]
        execute = {**actor, "plan_id": plan["plan_id"], "action_id": a["id"],
                   "action": a["action"], "target": a["target"],
                   "idempotency_key": a["idempotency_key"]}
        denied = client.post(endpoint+"/actions", headers=headers, json=execute)
        assert denied.status_code == 409
        assert denied.json()["error"] == "APPROVAL_REQUIRED"
        assert set(denied.json()) == {"error", "message", "detail"}
        approval = client.post(endpoint+"/approvals", headers=headers, json={
            **actor, "plan_id": plan["plan_id"], "action_id": a["id"],
            "args_digest": a["args_digest"], "decision": "approved", "rationale": "fixture test",
        })
        assert approval.status_code == 200, approval.text
        queued = client.post(endpoint+"/actions", headers=headers, json=execute)
        assert queued.status_code == 200, queued.text
        with db.engine.connect() as conn:
            cp = conn.execute(text(
                "SELECT * FROM checkpoints WHERE action_id=:id"
            ), {"id": a["id"]}).mappings().one_or_none()
            assert (cp is not None) == checkpoints_enabled
            if cp is not None:
                assert len(cp["before_nonce"]) == 12 and len(cp["before_cipher"]) >= 16
                assert cp["diff_digest"] == a["args_digest"]
                assert conn.execute(text(
                    "SELECT status FROM progress_steps WHERE checkpoint_id=:id"
                ), {"id": cp["id"]}).scalar_one() == "PENDING"
        # Kill a real child process after the durable fixture effect but before DB commit.
        child = subprocess.run(
            [sys.executable, "-c", """
import os
from pathlib import Path
from app.adapters.git_remediation.simulated import SimulatedCluster
from app.adapters.storage.postgres import Database
from app.worker.runner import Worker

class CrashAfterEffect(SimulatedCluster):
    def execute(self, action):
        super().execute(action)
        os._exit(86)

Worker(Database.from_env(), CrashAfterEffect(Path(os.environ["SIMULATED_CLUSTER_PATH"])),
       "crash-worker").run_once()
raise SystemExit(87)
"""],
            env={**os.environ, "POSTGRES_URL": url,
                 "SIMULATED_CLUSTER_PATH": str(sim.path)},
            timeout=30, check=False,
        )
        assert child.returncode == 86
        durable = json.loads(sim.path.read_text(encoding="utf-8"))
        assert len(durable["operations"]) == 1
        with db.engine.connect() as conn:
            assert repo.get_on(conn, "remediation_actions", id=a["id"])["execution_state"] == (
                "QUEUED"
            )
        assert Worker(db, sim, "test-worker-restarted").run_once()
        assert not Worker(db, sim, "test-worker-restarted").run_once()
        assert json.loads(sim.path.read_text(encoding="utf-8")) == durable
        replay = client.post(endpoint+"/actions", headers=headers, json=execute)
        assert replay.status_code == 200, replay.text
        assert replay.json()["replayed"] is True
        assert replay.json()["original_outcome"]["after"] == "3"
        premature = client.post(endpoint+"/closure", headers=headers,
                                json={**actor, "note": "too early"})
        assert premature.status_code == 409, premature.text
        assert set(premature.json()) == {"error", "message", "detail"}
        assert premature.json()["error"] == "VERIFICATION_REQUIRED"
        verified_run = "RUN-VER-" + suffix
        with db.transaction() as conn:
            repo.insert_on(conn, "fixture_runs", {
                "run_id": verified_run, "scenario_code": "test-recovered",
                "adapter_mode": "fixture", "window_start": now,
                "window_end": now+timedelta(minutes=2), "source_digest": "b"*64,
            })
            for i in range(2):
                identifier = f"VER-OBS-{suffix}-{i}"
                repo.insert_on(conn, "request_observations", {
                    "id": identifier, "run_id": verified_run, "raw_req_id": identifier,
                    "timestamp": now+timedelta(minutes=i, seconds=1), "route": "/pay",
                    "service": "payments-api", "outcome": "success",
                    "attempt_number": 1, "latency_ms": 1,
                })
            repo.insert_on(conn, "config_revisions", {
                "id": "VER-" + rev, "run_id": verified_run, "external_id": "VER-" + rev,
                "source_type": "git", "repository": "isolated", "path": "deployment.yaml",
                "object_kind": "Deployment", "object_name": "payments-api",
                "field": "spec.replicas", "previous_value": "1", "current_value": "3",
                "commit_sha": "b"*40, "author": "fixture-bot",
                "committed_at": now, "message": "synthetic observed restoration",
            })
        verified = client.post(endpoint+"/verification", headers=headers, json={
            **actor, "verification_run_id": verified_run,
        })
        assert verified.status_code == 200, verified.text
        assert verified.json()["verified"] is True
        closed = client.post(endpoint+"/closure", headers=headers,
                             json={**actor, "note": "fixture recovery verified"})
        assert closed.status_code == 200, closed.text
        assert closed.json()["status"] == "RESOLVED"
        # Idempotency must precede lifecycle checks, even after closure.
        after_close = client.post(endpoint+"/actions", headers=headers, json=execute)
        assert after_close.status_code == 200, after_close.text
        assert after_close.json()["replayed"] is True
        assert after_close.json()["original_outcome"] == replay.json()["original_outcome"]
        assert not Worker(db, sim, "test-worker-restarted").run_once()
        assert json.loads(sim.path.read_text(encoding="utf-8")) == durable
        invalid = client.post(endpoint+"/verification", headers=headers, json={
            **actor, "verification_run_id": verified_run,
        })
        assert invalid.status_code == 409, invalid.text
        assert set(invalid.json()) == {"error", "message", "detail"}
        assert invalid.json()["error"] == "INVALID_STATE_TRANSITION"
        if cp is not None:
            with db.engine.connect() as conn:
                assert conn.execute(text(
                    "SELECT status FROM progress_steps WHERE checkpoint_id=:id"
                ), {"id": cp["id"]}).scalar_one() == "VERIFIED"

        ext = client.get(endpoint+"/extension-evidence", headers=headers)
        assert ext.status_code == 200, ext.text
        steps = ext.json()["checkpoint_steps"]
        assert len(steps) == int(checkpoints_enabled)
        if checkpoints_enabled:
            assert steps[0]["status"] == "VERIFIED"
            assert "before_cipher" not in steps[0] and "before_nonce" not in steps[0]
        assert client.get(endpoint+"/extension-evidence").status_code == 401

        # R14: same-run evidence correction and durable review on the closed incident.
        mechanism = "replica-change-" + suffix
        correction = {
            **actor, "failure_mechanism": mechanism, "decision": "claim",
            "revision_id": rev, "evidence_ids": [obs],
            "rationale": "Operator confirmed replica reduction", "evidence_path_valid": True,
        }
        refused = client.post(endpoint+"/corrections", headers=headers, json={
            **correction, "revision_id": "VER-" + rev,
        })
        assert refused.status_code == 422, refused.text
        saved = client.post(endpoint+"/corrections", headers=headers, json=correction)
        assert saved.status_code == 200, saved.text
        assert saved.json()["advisory_only"] is True
        correction_id = saved.json()["correction"]["id"]
        metrics = client.get("/learning/calibration", headers=headers)
        assert metrics.status_code == 200, metrics.text
        assert metrics.json()["precision"]["numerator"] >= 1
        assert metrics.json()["evidence_path_validity"]["rate"] == 1
        review = client.get(endpoint+"/review", headers=headers)
        assert review.status_code == 200, review.text
        assert review.json()["incident"]["status"] == "RESOLVED"
        assert review.json()["corrections"][0]["id"] == correction_id
        # Reuse on a distinct incident with fresh identifiers only.
        from app.adapters.reasoning.learning import LearningStore

        memory = LearningStore(repo).relevant("payments-api", mechanism, "INC-NEW")
        assert any(item["id"] == correction_id for item in memory)
        assert LearningStore(repo).relevant("payments-api", mechanism, incident) == []
        assert LearningStore(repo).relevant("payments-api", "other-mechanism", "INC-NEW") == []
