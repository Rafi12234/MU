"""Isolated DB: committed events -> notification outbox -> fake Bot API."""
from __future__ import annotations

import json
import os
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from app.adapters.notifications.queue import record_on
from app.adapters.notifications.telegram import TelegramNotifier
from app.adapters.storage.postgres import Database
from app.adapters.storage.repositories import Repositories
from app.api.auth import Principal
from app.api.main import create_app
from app.api.routes.read import event_on
from app.core.domain.enums import HistoryEventType, Role
from app.worker.observer import reconcile_alerts, snapshot
from app.worker.telegram import Worker
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url


def test_telegram_outbox_lifecycle(monkeypatch: pytest.MonkeyPatch) -> None:
    url = os.getenv("POSTGRES_TEST_URL")
    if not url:
        pytest.skip("isolated PostgreSQL integration required")
    parsed = make_url(url)
    assert parsed.host in {"localhost", "127.0.0.1", "::1"}
    assert parsed.database == "cha_bagan_test"
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "123")
    monkeypatch.setenv("TELEGRAM_CHAT_ID_PAYMENTS", "456")
    monkeypatch.setenv("AUTH_DEMO_ENABLED", "true")
    monkeypatch.setenv("AUTH_SIGNING_SECRET", "test-only-secret-0123456789-abcdef")
    db = Database(url)
    repo = Repositories(db)
    inc, run = "INC-" + uuid.uuid4().hex, "RUN-" + uuid.uuid4().hex
    principal = Principal("platform-demo", Role.PLATFORM_ENGINEER)
    now = datetime.now(UTC)
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(json.loads(request.content))
        if len(requests) == 1:
            return httpx.Response(429, json={"parameters": {"retry_after": 30}})
        return httpx.Response(200, json={"ok": True, "result": {"message_id": len(requests)}})

    try:
        with db.transaction() as conn:
            repo.insert_on(conn, "fixture_runs", {
                "run_id": run, "scenario_code": "test", "adapter_mode": "fixture",
                "window_start": now-timedelta(minutes=2), "window_end": now,
                "source_digest": "a"*64,
            })
            repo.insert_on(conn, "incidents", {
                "id": inc, "run_id": run, "service_id": "payments-api",
                "summary": "synthetic private text", "severity": "SEV-2",
                "severity_reason": "test", "status": "ATTRIBUTING",
                "autonomy_level": "L2", "error_budget_remaining": 1,
            })
            repo.insert_on(conn, "request_observations", {
                "id": "OBS-" + uuid.uuid4().hex, "run_id": run, "raw_req_id": "request",
                "timestamp": now-timedelta(minutes=1), "route": "/pay",
                "service": "payments-api", "outcome": "error", "latency_ms": 10,
                "attempt_number": 1,
            })
            monkeypatch.setenv("TELEGRAM_ENABLED", "false")
            event_on(conn, inc, HistoryEventType.INCIDENT_DETECTED, principal, "off", {}, {})
            assert conn.execute(text(
                "SELECT count(*) FROM notifications WHERE channel='telegram'"
            )).scalar_one() == 0
            monkeypatch.setenv("TELEGRAM_ENABLED", "true")
            event = event_on(conn, inc, HistoryEventType.INCIDENT_DETECTED, principal,
                             "test", {}, {})
            record_on(conn, event, HistoryEventType.INCIDENT_DETECTED, inc, {})
            assert conn.execute(text(
                "SELECT count(*) FROM notifications WHERE channel='telegram' AND event_id=:id"
            ), {"id": event}).scalar_one() == 1
        with httpx.Client(transport=httpx.MockTransport(handler)) as http:
            worker = Worker(db, TelegramNotifier("123456789:" + "x"*35, http), "test-worker")
            assert worker.run_once()
            assert not worker.run_once()
            assert len(requests) == 1
            assert snapshot(db)["queue_depth"] == 0
            assert requests[0]["chat_id"] == "456"
            assert "1/1 (100.00%)" in requests[0]["text"]
            assert "synthetic private text" not in requests[0]["text"]
            with db.transaction() as conn:
                state = conn.execute(text("""
                    SELECT j.state,j.available_at>now() AS delayed FROM outbox_jobs j
                    WHERE event_id=:id AND job_type='send_notification'
                """), {"id": event}).mappings().one()
                assert state["state"] == "PENDING" and state["delayed"]
                event_on(conn, inc, HistoryEventType.CAUSE_DECLINED, principal, "review", {}, {})
                conn.execute(text(
                    "UPDATE outbox_jobs SET available_at=now() WHERE event_id=:id"
                ), {"id": event})
            assert worker.run_once()
            assert worker.run_once()
            assert not worker.run_once()
            assert len(requests) == 3
            with TestClient(create_app(db)) as client:
                auth = client.post("/auth/switch-role", json={"role": "platform_engineer"})
                headers = {"Authorization": "Bearer " + auth.json()["token"]}
                inbox = client.get("/notifications", headers=headers).json()
                rows = [r for r in inbox if r["channel"] == "telegram"]
                assert len(rows) == 2 and all(r["state"] == "SENT" for r in rows)
                assert all("chat_id" not in r and "message" not in r for r in rows)
                test = client.post("/notifications/test", headers=headers)
                assert test.status_code == 200, test.text
                assert worker.run_once()
                assert "TEST" in requests[-1]["text"]
                viewer = client.post("/auth/switch-role", json={"role": "viewer"})
                viewer_headers = {"Authorization": "Bearer " + viewer.json()["token"]}
                assert client.post("/notifications/test", headers=viewer_headers).status_code == 403
                assert not any(r["channel"] == "telegram" for r in client.get(
                    "/notifications", headers=viewer_headers,
                ).json())
            for state in (True, True, False):
                reconcile_alerts(db, {"MuWorkerStall": state})
            assert worker.run_once() and worker.run_once() and not worker.run_once()
            assert "MuWorkerStall - FIRING" in requests[-2]["text"]
            assert "MuWorkerStall - CLEARED" in requests[-1]["text"]
            with db.engine.connect() as conn:
                delivery = conn.execute(text("""
                    SELECT event_type,after_value FROM domain_events
                    WHERE entity_id=:id AND stage='notification' ORDER BY audit_seq
                """), {"id": inc}).mappings().all()
                assert [e["event_type"] for e in delivery] == [
                    "notification_failed", "notification_sent", "notification_sent",
                ]
                assert all("message" not in e["after_value"] for e in delivery)
    finally:
        db.close()
