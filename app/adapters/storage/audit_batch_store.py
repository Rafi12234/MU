"""Optional PostgreSQL batch preparation; authoritative audit stays independent of chain."""
from __future__ import annotations

import os
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.adapters.storage.crypto import EncryptedPayload, PayloadCipher, associated_data
from extensions.ledger.commitments import Batch, build_batch, verify_batch


def prepare_on(conn: Connection, cipher: PayloadCipher, *, chain_id: int,
               address: str, enabled: bool = False) -> str | None:
    """Persist encrypted salt, contiguous membership and pending batch atomically."""
    if not enabled:
        raise ValueError("Blockchain anchoring disabled")
    if type(chain_id) is not int or chain_id <= 0 or not address.startswith("0x"):
        raise ValueError("Trusted chain configuration required")
    # One transactional lock serializes batch selection, never held for RPC.
    conn.execute(text("SELECT pg_advisory_xact_lock(6181701)"))
    latest = conn.execute(text(
        "SELECT * FROM audit_batches ORDER BY last_seq DESC LIMIT 1"
    )).mappings().one_or_none()
    if latest is not None and (
        latest["chain_id"] != chain_id or latest["contract_address"] != address
    ):
        raise ValueError("Chain configuration changed")
    last = latest["last_seq"] if latest is not None else 0
    previous = latest["batch_digest"] if latest is not None else None
    events = [dict(row) for row in conn.execute(text(
        "SELECT * FROM domain_events WHERE audit_seq>:seq ORDER BY audit_seq LIMIT 100"
    ), {"seq": last}).mappings()]
    if not events:
        return None
    if events[0]["audit_seq"] != last + 1:
        raise ValueError("Audit sequence gap")
    salt = os.urandom(32)
    batch = build_batch(events, salt, previous)
    encrypted = cipher.encrypt(salt, associated_data("audit_batch", batch.batch_id, "salt", 1))
    conn.execute(text("""
        INSERT INTO audit_batches(batch_id,schema_version,first_seq,last_seq,
            previous_batch_digest,batch_digest,salt_cipher,salt_nonce,key_id,
            chain_id,contract_address)
        VALUES (:id,1,:first,:last,:previous,:digest,:cipher,:nonce,:key,:chain,:address)
    """), {"id": batch.batch_id, "first": batch.first_seq, "last": batch.last_seq,
           "previous": previous, "digest": batch.batch_digest,
           "cipher": encrypted.ciphertext, "nonce": encrypted.nonce, "key": encrypted.key_id,
           "chain": chain_id, "address": address})
    for event, event_digest in zip(events, batch.event_digests, strict=True):
        conn.execute(text("""
            INSERT INTO audit_batch_events(batch_id,event_id,audit_seq,event_digest)
            VALUES (:id,:event,:seq,:digest)
        """), {"id": batch.batch_id, "event": event["id"], "seq": event["audit_seq"],
               "digest": event_digest})
    return batch.batch_id


def load_on(conn: Connection, cipher: PayloadCipher, batch_id: str,
            *, chain_id: int, address: str) -> Batch:
    row = conn.execute(text(
        "SELECT * FROM audit_batches WHERE batch_id=:id"
    ), {"id": batch_id}).mappings().one()
    if row["chain_id"] != chain_id or row["contract_address"] != address:
        raise ValueError("Untrusted chain metadata")
    members = conn.execute(text("""
        SELECT event_id,audit_seq,event_digest FROM audit_batch_events
        WHERE batch_id=:id ORDER BY audit_seq
    """), {"id": batch_id}).mappings().all()
    events = [dict(event) for event in conn.execute(text("""
        SELECT * FROM domain_events WHERE audit_seq BETWEEN :first AND :last
        ORDER BY audit_seq
    """), {"first": row["first_seq"], "last": row["last_seq"]}).mappings()]
    if [(m["event_id"], m["audit_seq"]) for m in members] != [
        (e["id"], e["audit_seq"]) for e in events
    ]:
        raise ValueError("Audit membership mismatch")
    salt = cipher.decrypt(
        EncryptedPayload(bytes(row["salt_cipher"]), bytes(row["salt_nonce"]), row["key_id"]),
        associated_data("audit_batch", batch_id, "salt", 1),
    )
    batch = Batch(batch_id, row["first_seq"], row["last_seq"], row["previous_batch_digest"],
                  tuple(m["event_digest"] for m in members), row["batch_digest"])
    if verify_batch(batch, events, salt, None) != "UNAVAILABLE":
        raise ValueError("Audit commitment mismatch")
    return batch


def pending_on(conn: Connection) -> list[dict[str, Any]]:
    return [dict(row) for row in conn.execute(text("""
        SELECT batch_id,status,first_seq,last_seq FROM audit_batches
        WHERE status IN ('PENDING','FAILED','MISMATCH') ORDER BY first_seq LIMIT 100
    """)).mappings()]
