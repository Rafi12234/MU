from datetime import UTC, datetime

import pytest
from app.adapters.storage.crypto import PayloadCipher, associated_data
from app.adapters.storage.privacy_sanitizer import Denied, sanitize_for_purpose
from app.core.domain.enums import Role
from extensions.ledger.commitments import build_batch, decision_commitment, verify_batch


def event(seq: int) -> dict:
    return {"audit_seq": seq, "id": f"event-{seq}", "stream_id": "stream",
            "stream_seq": seq, "entity_id": "incident", "event_type": "decision",
            "stage": "DECIDE", "actor": "synthetic", "role": "sre",
            "timestamp": datetime(2026, 1, 1, tzinfo=UTC), "note": "synthetic marker",
            "before_value": {"x": 2}, "after_value": {"x": 3}, "evidence_ids": ["e1"]}


def test_commitment_integrity() -> None:
    rows = [event(1), event(2)]
    salt = b"s" * 32
    batch = build_batch(rows, salt, None)
    assert batch == build_batch(rows, salt, None)
    assert batch != build_batch(rows, b"t" * 32, None)
    chain = (bytes.fromhex(batch.batch_digest), 1, 2, True)
    assert verify_batch(batch, rows, salt, chain) == "MATCH"
    assert verify_batch(batch, rows, salt, None) == "UNAVAILABLE"
    assert verify_batch(batch, rows, salt, (b"", 0, 0, False)) == "NOT_ANCHORED"
    assert verify_batch(batch, [event(1)], salt, chain) == "MISMATCH"
    changed = [dict(rows[0], note="changed"), rows[1]]
    assert verify_batch(batch, changed, salt, chain) == "MISMATCH"
    with pytest.raises(ValueError, match="noncontiguous"):
        build_batch([event(1), event(3)], salt, None)
    args = batch.chain_arguments()
    assert len(args[0]) == len(args[1]) == 32 and args[2:] == (1, 2)
    assert b"synthetic" not in args[0] + args[1]
    assert build_batch([event(3)], salt, batch.batch_digest).first_seq == 3


def test_decision_commitment_and_encryption() -> None:
    record = {"decision": "approved", "actor": "synthetic", "note": "private"}
    salt = b"s" * 32
    assert decision_commitment(record, salt, 1) != decision_commitment(record, salt, 4)
    assert decision_commitment(record, salt, 1) != decision_commitment(
        dict(record, decision="rejected"), salt, 1,
    )
    cipher = PayloadCipher(b"k" * 32, "test")
    aad = associated_data("audit_batch", "id", "salt", 1)
    encrypted = cipher.encrypt(salt, aad)
    assert encrypted.ciphertext != salt
    assert cipher.decrypt(encrypted, aad) == salt
    assert cipher.encrypt(salt, aad).nonce != encrypted.nonce
    from cryptography.exceptions import InvalidTag
    with pytest.raises(InvalidTag):
        cipher.decrypt(encrypted, aad + b"changed")


def test_dlp_refuses_synthetic_secret() -> None:
    denied = sanitize_for_purpose({"metrics": {"api_key": "synthetic-secret"}},
                                  Role.SRE, "hosted_llm", "test")
    assert isinstance(denied, Denied)
    assert "synthetic-secret" not in denied.reason
