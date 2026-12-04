from fastapi.testclient import TestClient

from app.api.main import create_app
from app.worker.observer import rules_states


def test_metrics_no_sensitive_labels() -> None:
    with TestClient(create_app()) as client:
        assert client.get("/not-a-real-route?private=secret").status_code == 404
        data = client.get("/metrics").text
        assert "mu_api_requests_total 1" in data
        assert "mu_api_errors_total 0" in data
        assert "secret" not in data


def test_unknown_alert_does_not_clear() -> None:
    assert rules_states({"status": "error"}) == {}
    rules = {"status": "success", "data": {"groups": [{"rules": [
        {"name": "MuWorkerStall", "health": "ok", "state": "firing"},
        {"name": "MuApiBurn", "health": "ok", "state": "inactive"},
        {"name": "MuSelfHealConflict", "health": "err", "state": "inactive"},
    ]}]}}
    assert rules_states(rules) == {"MuWorkerStall": True, "MuApiBurn": False}
