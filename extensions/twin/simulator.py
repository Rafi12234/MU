"""Offline, bounded queue model; no access to live configuration or write adapters."""
from __future__ import annotations

import hashlib
import json
import math
import random
from collections.abc import Generator
from dataclasses import asdict, dataclass, replace
from importlib import import_module
from typing import Any, Literal


@dataclass(frozen=True, slots=True)
class Snapshot:
    snapshot_id: str
    target_revision: str
    target: str
    arrival_rate: float
    connections: int
    pending_limit: int
    downstream_capacity: int
    mean_service_seconds: float
    timeout_seconds: float
    retry_limit: int = 0
    backoff_seconds: float = 0.1
    horizon_seconds: int = 60
    seeds: tuple[int, ...] = (11, 23, 37)
    assumptions: tuple[str, ...] = ()

    def validate(self) -> None:
        if not all((self.snapshot_id.strip(), self.target_revision.strip(), self.target.strip())):
            raise ValueError("Exact snapshot, target and revision required")
        for value, maximum in ((self.connections, 1000), (self.pending_limit, 10000),
                               (self.downstream_capacity, 1000), (self.retry_limit, 3),
                               (self.horizon_seconds, 120)):
            if type(value) is not int or not 0 <= value <= maximum:
                raise ValueError("Integer model bound exceeded")
        if min(self.connections, self.downstream_capacity, self.horizon_seconds) < 1:
            raise ValueError("Positive capacity and horizon required")
        for numeric, maximum in ((self.arrival_rate, 200), (self.mean_service_seconds, 30),
                                 (self.timeout_seconds, 30), (self.backoff_seconds, 30)):
            if type(numeric) not in (int, float) or not math.isfinite(numeric):
                raise ValueError("Finite numeric model inputs required")
            if not 0 < numeric <= maximum:
                raise ValueError("Numeric model bound exceeded")
        if not 1 <= len(self.seeds) <= 5 or len(set(self.seeds)) != len(self.seeds):
            raise ValueError("One to five distinct seeds required")
        if any(type(seed) is not int for seed in self.seeds):
            raise ValueError("Integer seeds required")

    def digest(self) -> str:
        self.validate()
        raw = json.dumps(asdict(self), sort_keys=True, separators=(",", ":"), allow_nan=False)
        return hashlib.sha256(raw.encode()).hexdigest()


Knob = Literal["connections", "pending_limit", "downstream_capacity", "retry_limit",
               "timeout_seconds", "backoff_seconds"]


@dataclass(frozen=True, slots=True)
class Candidate:
    snapshot_digest: str
    target_revision: str
    target: str
    knob: Knob
    value: int | float

    def apply(self, snapshot: Snapshot) -> Snapshot:
        if (self.snapshot_digest, self.target_revision, self.target) != (
            snapshot.digest(), snapshot.target_revision, snapshot.target
        ):
            raise ValueError("Candidate does not bind to current snapshot")
        if self.knob not in ("connections", "pending_limit", "downstream_capacity",
                             "retry_limit", "timeout_seconds", "backoff_seconds"):
            raise ValueError("Unsupported knob")
        if self.value == getattr(snapshot, self.knob):
            raise ValueError("Candidate must change a modeled value")
        value = self.value
        if self.knob in ("connections", "pending_limit", "downstream_capacity", "retry_limit"):
            if type(value) is not int:
                raise ValueError("Integer knob requires an integer")
            if self.knob == "connections":
                updated = replace(snapshot, connections=value)
            elif self.knob == "pending_limit":
                updated = replace(snapshot, pending_limit=value)
            elif self.knob == "downstream_capacity":
                updated = replace(snapshot, downstream_capacity=value)
            else:
                updated = replace(snapshot, retry_limit=value)
        elif self.knob == "timeout_seconds":
            updated = replace(snapshot, timeout_seconds=value)
        else:
            updated = replace(snapshot, backoff_seconds=value)
        updated.validate()
        return updated

    def digest(self) -> str:
        raw = json.dumps(asdict(self), sort_keys=True, separators=(",", ":"), allow_nan=False)
        return hashlib.sha256(raw.encode()).hexdigest()


@dataclass(frozen=True, slots=True)
class Metrics:
    requests: int
    failed: int
    attempts: int
    pending_overflows: int
    p95_seconds: float
    p99_seconds: float
    max_pending: int
    peak_downstream_utilization: float

    @property
    def error_rate(self) -> float:
        return self.failed / self.requests if self.requests else 1.0

    @property
    def retry_amplification(self) -> float:
        return self.attempts / self.requests if self.requests else 0.0


