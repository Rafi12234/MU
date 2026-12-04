"""Offline immutable candidate artifacts; no automatic promotion or agent activation."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Literal

Kind = Literal["rl", "federation"]


def encoded(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def save_candidate(directory: Path, kind: Kind, parameters: object,
                   report: dict[str, Any]) -> str:
    if kind not in {"rl", "federation"} or report.get("synthetic_only") is not True:
        raise ValueError("Only synthetic offline candidates are supported")
    if report.get("promoted") is not False:
        raise ValueError("Candidate must not be promoted")
    body = encoded({"schema": "b16-v1", "kind": kind, "parameters": parameters,
                    "evaluation": report})
    digest = hashlib.sha256(body).hexdigest()
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (digest + ".json")
    try:
        with path.open("xb") as handle:
            handle.write(body)
    except FileExistsError:
        if path.read_bytes() != body:
            raise ValueError("Existing candidate digest mismatch") from None
    return digest


def read_candidate(directory: Path, digest: str) -> dict[str, Any]:
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        raise ValueError("Invalid artifact digest")
    path = directory / (digest + ".json")
    if path.stat().st_size > 1000000:
        raise ValueError("Artifact too large")
    body = path.read_bytes()
    if hashlib.sha256(body).hexdigest() != digest:
        raise ValueError("Artifact digest mismatch")
    value = json.loads(body)
    if not isinstance(value, dict) or value.get("schema") != "b16-v1":
        raise ValueError("Invalid artifact schema")
    return dict(value)
