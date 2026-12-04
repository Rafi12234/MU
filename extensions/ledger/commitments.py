"""Salted commitments for audit integrity. Never send raw events or salts on-chain."""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Literal

HEX = re.compile(r"^[0-9a-f]{64}$")
Status = Literal["MATCH", "MISMATCH", "NOT_ANCHORED", "UNAVAILABLE"]


def normalize(value: Any, depth: int = 0) -> Any:
    if depth > 32:
        raise ValueError("Audit nesting too deep")
    if isinstance(value, datetime):
        if value.tzinfo is None:
            raise ValueError("Naive timestamp")
        return value.astimezone(UTC).isoformat(timespec="microseconds")
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Invalid decimal")
        return {"decimal": str(value)}
    if isinstance(value, float) and not math.isfinite(value):
        raise ValueError("Invalid float")
    if value is None or isinstance(value, str | int | float | bool):
        return value
    if isinstance(value, Mapping):
        if any(not isinstance(k, str) for k in value):
            raise ValueError("Non-string audit key")
        return {k: normalize(v, depth + 1) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [normalize(v, depth + 1) for v in value]
    raise ValueError("Unsupported audit field")


def digest(value: object) -> str:
    payload = json.dumps(normalize(value), sort_keys=True, ensure_ascii=False,
                         separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(payload).hexdigest()


EVENT_FIELDS = (
    "audit_seq", "id", "stream_id", "stream_seq", "entity_id", "event_type", "stage",
    "actor", "role", "timestamp", "note", "before_value", "after_value", "evidence_ids",
)


@dataclass(frozen=True, slots=True)
class Batch:
    batch_id: str
    first_seq: int
    last_seq: int
    previous_digest: str | None
    event_digests: tuple[str, ...]
    batch_digest: str

    def chain_arguments(self) -> tuple[bytes, bytes, int, int]:
        return bytes.fromhex(self.batch_id), bytes.fromhex(self.batch_digest), (
            self.first_seq
        ), self.last_seq


def build_batch(events: Sequence[Mapping[str, Any]], salt: bytes,
                previous_digest: str | None) -> Batch:
    """Commit all selected fields locally; only salted opaque digests leave this boundary."""
    if len(salt) != 32 or not 1 <= len(events) <= 100:
        raise ValueError("Invalid batch size or salt")
    first = events[0]["audit_seq"]
    if type(first) is not int or first < 1:
        raise ValueError("Invalid initial sequence")
    if (first == 1 and previous_digest is not None) or (
        first > 1 and (previous_digest is None or not HEX.fullmatch(previous_digest))
    ):
        raise ValueError("Invalid previous batch digest")
    hashes = []
    ids = set()
    for index, event in enumerate(events):
        if set(event) != set(EVENT_FIELDS) or event["audit_seq"] != first + index:
            raise ValueError("Missing fields or noncontiguous events")
        if event["id"] in ids:
            raise ValueError("Duplicate event identifier")
        ids.add(event["id"])
        hashes.append(digest(["event-v1", salt.hex(), dict(event)]))
    last = first + len(events) - 1
    batch_id = digest(["batch-id-v1", salt.hex(), first, last])
    value = digest(["audit-batch-v1", batch_id, first, last, previous_digest, hashes])
    return Batch(batch_id, first, last, previous_digest, tuple(hashes), value)


def verify_batch(batch: Batch, events: Sequence[Mapping[str, Any]], salt: bytes,
                 chain_record: tuple[bytes, int, int, bool] | None) -> Status:
    try:
        if build_batch(events, salt, batch.previous_digest) != batch:
            return "MISMATCH"
    except (ValueError, KeyError, TypeError):
        return "MISMATCH"
    if chain_record is None:
        return "UNAVAILABLE"
    if not chain_record[3]:
        return "NOT_ANCHORED"
    expected = (bytes.fromhex(batch.batch_digest), batch.first_seq, batch.last_seq, True)
    return "MATCH" if chain_record == expected else "MISMATCH"


def decision_commitment(record: Mapping[str, Any], salt: bytes, kind: int) -> str:
    if len(salt) != 32 or type(kind) is not int or not 1 <= kind <= 5:
        raise ValueError("Invalid decision kind or salt")
    return digest(["decision-v1", kind, salt.hex(), dict(record)])