@dataclass(frozen=True, slots=True)
class TwinReport:
    baseline_digest: str
    candidate_digest: str
    proposal_digest: str
    baseline: tuple[Metrics, ...]
    candidate: tuple[Metrics, ...]
    seeds: tuple[int, ...]
    horizon_seconds: int
    assumptions: tuple[str, ...]
    verdict: Literal["PASS", "RISK", "INCONCLUSIVE"]
    reason: str
    limits: tuple[float, float, float]


def _percentile(samples: list[float], p: float) -> float:
    return sorted(samples)[math.ceil(len(samples) * p) - 1] if samples else 0.0


def _simulate(s: Snapshot, seed: int) -> Metrics:
    # Optional dependency is loaded only for an explicit offline simulation.
    simpy = import_module("simpy")
    env = simpy.Environment()
    pool = simpy.Resource(env, capacity=s.connections)
    downstream = simpy.Resource(env, capacity=s.downstream_capacity)
    arrivals = random.Random(seed)
    latencies: list[float] = []
    count = failed = attempts = overflows = max_pending = 0
    peak = 0.0

    def request(index: int) -> Generator[Any, Any, None]:
        nonlocal failed, attempts, overflows, max_pending, peak
        started = float(env.now)
        rng = random.Random(f"{seed}:{index}")
        for attempt in range(s.retry_limit + 1):
            attempts += 1
            duration = rng.expovariate(1 / s.mean_service_seconds)
            deadline = float(env.now) + s.timeout_seconds
            if pool.count >= s.connections and len(pool.queue) >= s.pending_limit:
                overflows += 1
            else:
                with pool.request() as conn:
                    max_pending = max(max_pending, len(pool.queue))
                    yield conn | env.timeout(s.timeout_seconds)
                    if conn.triggered and env.now < deadline:
                        with downstream.request() as db:
                            yield db | env.timeout(max(0, deadline - env.now))
                            if db.triggered and env.now < deadline:
                                peak = max(peak, downstream.count / s.downstream_capacity)
                                remaining = deadline - env.now
                                yield env.timeout(min(duration, remaining))
                                if duration < remaining:
                                    latencies.append(float(env.now) - started)
                                    return
            if attempt < s.retry_limit:
                yield env.timeout(s.backoff_seconds)
        failed += 1
        latencies.append(float(env.now) - started)

    def generate() -> Generator[Any, Any, None]:
        nonlocal count
        while True:
            delay = arrivals.expovariate(s.arrival_rate)
            if env.now + delay >= s.horizon_seconds:
                return
            yield env.timeout(delay)
            if count >= 30000:
                raise ValueError("Simulation request budget exceeded")
            count += 1
            env.process(request(count))

    env.process(generate())
    env.run()
    return Metrics(count, failed, attempts, overflows, _percentile(latencies, 0.95),
                   _percentile(latencies, 0.99), max_pending, peak)


def compare(snapshot: Snapshot, candidate: Candidate, *, enabled: bool = False,
            max_error_rate: float = 0.01, max_p99_seconds: float = 2.0,
            error_tolerance: float = 0.001) -> TwinReport:
    """Same arrivals and request-specific random seeds; prediction never authorizes writes."""
    if not enabled:
        raise ValueError("Twin disabled")
    trial = candidate.apply(snapshot)
    for limit in (max_error_rate, max_p99_seconds, error_tolerance):
        if not math.isfinite(limit) or limit < 0:
            raise ValueError("Invalid comparison limit")
    if max_error_rate > 1 or error_tolerance > 1 or max_p99_seconds <= 0:
        raise ValueError("Invalid comparison threshold")
    baseline = tuple(_simulate(snapshot, seed) for seed in snapshot.seeds)
    proposed = tuple(_simulate(trial, seed) for seed in snapshot.seeds)
    verdict: Literal["PASS", "RISK", "INCONCLUSIVE"]
    if snapshot.assumptions or any(m.requests < 10 for m in baseline + proposed):
        verdict, reason = "INCONCLUSIVE", "Unverified assumptions or insufficient simulated load"
    elif any(b.requests != c.requests or c.error_rate > max_error_rate
             or c.error_rate > b.error_rate + error_tolerance or c.p99_seconds > max_p99_seconds
             or (c.peak_downstream_utilization >= 1 and b.peak_downstream_utilization < 1)
             for b, c in zip(baseline, proposed, strict=True)):
        verdict, reason = "RISK", "Candidate exceeded a configured comparison threshold"
    else:
        verdict, reason = "PASS", "Simulated limits satisfied; actual verification still required"
    return TwinReport(snapshot.digest(), trial.digest(), candidate.digest(), baseline, proposed,
                      snapshot.seeds, snapshot.horizon_seconds, snapshot.assumptions, verdict,
                      reason, (max_error_rate, max_p99_seconds, error_tolerance))
