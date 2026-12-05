"""Real API + isolated PostgreSQL replay matrix, no hosted LLM or recovery writes."""
import os
import uuid

import pytest
from app.adapters.fixtures.ingest import SCENARIOS
from app.adapters.storage.postgres import Database
from app.api.main import create_app
from app.core.stages.advanced_evidence import advisory_signals
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url


@pytest.mark.parametrize("case", sorted(SCENARIOS))
def test_ordinary_replay_and_review(case: str, monkeypatch: pytest.MonkeyPatch) -> None:
    url = os.getenv("POSTGRES_TEST_URL")
    if not url:
        pytest.skip("isolated PostgreSQL integration job required")
    parsed = make_url(url)
    assert parsed.host in {"localhost", "127.0.0.1", "::1"}
    assert parsed.database == "cha_bagan_test"
    monkeypatch.setenv("AUTH_DEMO_ENABLED", "true")
    monkeypatch.setenv("AUTH_SIGNING_SECRET", "test-only-secret-0123456789-abcdef")
    monkeypatch.setenv("REASONING_ADAPTER", "rules")
    run = "matrix-" + uuid.uuid4().hex
    db = Database(url)
    with TestClient(create_app(db)) as client:
        token = client.post("/auth/switch-role", json={"role": "platform_engineer"}).json()["token"]
        headers = {"Authorization": "Bearer " + token}
        command = {"actor": "platform-demo", "scenario": case, "run_id": run}
        response = client.post("/replay", headers=headers, json=command)
        assert response.status_code == 200, f"{case}: replay status {response.status_code}"
        result = response.json()
        assert result["created"] and result["run_id"] == run and result["mode"] == "fixture"
        ids = result["incident_ids"]
        if case == "E":
            assert ids, "Observed failed pod must produce an incident despite healthy edge SLI"
        assert sum(result["observation_counts"].values()) > 0
        if not result["observation_counts"]["requests"]:
            assert result["observation_counts"]["metric_samples"] > 0
            assert result["evaluation_gap"]
            assert result["metric_evidence"]["time_basis"] == "fixture_72h_counter_deltas"
            assert "signals" in result["metric_evidence"]
            services = {s["id"] for s in client.get("/services", headers=headers).json()}
            expected = advisory_signals(result["metric_evidence"], services)
            assert len(ids) == len(expected)
        repeated = client.post("/replay", headers=headers, json=command)
        assert repeated.status_code == 200
        assert not repeated.json()["created"]
        assert repeated.json()["incident_ids"] == ids
        with db.engine.connect() as conn:
            count = conn.execute(text(
                "SELECT count(*) FROM fixture_runs WHERE run_id=:run AND scenario_code=:case"
            ), {"run": run, "case": case}).scalar_one()
            assert count == 1
            metric_count = conn.execute(text(
                "SELECT count(*) FROM metric_series WHERE run_id=:run"
            ), {"run": run}).scalar_one()
            assert metric_count == result["observation_counts"]["metric_samples"]
            persisted = conn.execute(text(
                "SELECT id FROM incidents WHERE run_id=:run ORDER BY id"
            ), {"run": run}).scalars().all()
            assert set(persisted) == set(ids)
        for incident in ids:
            detail = client.get(f"/incidents/{incident}", headers=headers)
            assert detail.status_code == 200
            assert detail.json()["incident"]["run_id"] == run
            assert detail.json()["incident"]["status"] == "ATTRIBUTING"
            assert detail.json()["attribution"] is None
            if case == "E":
                assert detail.json()["incident"]["severity"] == "SEV-2"
                assert detail.json()["incident"]["service_id"] == "payments-api"
            if not result["observation_counts"]["requests"]:
                assert detail.json()["incident"]["error_budget_remaining"] is None
                assert detail.json()["incident"]["autonomy_level"] == "L1"
        if ids:
            inc = ids[0]
            analyzed = client.post(f"/incidents/{inc}/analyze", headers=headers,
                                   json={"actor": "platform-demo"})
            assert analyzed.status_code == 200, f"{case}: analysis {analyzed.status_code}"
            expected_status = "ATTRIBUTED" if case in {"A", "I", "O"} else None
            if expected_status is not None:
                assert analyzed.json()["status"] == expected_status
                assert analyzed.json()["proposal"]["attribution"]["object_name"] == "ledger-service"
            elif case in {"J", "K", "L", "M", "N", "P"}:
                assert analyzed.json()["status"] == "NEEDS_REVIEW"
                assert analyzed.json()["proposal"]["attribution"] is None
            else:
                assert analyzed.json()["status"] in {"ATTRIBUTED", "NEEDS_REVIEW"}
            report = client.get(f"/incidents/{inc}/audit-report", headers=headers)
            assert report.status_code == 200
            sections = report.json()["sections"]
            assert sections["incident"]["status"] == analyzed.json()["status"]
            assert len(sections["queries"]) == 3
            assert sections["timeline"]
            assert not sections["actions"]
