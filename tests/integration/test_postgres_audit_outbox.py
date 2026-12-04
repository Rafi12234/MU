"""Real PostgreSQL integration checks; only an isolated local test database is allowed."""
from __future__ import annotations

import asyncio
import os
import uuid
from datetime import UTC, datetime

import pytest
from app.adapters.storage.audit_store import AuditStore
from app.adapters.storage.outbox import Outbox
from app.adapters.storage.postgres import Database
from app.adapters.storage.repositories import Repositories
from app.adapters.storage.schema_check import check_schema
from app.adapters.storage.seed import seed
from app.core.domain.enums import HistoryEventType, Role
from app.core.domain.errors import InvalidStateTransitionError
from app.core.events.types import DomainEvent
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import DBAPIError


@pytest.fixture
def db() -> Database:
    url = os.getenv("POSTGRES_TEST_URL")
    if not url:
        pytest.skip("isolated PostgreSQL integration job required")
    parsed = make_url(url)
    assert parsed.host in {"localhost", "127.0.0.1", "::1"}
    assert parsed.database == "cha_bagan_test"
    database = Database(url)
    try:
        yield database
    finally:
        database.close()


def event(stream: str, seq: int = 1) -> DomainEvent:
    return DomainEvent(
        event_id=f"EVT-{uuid.uuid4().hex}", stream_id=stream, sequence=seq,
        entity_id=stream, event_type=HistoryEventType.INCIDENT_DETECTED, stage="observe",
        actor="sre-demo", role=Role.SRE, timestamp=datetime.now(UTC), note="synthetic test",
    )


def test_schema_and_idempotent_seed(db: Database) -> None:
    assert db.ping()
    assert check_schema(db) == []
    seed(db)
    seed(db)
    repo = Repositories(db)
    assert len(repo.list("services")) == 8
    assert len(repo.list("demo_actors")) == 6
    assert len(repo.list("slo_configs")) == 5
    assert len(repo.list("service_dependencies")) == 4


@pytest.mark.asyncio
async def test_concurrent_gap_free_audit_and_stale_stream(db: Database) -> None:
    audit = AuditStore(db)
    events = [event(f"TEST-{uuid.uuid4().hex}") for _ in range(8)]
    await asyncio.gather(*(audit.append((e,), expected_version=0) for e in events))
    for e in events:
        assert (await audit.read_stream(e.stream_id))[0] == e
    with pytest.raises(InvalidStateTransitionError):
        await audit.append((event(events[0].stream_id, 2),), expected_version=0)
    with db.engine.connect() as conn:
        count, maximum = conn.execute(text(
            "SELECT count(*),max(audit_seq) FROM domain_events"
        )).one()
        assert count == maximum
    with pytest.raises(DBAPIError), db.transaction() as conn:
        conn.execute(text("UPDATE domain_events SET note='mutated' WHERE id=:id"),
                     {"id": events[0].event_id})


def test_version_and_outbox_fencing(db: Database) -> None:
    repo = Repositories(db)
    outbox = Outbox(db)
    inc_id = f"INC-{uuid.uuid4().hex}"
    evt = event(inc_id)
    job_id = f"JOB-{uuid.uuid4().hex}"
    with db.transaction() as conn:
        repo.insert_on(conn, "incidents", {
            "id": inc_id, "service_id": "ledger-service", "summary": "synthetic",
            "severity": "SEV-2", "severity_reason": "test", "error_budget_remaining": 1,
        })
        updated = repo.update_incident_on(conn, inc_id, 1, {"status": "ATTRIBUTING"})
        assert updated["version"] == 2
        AuditStore.append_on(conn, (evt,), expected_version=0)
        first = outbox.enqueue_on(conn, job_id, job_id, "execute_action", evt.event_id, {})
        again = outbox.enqueue_on(conn, job_id, job_id, "execute_action", evt.event_id, {})
        assert first["id"] == again["id"]
    with pytest.raises(InvalidStateTransitionError), db.transaction() as conn:
        repo.update_incident_on(conn, inc_id, 1, {"status": "PLANNING"})
    claimed = outbox.claim("worker-test")
    assert claimed is not None and claimed["id"] == job_id
    assert not outbox.complete(job_id, "worker-test", claimed["lease_token"] + 1)
    assert not outbox.complete(job_id, "other-worker", claimed["lease_token"])
    assert outbox.complete(job_id, "worker-test", claimed["lease_token"])
    outbox.heartbeat("worker-test")
    assert outbox.claim("worker-test") is None


def test_slo_history_and_action_idempotency(db: Database) -> None:
    repo = Repositories(db)
    with db.transaction() as conn:
        config = repo.get_on(conn, "slo_configs", service="payments-api")
        updated = repo.update_slo_on(
            conn, "payments-api", config["config_version"], {"objective": "0.99"}, "sre-demo"
        )
        assert updated["config_version"] == config["config_version"] + 1
        assert len(repo.list_on(conn, "slo_config_history", {"slo_id": config["id"]})) >= 2
        inc_id = f"INC-{uuid.uuid4().hex}"
        plan_id = f"PLAN-{uuid.uuid4().hex}"
        action_id = f"ACT-{uuid.uuid4().hex}"
        repo.insert_on(conn, "incidents", {
            "id": inc_id, "service_id": "payments-api", "summary": "synthetic",
            "severity": "SEV-2", "severity_reason": "test", "error_budget_remaining": 1,
        })
        repo.insert_on(conn, "remediation_plans", {
            "id": plan_id, "incident_id": inc_id, "ladder_level": "refresh", "safety_verdict": {},
        })
        values = {
            "id": action_id, "plan_id": plan_id, "incident_id": inc_id,
            "ladder_level": "refresh", "action": "refresh", "target": "cache",
            "args_digest": "a" * 64, "idempotency_key": action_id,
            "idempotency_class": "idempotent", "reversibility": "reversible",
            "blast_radius": [], "requires_approval": False, "action_number": 1,
        }
        _, replayed = repo.insert_action_on(conn, values)
        assert not replayed
        _, replayed = repo.insert_action_on(conn, values)
        assert replayed
        with pytest.raises(InvalidStateTransitionError):
            repo.insert_action_on(conn, {**values, "args_digest": "b" * 64})
