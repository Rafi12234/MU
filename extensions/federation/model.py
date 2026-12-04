"""Validated FedAvg parameter protocol; no raw examples enter the coordinator."""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from typing import Any

TEAMS = ("payments", "ledger", "platform")
FEATURES = ("uo", "pending_overflow", "cx_overflow", "uh", "ut", "rl",
            "upstream_5xx", "p99_ratio", "retry_amplification", "db_saturation",
            "change_present", "missing_evidence")
CLASSES = ("pool_overflow", "retry_storm", "database_saturation", "timeout",
           "rate_limit", "rollout_failure", "other_or_unknown")
SCHEMA = hashlib.sha256(json.dumps([FEATURES, CLASSES]).encode()).hexdigest()


def canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


@dataclass(frozen=True, slots=True)
class Model:
    coef: tuple[tuple[float, ...], ...]
    intercept: tuple[float, ...]

    def validate(self) -> None:
        if len(self.coef) != len(CLASSES) or len(self.intercept) != len(CLASSES):
            raise ValueError("Invalid model class shape")
        if any(len(row) != len(FEATURES) for row in self.coef):
            raise ValueError("Invalid model feature shape")
        if any(type(x) not in (int, float) or not math.isfinite(x)
               for x in self.flat()):
            raise ValueError("Nonfinite or invalid model parameter")

    def flat(self) -> tuple[float, ...]:
        return tuple(x for row in self.coef for x in row) + self.intercept

    def digest(self) -> str:
        self.validate()
        return hashlib.sha256(canonical([SCHEMA, asdict(self)]).encode()).hexdigest()

    @classmethod
    def initial(cls) -> Model:
        return cls(tuple((0.0,) * len(FEATURES) for _ in CLASSES), (0.0,) * len(CLASSES))

    @classmethod
    def parse(cls, raw: dict[str, Any]) -> Model:
        if set(raw) != {"coef", "intercept"}:
            raise ValueError("Only parameter arrays allowed")
        model = cls(tuple(tuple(row) for row in raw["coef"]), tuple(raw["intercept"]))
        model.validate()
        return model


@dataclass(frozen=True, slots=True)
class Update:
    team: str
    round_number: int
    schema: str
    base_digest: str
    samples: int
    model: Model


def aggregate(base: Model, round_number: int, updates: tuple[Update, ...]) -> Model:
    """All three identities required; rejection returns no candidate model."""
    digest = base.digest()
    if type(round_number) is not int or not 1 <= round_number <= 100:
        raise ValueError("Invalid round")
    if len(updates) != len(TEAMS) or {u.team for u in updates} != set(TEAMS):
        raise ValueError("Missing, duplicate or unknown client")
    for update in updates:
        if (update.round_number != round_number or update.schema != SCHEMA
                or update.base_digest != digest or type(update.samples) is not int
                or not 1 <= update.samples <= 10000):
            raise ValueError("Invalid round, schema, base digest or sample count")
        update.model.validate()
        norm = math.dist(update.model.flat(), base.flat())
        if not math.isfinite(norm) or norm > 100:
            raise ValueError("Update norm exceeds bound")
    total = sum(update.samples for update in updates)
    coef = tuple(tuple(sum(u.samples * u.model.coef[i][j] for u in updates) / total
                       for j in range(len(FEATURES))) for i in range(len(CLASSES)))
    intercept = tuple(sum(u.samples * u.model.intercept[i] for u in updates) / total
                      for i in range(len(CLASSES)))
    result = Model(coef, intercept)
    result.validate()
    return result


def metrics(matrix: list[list[int]]) -> dict[str, float | int]:
    if len(matrix) != len(CLASSES) or any(len(row) != len(CLASSES) for row in matrix):
        raise ValueError("Invalid confusion matrix shape")
    if any(type(x) is not int or x < 0 for row in matrix for x in row):
        raise ValueError("Invalid confusion matrix count")
    n = sum(sum(row) for row in matrix)
    if not n:
        raise ValueError("Empty evaluation")
    f1 = []
    for i in range(len(CLASSES)):
        denom = sum(matrix[i]) + sum(row[i] for row in matrix)
        f1.append(2 * matrix[i][i] / denom if denom else 0.0)
    return {"samples": n, "accuracy": sum(matrix[i][i] for i in range(len(CLASSES))) / n,
            "macro_f1": sum(f1) / len(f1)}
