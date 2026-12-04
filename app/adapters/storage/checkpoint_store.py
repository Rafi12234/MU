"""Durable scoped fixture checkpoints; no generic restoration or write authority."""
from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from typing import Any

from cryptography.exceptions import InvalidTag
from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.adapters.storage.crypto import EncryptedPayload, PayloadCipher, associated_data
from app.core.domain.models import RemediationAction
from app.core.policies.safety_types import compute_args_digest


def checkpoint_id(action: RemediationAction) -> str:
    return "CP-" + action.action_id


def _step(action: RemediationAction) -> int:
    value = action.args.get("progressive_step", 1)
    if type(value) is not int or not 1 <= value <= 7:
        raise ValueError("Invalid checkpoint step")
    return value


def _scope(action: RemediationAction) -> str:
    if action.action != "roll_back":
        raise ValueError("Checkpoint adapter supports scoped rollback only")
    if not all(isinstance(action.args.get(k), str) and action.args[k]
               for k in ("field", "revision_id", "current_value", "previous_value")):
        raise ValueError("Exact rollback arguments required")
    return f'{action.target}:{action.args["field"]}'


def _revision(action: RemediationAction) -> str:
    # Expected fixture receipt identity, not a real Kubernetes revision.
    return "fixture-effect:" + compute_args_digest(action)


def _before(action: RemediationAction) -> bytes:
    return json.dumps({
        "scope": _scope(action), "revision": action.args["revision_id"],
        "value": action.args["current_value"], "digest": compute_args_digest(action),
    }, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def create_checkpoint_on(conn: Connection, action: RemediationAction) -> str:
    """Called in the approved enqueue transaction, before any external effect."""
    identifier = checkpoint_id(action)
    digest = compute_args_digest(action)
    scope = _scope(action)
    cipher = PayloadCipher.from_env()
    envelope = cipher.encrypt(_before(action), associated_data("checkpoint", identifier,
                                                               "before", 1))
    conn.execute(text("""
        INSERT INTO checkpoints (id,action_id,target_id,previous_revision,
            expected_after_revision,before_cipher,before_nonce,key_id,diff_digest,expires_at)
        VALUES (:id,:action,:scope,:revision,:after,:cipher,:nonce,:key,:digest,:expires)
    """), {"id": identifier, "action": action.action_id, "scope": scope,
           "revision": action.args["revision_id"], "after": _revision(action),
           "cipher": envelope.ciphertext, "nonce": envelope.nonce, "key": envelope.key_id,
           "digest": digest, "expires": datetime.now(UTC) + timedelta(minutes=15)})
    conn.execute(text("""
        INSERT INTO progress_steps (id,checkpoint_id,step_number,scope,args_digest,
                                    status,hold_seconds)
        VALUES (:step,:id,:number,:scope,:digest,'PENDING',120)
    """), {"step": identifier + "-" + str(_step(action)), "id": identifier,
           "number": _step(action), "scope": scope, "digest": digest})
    return identifier


def validate_checkpoint_on(
    conn: Connection, action: RemediationAction, identifier: str, *, reconciled: bool,
) -> None:
    """Verify exact scope/digest and authenticated before-image before new dispatch."""
    row = conn.execute(text("""
        SELECT c.*,s.status,s.scope,s.args_digest
        FROM checkpoints c JOIN progress_steps s ON s.checkpoint_id=c.id
        WHERE c.id=:id AND c.action_id=:action AND s.step_number=:number FOR UPDATE OF c,s
    """), {"id": identifier, "action": action.action_id,
           "number": _step(action)}).mappings().one_or_none()
    digest = compute_args_digest(action)
    if (row is None or identifier != checkpoint_id(action)
            or row["status"] != "PENDING" or row["target_id"] != _scope(action)
            or row["scope"] != _scope(action) or row["diff_digest"] != digest
            or row["args_digest"] != digest
            or row["previous_revision"] != action.args["revision_id"]
            or row["expected_after_revision"] != _revision(action)):
        raise ValueError("Checkpoint scope or digest mismatch")
    # An existing effect must be reconciled, even after checkpoint expiry/key rotation.
    if reconciled:
        return
    if row["expires_at"] <= datetime.now(UTC):
        raise ValueError("Checkpoint expired")
    try:
        plaintext = PayloadCipher.from_env().decrypt(
            EncryptedPayload(
                bytes(row["before_cipher"]), bytes(row["before_nonce"]), row["key_id"],
            ),
            associated_data("checkpoint", identifier, "before", 1),
        )
    except InvalidTag as exc:
        raise ValueError("Checkpoint authentication failed") from exc
    if plaintext != _before(action):
        raise ValueError("Checkpoint before-image mismatch")


def mark_applied_on(
    conn: Connection, action: RemediationAction, identifier: str, receipt: dict[str, Any],
) -> None:
    if (receipt.get("digest") != compute_args_digest(action)
            or receipt.get("target") != _scope(action)
            or receipt.get("before") != action.args["current_value"]
            or receipt.get("after") != action.args["previous_value"]):
        raise ValueError("Receipt differs from exact checkpointed effect")
    # Store a receipt fingerprint, not sensitive before/after values.
    fingerprint = hashlib.sha256(json.dumps(
        receipt, sort_keys=True, separators=(",", ":"), allow_nan=False,
    ).encode()).hexdigest()
    count = conn.execute(text("""
        UPDATE progress_steps SET status='APPLIED',outcome=CAST(:outcome AS jsonb)
        WHERE checkpoint_id=:id AND status='PENDING'
    """), {"id": identifier, "outcome": json.dumps({"receipt_digest": fingerprint})}).rowcount
    if count != 1:
        raise ValueError("Checkpoint step not pending")


def mark_held_on(conn: Connection, identifier: str, *, reason: str) -> None:
    conn.execute(text("""
        UPDATE progress_steps SET status='HELD',outcome=CAST(:outcome AS jsonb)
        WHERE checkpoint_id=:id AND step_number=1 AND status='PENDING'
    """), {"id": identifier, "outcome": json.dumps({"reason": reason})})


def mark_verified_on(conn: Connection, action_id: str, *, verified: bool) -> str | None:
    row = conn.execute(text("""
        UPDATE progress_steps s SET status=:status
        FROM checkpoints c WHERE s.checkpoint_id=c.id AND c.action_id=:action
        AND s.status IN ('APPLIED','VERIFICATION_HELD','VERIFIED')
        RETURNING c.id
    """), {"action": action_id, "status": "VERIFIED" if verified else "VERIFICATION_HELD"
           }).scalar_one_or_none()
    return str(row) if row is not None else None
