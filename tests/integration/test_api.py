"""B06: real DB, authenticated read models and audited updates."""
from __future__ import annotations

import os
import uuid

import pytest
from app.adapters.storage.postgres import Database
from app.adapters.storage.repositories import Repositories
from app.api.main import create_app
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url


@pytest.fixture
def db() -> Database:
    url = os.getenv("POSTGRES_TEST_URL")
    if not url:
        pytest.skip("isolated PostgreSQL integration job required")
    parsed = make_url(url)
    assert parsed.host in {"localhost", "127.0.0.1", "::1"}
    assert parsed.database == "cha_bagan_test"
    return Database(url)


def headers(client: TestClient, role: str) -> dict[str, str]:
    response = client.post("/auth/switch-role", json={"role": role})
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["token"]}


def test_auth_and_readiness(monkeypatch: pytest.MonkeyPatch, db: Database) -> None:
    monkeypatch.setenv("AUTH_SIGNING_SECRET", "test-only-secret-0123456789-abcdef")
    monkeypatch.setenv("AUTH_DEMO_ENABLED", "true")
    monkeypatch.setenv("REQUIRE_WORKER", "false")
    with TestClient(create_app(db)) as client:
        assert client.get("/health/live").status_code == 200
        assert client.get("/health/ready").status_code == 200
        assert client.get("/services").status_code == 401
        viewer = headers(client, "viewer")
        assert len(client.get("/services", headers=viewer).json()) == 8
        assert client.get("/auth/me", headers=viewer).json()["role"] == "viewer"
        invalid = {"Authorization": "Bearer invalid"}
        assert client.get("/services", headers=invalid).status_code == 401
        body = {"severity": "SEV-2", "severity_reason": "test", "actor": "viewer-demo",
                "reason": "test"}
        assert client.patch("/incidents/unknown", headers=viewer, json=body).status_code == 403
        platform = headers(client, "platform_engineer")
        body["actor"] = "platform-demo"
        response = client.patch("/incidents/unknown", headers=platform, json=body)
        assert response.status_code == 404, response.text
        assert set(response.json()) == {"error", "message", "detail"}
        monkeypatch.setenv("AUTH_DEMO_ENABLED", "false")
        assert client.post("/auth/switch-role", json={"role": "viewer"}).status_code == 403


def test_observations_and_incident_patch(
    monkeypatch: pytest.MonkeyPatch, db: Database
) -> None:
    monkeypatch.setenv("AUTH_SIGNING_SECRET", "test-only-secret-0123456789-abcdef")
    monkeypatch.setenv("AUTH_DEMO_ENABLED", "true")
    repo = Repositories(db)
    inc_id = f"INC-{uuid.uuid4().hex}"
    with db.transaction() as conn:
        repo.insert_on(conn, "incidents", {
            "id": inc_id, "service_id": "payments-api", "summary": "synthetic",
            "severity": "SEV-2", "severity_reason": "test", "error_budget_remaining": 1,
        })
    with TestClient(create_app(db)) as client:
        platform = headers(client, "platform_engineer")
        response = client.patch(f"/incidents/{inc_id}", headers=platform, json={
            "severity": "SEV-1", "severity_reason": "synthetic escalation",
            "actor": "platform-demo", "reason": "integration test",
        })
        assert response.status_code == 200, response.text
        detail = client.get(f"/incidents/{inc_id}", headers=platform)
        assert detail.status_code == 200, detail.text
        history = client.get(f"/history/{inc_id}", headers=platform)
        assert history.status_code == 200, history.text
        assert history.json()
        assert client.get("/observations", headers=platform).status_code == 200
        assert client.get("/slo", headers=platform).status_code == 200
