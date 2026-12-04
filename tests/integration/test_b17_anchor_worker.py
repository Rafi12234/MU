"""Real isolated PostgreSQL; simulated transport loss after a durable chain receipt."""
from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime

import pytest
from app.adapters.storage.anchor_worker import run_once
from app.adapters.storage.audit_batch_store import load_on
from app.adapters.storage.audit_store import AuditStore
from app.adapters.storage.crypto import PayloadCipher
from app.adapters.storage.postgres import Database
from app.core.domain.enums import HistoryEventType, Role
from app.core.events.types import DomainEvent
from extensions.ledger.chain import Receipt
from extensions.ledger.commitments import Batch
from sqlalchemy import text
from sqlalchemy.engine import make_url


class LostReceiptTransport:
    chain_id = 17777
    address = "0x" + "1" * 40

    def __init__(self) -> None:
        self.records: dict[str, Receipt] = {}
        self.effects = 0
        self.offline = True

    def anchor(self, batch: Batch) -> Receipt:
        if batch.batch_id not in self.records:
            self.effects += 1
            self.records[batch.batch_id] = Receipt(
                "0x" + "a" * 64, self.effects, self.chain_id, self.address,
            )
        if self.offline:
            raise TimeoutError("Synthetic receipt response loss")
        return self.records[batch.batch_id]


def test_pending_batch_reconciles_and_core_audit_continues() -> None:
    url = os.getenv("POSTGRES_TEST_URL")
    if not url:
        pytest.skip("isolated PostgreSQL required")
    parsed = make_url(url)
    assert parsed.host in {"localhost", "127.0.0.1", "::1"}
    assert parsed.database == "cha_bagan_test"
    db = Database(url)
    cipher = PayloadCipher(b"k" * 32, "test-key")
    port = LostReceiptTransport()

    def append() -> None:
        identifier = "TEST-" + uuid.uuid4().hex
        event = DomainEvent(
            event_id=identifier, stream_id=identifier, sequence=1, entity_id=identifier,
            event_type=HistoryEventType.INCIDENT_DETECTED, stage="observe",
            actor="sre-demo", role=Role.SRE, timestamp=datetime.now(UTC),
            note="synthetic private audit detail",
        )
        with db.transaction() as conn:
            AuditStore.append_on(conn, (event,), expected_version=0)

    try:
        append()
        assert run_once(db, cipher, port) == "DISABLED"
        assert port.effects == 0
        assert run_once(db, cipher, port, enabled=True) == "PENDING"
        assert port.effects == 1
        append()
        with db.engine.connect() as conn:
            row = conn.execute(text(
                "SELECT * FROM audit_batches ORDER BY first_seq LIMIT 1"
            )).mappings().one()
            assert row["status"] == "PENDING"
            assert row["tx_hash"] is None and len(row["salt_nonce"]) == 12
            assert len(row["salt_cipher"]) == 48
            batch = load_on(conn, cipher, row["batch_id"], chain_id=port.chain_id,
                            address=port.address)
            assert batch.first_seq == 1
        port.offline = False
        assert run_once(db, cipher, port, enabled=True) == "ANCHORED"
        assert port.effects == 1
        assert run_once(db, cipher, port, enabled=True) == "ANCHORED"
        assert port.effects == 2
        assert run_once(db, cipher, port, enabled=True) == "EMPTY"
        with db.engine.connect() as conn:
            assert conn.execute(text(
                "SELECT count(*) FROM audit_batches WHERE status='ANCHORED'"
            )).scalar_one() == 2
    finally:
        db.close()
