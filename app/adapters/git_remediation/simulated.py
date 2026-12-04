"""Durable, explicitly seeded fixture-only configuration simulator."""
from __future__ import annotations

import fcntl
import json
import os
import tempfile
from pathlib import Path
from typing import Any

from app.core.domain.models import RemediationAction
from app.core.policies.safety_types import compute_args_digest


class SimulatedCluster:
    """No real Kubernetes/GitOps writes. Atomic state and operation receipts."""

    def __init__(self, path: Path) -> None:
        self.path = path
        if not path.is_file():
            raise ValueError("Seed an isolated simulated cluster before enabling execution")

    @classmethod
    def create(cls, path: Path, fields: dict[str, str], *,
               revisions: dict[str, str] | None = None) -> SimulatedCluster:
        if revisions is not None and set(revisions) != set(fields):
            raise ValueError("Fixture revisions must cover exactly the seeded fields")
        with path.open("x", encoding="utf-8") as handle:
            json.dump({"mode": "fixture", "fields": fields, "operations": {},
                       "revisions": revisions or {}}, handle)
        return cls(path)

    def _load(self) -> dict[str, Any]:
        data = json.loads(self.path.read_text(encoding="utf-8"))
        if (
            not isinstance(data, dict)
            or data.get("mode") != "fixture"
            or not isinstance(data.get("fields"), dict)
            or not isinstance(data.get("operations"), dict)
            or not isinstance(data.get("revisions", {}), dict)
        ):
            raise ValueError("Only fixture simulator supported")
        return dict(data)

    def _key(self, action: RemediationAction) -> str:
        if action.action != "roll_back" or not action.idempotency_key:
            raise ValueError("No supported simulated effect for this action")
        return f'{action.target}:{action.args["field"]}'

    def dry_run(self, action: RemediationAction) -> None:
        key = self._key(action)
        with self.path.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            data = self._load()
            if data["fields"].get(key) != action.args["current_value"]:
                raise ValueError("Simulated target missing or current value changed")

    def _check_effect(self, data: dict[str, Any], action: RemediationAction) -> None:
        key = self._key(action)
        if data["fields"].get(key) != action.args["previous_value"]:
            raise ValueError("Fixture value changed after effect")
        if action.args.get("progressive_step") is not None:
            expected = "fixture-effect:" + compute_args_digest(action)
            if data.get("revisions", {}).get(key) != expected:
                raise ValueError("Fixture revision changed after effect")

    def verify_effect(self, action: RemediationAction) -> None:
        with self.path.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self._check_effect(self._load(), action)

    def execute(self, action: RemediationAction) -> dict[str, Any]:
        if action.args.get("progressive_step") is not None:
            raise ValueError("Use the versioned progressive executor")
        return self._execute(action, ())

    def execute_progressive(
        self, action: RemediationAction, previous: tuple[RemediationAction, ...],
    ) -> dict[str, Any]:
        step = action.args.get("progressive_step")
        if type(step) is not int or step != len(previous) + 1:
            raise ValueError("Missing progressive preconditions")
        return self._execute(action, previous)

    def _execute(
        self, action: RemediationAction, previous: tuple[RemediationAction, ...],
    ) -> dict[str, Any]:
        key = self._key(action)
        idem = action.idempotency_key
        digest = compute_args_digest(action)
        with self.path.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            data = self._load()
            if idem in data["operations"]:
                existing = data["operations"][idem]
                if existing["digest"] != digest:
                    raise ValueError("Conflicting simulator idempotency key")
                return dict(existing)
            if data["fields"].get(key) != action.args["current_value"]:
                raise ValueError("Simulated target missing or current value changed")
            if action.args.get("progressive_step") is not None:
                # One atomic file lock covers every prior scope and the new mutation.
                for prior in previous:
                    self._check_effect(data, prior)
                if data.get("revisions", {}).get(key) != action.args["revision_id"]:
                    raise ValueError("Fixture precondition revision changed")
                data["revisions"][key] = "fixture-effect:" + digest
            data["fields"][key] = action.args["previous_value"]
            receipt = {
                "mode": "simulated", "digest": digest, "target": key,
                "before": action.args["current_value"], "after": action.args["previous_value"],
                "cause_removed": None, "symptom_resolved": None,
            }
            data["operations"][idem] = receipt
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.path.parent, delete=False,
            ) as handle:
                json.dump(data, handle, allow_nan=False)
                handle.flush()
                os.fsync(handle.fileno())
                temp = handle.name
            os.replace(temp, self.path)
            return receipt

    def reconcile(self, action: RemediationAction) -> dict[str, Any] | None:
        with self.path.with_suffix(".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            receipt = self._load()["operations"].get(action.idempotency_key)
            if receipt is None:
                return None
            if receipt["digest"] != compute_args_digest(action):
                raise ValueError("Conflicting simulator receipt")
            return dict(receipt)
