"""Cross-extension fixture evidence test support, deliberately offline."""
from __future__ import annotations

from app.adapters.storage.anchor_worker import run_once
from app.adapters.storage.audit_batch_store import load_on
from app.adapters.storage.crypto import PayloadCipher
from app.adapters.storage.postgres import Database
from extensions.learning.q_policy import Policy, State, Transition
from extensions.ledger.chain import Receipt
from extensions.ledger.commitments import Batch
from sqlalchemy import text


class MemoryAnchor:
    """Test double only; separate B17 CI exercises real contracts."""

    chain_id = 17777
    address = "0x" + "2" * 40

    def __init__(self) -> None:
        self.batches: dict[str, Batch] = {}

    def anchor(self, batch: Batch) -> Receipt:
        if batch.batch_id in self.batches and self.batches[batch.batch_id] != batch:
            raise ValueError("Conflicting commitment")
        self.batches[batch.batch_id] = batch
        return Receipt("0x" + batch.batch_digest, 1, self.chain_id, self.address)


def verify_offline_extension_bridge(db: Database, incident_id: str) -> None:
    # Consume recorded synthetic verification only, never train on a forecast or HTTP success.
    with db.engine.connect() as conn:
        verified = conn.execute(text("""
            SELECT id,action_id FROM verifications
            WHERE incident_id=:id AND verification_status='VERIFIED'
                AND cause_removed AND symptom_resolved
            ORDER BY created_at,id
        """), {"id": incident_id}).mappings().all()
        status = conn.execute(text("SELECT status FROM incidents WHERE id=:id"),
                              {"id": incident_id}).scalar_one()
    assert status == "RESOLVED" and len(verified) == 2
    policy = Policy()
    state = State("pool_overflow", "high", "complete", "low", "single")
    for row in verified:
        update = policy.update(Transition(
            state, "roll_back", "recovery", state, True, row["id"],
            ("roll_back",), (), verified=True,
        ))
        assert update is not None and update > 0
    assert policy.rank(state, ("roll_back",))[0] == "roll_back"
    cipher = PayloadCipher(b"t" * 32, "t04-fixture")
    anchor = MemoryAnchor()
    for _ in range(30):
        result = run_once(db, cipher, anchor, enabled=True)
        if result == "EMPTY":
            break
        assert result == "ANCHORED"
    else:
        raise AssertionError("Fixture audit did not drain")
    assert anchor.batches
    with db.engine.connect() as conn:
        count = conn.execute(text("""
            SELECT count(*) FROM audit_batch_events m
            JOIN domain_events e ON e.id=m.event_id JOIN audit_batches b ON b.batch_id=m.batch_id
            WHERE e.entity_id=:id AND b.status='ANCHORED'
        """), {"id": incident_id}).scalar_one()
        total = conn.execute(text("""
            SELECT count(*) FROM domain_events WHERE entity_id=:id
        """), {"id": incident_id}).scalar_one()
        assert count == total and total > 0
        for identifier, batch in anchor.batches.items():
            assert load_on(conn, cipher, identifier, chain_id=anchor.chain_id,
                           address=anchor.address) == batch
