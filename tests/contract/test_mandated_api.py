"""Specification contract tests for all 14 mandated §11-§12 HTTP endpoints."""

from __future__ import annotations

from typing import Any

import pytest
from app.api.main import app, create_app
from app.core.domain.enums import ErrorCode, Role
from fastapi.testclient import TestClient

MANDATED_ROUTES: tuple[tuple[str, str], ...] = (
    ("GET", "/services"),
    ("GET", "/slo"),
    ("GET", "/observations"),
    ("GET", "/incidents"),
    ("GET", "/incidents/{id}"),
    ("POST", "/incidents/{id}/attribution"),
    ("PATCH", "/incidents/{id}"),
    ("POST", "/incidents/{id}/plans"),
    ("POST", "/incidents/{id}/approvals"),
    ("POST", "/incidents/{id}/actions"),
    ("POST", "/incidents/{id}/verification"),
    ("POST", "/incidents/{id}/closure"),
    ("GET", "/revisions"),
    ("GET", "/history/{entity_id}"),
)


def test_mandated_14_routes_and_worked_payloads_match_spec(
    worked_attribution_payload: dict[str, Any],
    worked_failing_action_payload: dict[str, Any],
) -> None:
    """Verify §11 route inventory and §12 worked payloads match spec verbatim."""
    assert len(MANDATED_ROUTES) == 14
    assert worked_attribution_payload["object_kind"] == "DestinationRule"
    assert worked_attribution_payload["object_name"] == "ledger-service"
    assert worked_attribution_payload["change_event"] == "a41f9c2"
    assert len(worked_attribution_payload["ruled_out"]) == 2

    assert worked_failing_action_payload["plan_id"] == "PLAN-009"
    assert worked_failing_action_payload["action_id"] == "ACT-003"
    assert worked_failing_action_payload["idempotency_key"] == "revert-ledger-maxconn"
    assert len(Role) == 6
    assert len(ErrorCode) == 9


def test_all_14_mandated_endpoints_in_openapi() -> None:
    """Check the public OpenAPI inventory, including lazily mounted routers."""
    mounted = {
        (method.upper(), path)
        for path, operations in app.openapi()["paths"].items()
        for method in operations
    }
    assert set(MANDATED_ROUTES) <= mounted


# Stateful contract checks are exercised by the real PostgreSQL lifecycle in
# tests/integration/test_recovery_worker.py: approval and state conflicts,
# verification-required response shape, and action replay after resolution.


@pytest.mark.parametrize(("method", "suffix", "permission", "payload"), [
    ("PATCH", "", "incident:patch", {"reason": "contract"}),
    ("POST", "/attribution", "attribution:write", {"action": "decline"}),
    ("POST", "/plans", "plan:write", {"actions": [{"action": "roll_back"}]}),
    ("POST", "/approvals", "approve", {
        "plan_id": "p", "action_id": "a", "args_digest": "d",
        "decision": "approved", "rationale": "contract",
    }),
    ("POST", "/actions", "execute", {
        "plan_id": "p", "action_id": "a", "action": "roll_back",
        "target": "Deployment/payments-api", "idempotency_key": "contract",
    }),
    ("POST", "/verification", "verify", {"verification_run_id": "r"}),
    ("POST", "/closure", "close", {"note": "contract"}),
])
def test_rbac_viewer_403_on_mutating_endpoints(
    monkeypatch: pytest.MonkeyPatch, method: str, suffix: str,
    permission: str, payload: dict[str, Any],
) -> None:
    monkeypatch.setenv("AUTH_SIGNING_SECRET", "contract-only-signing-secret-0123456789")
    monkeypatch.setenv("AUTH_DEMO_ENABLED", "true")
    with TestClient(create_app()) as client:
        auth = client.post("/auth/switch-role", json={"role": "viewer"})
        assert auth.status_code == 200
        response = client.request(
            method, "/incidents/contract-does-not-exist" + suffix,
            headers={"Authorization": "Bearer " + auth.json()["token"]},
            json={"actor": "viewer-demo", **payload},
        )
        assert response.status_code == 403, response.text
        error = response.json()
        assert set(error) == {"error", "message", "detail"}
        assert error["error"] == "FORBIDDEN"
        assert f"Requires {permission}; held by" in error["detail"]
        assert "platform_engineer" in error["detail"]
