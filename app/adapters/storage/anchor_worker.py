"""Explicit independent batch worker. Core dispatch does not depend on RPC."""
from __future__ import annotations

from typing import Literal, Protocol

from sqlalchemy import text

from app.adapters.storage.audit_batch_store import load_on, prepare_on
from app.adapters.storage.crypto import PayloadCipher
from app.adapters.storage.postgres import Database
from extensions.ledger.chain import Receipt
from extensions.ledger.commitments import Batch

Result = Literal["DISABLED", "BUSY", "EMPTY", "PENDING", "ANCHORED", "MISMATCH"]


class AnchorPort(Protocol):
    chain_id: int
    address: str

    def anchor(self, batch: Batch) -> Receipt: ...


def run_once(db: Database, cipher: PayloadCipher, port: AnchorPort, *,
             enabled: bool = False) -> Result:
    """One explicitly authorized isolated worker; retain pending state during outages."""
    if not enabled:
        return "DISABLED"
    # This independent session lock serializes the signer. No DB transaction
    # is held during RPC; committed pending batches survive process failure.
    with db.engine.connect() as conn:
        acquired = bool(conn.execute(text(
            "SELECT pg_try_advisory_lock(6181702)"
        )).scalar_one())
        conn.commit()
        if not acquired:
            return "BUSY"
        try:
            with conn.begin():
                prepare_on(conn, cipher, chain_id=port.chain_id, address=port.address, enabled=True)
                row = conn.execute(text("""
                    SELECT batch_id,status FROM audit_batches WHERE status <> 'ANCHORED'
                    ORDER BY first_seq LIMIT 1
                """)).mappings().one_or_none()
                if row is None:
                    return "EMPTY"
                identifier = str(row["batch_id"])
                if row["status"] == "MISMATCH":
                    return "MISMATCH"
                try:
                    batch = load_on(conn, cipher, identifier, chain_id=port.chain_id,
                                    address=port.address)
                except Exception:
                    conn.execute(text("""
                        UPDATE audit_batches SET status='MISMATCH',last_error='commitment_invalid'
                        WHERE batch_id=:id
                    """), {"id": identifier})
                    return "MISMATCH"
            try:
                receipt = port.anchor(batch)
            except ValueError:
                with conn.begin():
                    conn.execute(text("""
                        UPDATE audit_batches SET status='MISMATCH',last_error='chain_conflict'
                        WHERE batch_id=:id
                    """), {"id": identifier})
                return "MISMATCH"
            except Exception:
                with conn.begin():
                    conn.execute(text("""
                        UPDATE audit_batches SET status='PENDING',last_error='rpc_unavailable'
                        WHERE batch_id=:id
                    """), {"id": identifier})
                return "PENDING"
            if receipt.chain_id != port.chain_id or receipt.contract_address != port.address:
                with conn.begin():
                    conn.execute(text("""
                        UPDATE audit_batches SET status='MISMATCH',last_error='receipt_config'
                        WHERE batch_id=:id
                    """), {"id": identifier})
                return "MISMATCH"
            with conn.begin():
                conn.execute(text("""
                    UPDATE audit_batches SET status='ANCHORED',tx_hash=:tx,block_number=:block,
                        confirmed_at=now(),last_error=NULL WHERE batch_id=:id
                """), {"id": identifier, "tx": receipt.tx_hash, "block": receipt.block_number})
            return "ANCHORED"
        finally:
            if conn.in_transaction():
                conn.rollback()
            conn.execute(text("SELECT pg_advisory_unlock(6181702)"))
            conn.commit()
