from datetime import UTC, datetime, timedelta

import pytest
from app.adapters.storage.twin_snapshot import from_observations


def test_snapshot_from_stored_observations() -> None:
    now = datetime.now(UTC)
    run = {"adapter_mode": "fixture", "run_id": "run", "source_digest": "a" * 64,
           "window_start": now, "window_end": now + timedelta(seconds=20)}
    revision = {"id": "rev", "field": "trafficPolicy.connectionPool.tcp.maxConnections",
                "current_value": "2", "previous_value": "25"}
    rows = [{"id": str(i), "request_identity": str(i), "raw_req_id": str(i),
             "is_canary": False, "mesh_rejected": False, "attempt_number": 1,
             "route": "/pay", "outcome": "success", "latency_ms": 100} for i in range(20)]
    snapshot, candidate = from_observations(run, revision, "DestinationRule/ledger", rows)
    assert snapshot.arrival_rate == 1 and snapshot.connections == 2
    assert snapshot.assumptions and candidate.apply(snapshot).connections == 25
    assert snapshot == from_observations(run, revision, "DestinationRule/ledger", rows)[0]
    rows[0]["route"] = "/other"
    with pytest.raises(ValueError, match="unambiguous"):
        from_observations(run, revision, "DestinationRule/ledger", rows)


def test_shared_pool_snapshot_preserves_multi_route_load_and_uncertainty() -> None:
    now = datetime.now(UTC)
    run = {"adapter_mode": "fixture", "run_id": "run", "source_digest": "b" * 64,
           "window_start": now, "window_end": now + timedelta(seconds=300)}
    revision = {"id": "rev", "field": "trafficPolicy.connectionPool.tcp.maxConnections",
                "object_kind": "DestinationRule", "object_name": "ledger-service",
                "current_value": "20", "previous_value": "200"}
    routes = ("/v1/payments/charge", "/v1/payments/refund", "/v1/payments/status")
    rows = [{"id": str(i), "request_identity": str(i), "raw_req_id": str(i),
             "is_canary": False, "mesh_rejected": False, "attempt_number": 1,
             "route": routes[i % 3], "outcome": "success", "latency_ms": 51}
            for i in range(30000)]
    target = "DestinationRule/ledger-service"
    with pytest.raises(ValueError, match="unambiguous"):
        from_observations(run, revision, target, rows)
    snapshot, candidate = from_observations(run, revision, target, rows, shared_pool=True)
    assert snapshot.arrival_rate == 100
    assert snapshot.connections == 20
    assert candidate.apply(snapshot).connections == 200
    assert any("not calibrated" in item for item in snapshot.assumptions)
    assert snapshot == from_observations(run, revision, target, rows, shared_pool=True)[0]
    with pytest.raises(ValueError, match="exact DestinationRule"):
        from_observations(run, revision, "DestinationRule/other", rows, shared_pool=True)
