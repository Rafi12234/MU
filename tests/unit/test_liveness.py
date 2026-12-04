from fastapi.testclient import TestClient
from pytest import MonkeyPatch

from app.api.main import app


def test_liveness_does_not_require_database(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.delenv("POSTGRES_URL", raising=False)
    monkeypatch.delenv("API_INSTANCE_ID", raising=False)
    with TestClient(app) as client:
        response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "alive", "instance_id": "api-local"}


def test_liveness_identifies_replica(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("API_INSTANCE_ID", "api-2")
    with TestClient(app) as client:
        assert client.get("/health/live").json()["instance_id"] == "api-2"
