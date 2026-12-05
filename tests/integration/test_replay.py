"""Official fixture replay, idempotency, explicit review and kill switch."""
import os
import uuid
from dataclasses import replace
from unittest.mock import AsyncMock, patch

import pytest
from app.adapters.fixtures.ingest import load_pinned
from app.adapters.storage.postgres import Database
from app.adapters.telemetry.otel_replayer import ReplayResult
from app.api.main import create_app
from app.api.routes.replay import export_fixture_signals
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url


def test_replay_and_control(monkeypatch: pytest.MonkeyPatch) -> None:
    url = os.getenv("POSTGRES_TEST_URL")
    if not url:
        pytest.skip("isolated PostgreSQL integration job required")
    parsed = make_url(url)
    assert parsed.host in {"localhost", "127.0.0.1", "::1"}
    assert parsed.database == "cha_bagan_test"
    monkeypatch.setenv("AUTH_SIGNING_SECRET", "test-only-secret-0123456789-abcdef")
    monkeypatch.setenv("AUTH_DEMO_ENABLED", "true")
    monkeypatch.setenv("REASONING_ADAPTER", "rules")
    with TestClient(create_app(Database(url))) as client:
        token = client.post("/auth/switch-role", json={"role": "platform_engineer"}).json()["token"]
        headers = {"Authorization": "Bearer " + token}
        run = "replay-" + uuid.uuid4().hex
        data = {"actor": "platform-demo", "scenario": "A", "run_id": run}
        response = client.post("/replay", headers=headers, json=data)
        assert response.status_code == 200, response.text
        result = response.json()
        assert result["created"]
        assert result["incident_ids"]
        again = client.post("/replay", headers=headers, json=data)
        assert again.status_code == 200, again.text
        assert not again.json()["created"]
        assert again.json()["incident_ids"] == result["incident_ids"]
        inc = result["incident_ids"][0]
        detail = client.get(f"/incidents/{inc}", headers=headers).json()["incident"]
        assert abs(float(detail["error_budget_consumed"]) - 0.0164) < 0.0001
        assert detail["blast_radius"]["budget_basis"] == "declared_fixture_rps"
        inbox = client.get("/notifications", headers=headers)
        assert inbox.status_code == 200, inbox.text
        detected = [n for n in inbox.json() if n["entity_id"] == inc
                    and n["kind"] == "incident_detected"]
        assert len(detected) == 1
        catalog = client.get("/scenarios", headers=headers).json()
        assert "variant-http2" in catalog["scenarios"]
        assert catalog["quarantined"] == ["Q", "R"]
        analyzed = client.post(f"/incidents/{inc}/analyze", headers=headers,
                               json={"actor": "platform-demo"})
        assert analyzed.status_code == 200, analyzed.text
        assert analyzed.json()["status"] == "ATTRIBUTED"
        claim = analyzed.json()["proposal"]["attribution"]
        assert claim["object_name"] == "ledger-service"
        assert claim["field"] == "trafficPolicy.connectionPool.tcp.maxConnections"
        assert len(claim["evidence_ids"]) >= 4
        report = client.get(f"/incidents/{inc}/audit-report", headers=headers)
        assert report.status_code == 200, report.text
        assert report.json()["sections"]["incident"]["id"] == inc
        assert report.json()["sections"]["timeline"]
        viewer = client.post("/auth/switch-role", json={"role": "viewer"}).json()["token"]
        assert client.get(f"/incidents/{inc}/audit-report", headers={
            "Authorization": "Bearer " + viewer,
        }).status_code == 403
        before = client.get("/agent/control", headers=headers).json()
        changed = client.put("/agent/control", headers=headers, json={
            "actor": "platform-demo", "version": before["version"],
            "default_autonomy_level": "L3", "kill_switch_active": True, "reason": "test stop",
        })
        assert changed.status_code == 200, changed.text
        assert changed.json()["default_autonomy_level"] == "L0"
        restored = client.put("/agent/control", headers=headers, json={
            "actor": "platform-demo", "version": changed.json()["version"],
            "default_autonomy_level": before["default_autonomy_level"],
            "kill_switch_active": before["kill_switch_active"], "reason": "restore test state",
        })
        assert restored.status_code == 200, restored.text


@pytest.mark.parametrize("case", ["A", "I"])
async def test_export_fixture_signals(case: str) -> None:
    bundle, _ = load_pinned(case, "contract-export")
    # The actual pinned data remains untouched. The adapter boundary is mocked.
    metrics = bundle.metrics
    with patch("app.api.routes.replay.OTelReplayer") as factory:
        dispatch = AsyncMock(return_value=ReplayResult(
            bundle.run_id, len(metrics), len(bundle.logs), len(bundle.traces),
            0, 0, False,
        ))
        factory.return_value.replay_batch = dispatch
        remote = await export_fixture_signals(bundle)
        dispatch.assert_awaited_once_with(
            bundle.run_id, sequence=1, metrics=metrics, logs=bundle.logs, traces=bundle.traces,
        )
    assert remote["accepted_logs"] == len(bundle.logs)
    assert remote["accepted_traces"] == len(bundle.traces)
    assert remote["omitted_cumulative_series"] == 0
    assert not remote["degraded"]


async def test_export_fixture_preserves_degraded_collector_response() -> None:
    bundle, _ = load_pinned("A", "contract-export-failure")
    bundle = replace(bundle, metrics=())
    with patch("app.api.routes.replay.OTelReplayer") as factory:
        factory.return_value.replay_batch = AsyncMock(return_value=ReplayResult(
            bundle.run_id, 0, 0, 0, 0, 1, True,
        ))
        remote = await export_fixture_signals(bundle)
    assert remote["degraded"]
    assert remote["spooled_batches"] == 1
