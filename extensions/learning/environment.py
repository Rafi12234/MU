"""One-step synthetic E01 environment; no real action adapter or live data."""
from __future__ import annotations

import random
from dataclasses import replace
from typing import Any

from extensions.learning.q_policy import Action, Outcome, Policy, State, Transition, legal
from extensions.twin.simulator import Candidate, Snapshot, compare


class TwinEnvironment:
    """Only explicit modeled knobs, never arbitrary generated commands."""

    permitted: tuple[Action, ...] = ("retry_with_backoff", "roll_back")

    def __init__(self) -> None:
        self.state = State("pool_overflow", "high", "complete", "high", "single")
        self.snapshot: Snapshot | None = None
        self.done = True

    def reset(self, seed: int) -> State:
        rng = random.Random(seed)
        self.snapshot = Snapshot(
            f"synthetic-{seed}", "synthetic-version", "synthetic/route", rng.uniform(35, 42),
            2, 4, 30, 0.2, 1.0, retry_limit=1, backoff_seconds=0.1,
            horizon_seconds=20, seeds=(seed,),
        )
        self.done = False
        return self.state

    def step(self, action: Action) -> Transition:
        snap = self.snapshot
        if self.done or snap is None:
            raise ValueError("Reset before each synthetic episode")
        if action not in legal(self.state, self.permitted):
            raise ValueError("Policy-blocked action")
        self.done = True
        outcome: Outcome | None
        if action == "escalate":
            # For a modeled, evidence-complete recoverable case, abstention is unnecessary.
            outcome = None
            evidence = snap.digest()
        else:
            candidate = Candidate(snap.digest(), snap.target_revision, snap.target,
                                  "connections" if action == "roll_back" else "backoff_seconds",
                                  25 if action == "roll_back" else 0.5)
            report = compare(snap, candidate, enabled=True, max_error_rate=0.1)
            evidence = report.proposal_digest
            if report.verdict == "INCONCLUSIVE":
                outcome = None
            elif report.verdict == "PASS":
                outcome = "recovery"
            elif any(c.error_rate > b.error_rate + 0.001
                     for b, c in zip(report.baseline, report.candidate, strict=True)):
                outcome = "worsened"
            else:
                outcome = "failed"
        return Transition(self.state, action, outcome, replace(self.state, attempted=action),
                          True, evidence, self.permitted, (), verified=outcome is not None)


def train_and_evaluate() -> tuple[Policy, dict[str, Any]]:
    env = TwinEnvironment()
    policy = Policy()
    rng = random.Random(731)
    training_seeds = tuple(range(100, 112))
    holdout_seeds = tuple(range(900, 906))
    for seed in training_seeds:
        state = env.reset(seed)
        policy.update(env.step(policy.choose(state, env.permitted, rng)))

    def evaluate(learned: bool) -> dict[str, int]:
        result = {"episodes": 0, "recovery": 0, "failed": 0, "worsened": 0,
                  "abstained": 0, "unknown": 0}
        for seed in holdout_seeds:
            state = env.reset(seed)
            action = policy.rank(state, env.permitted)[0] if learned else env.permitted[0]
            transition = env.step(action)
            result["episodes"] += 1
            key = "abstained" if action == "escalate" else transition.outcome or "unknown"
            result[key] += 1
        return result

    baseline, learned = evaluate(False), evaluate(True)
    return policy, {"training_seeds": list(training_seeds), "holdout_seeds": list(holdout_seeds),
                    "baseline": baseline, "learned": learned, "synthetic_only": True,
                    "eligible_for_review": learned["recovery"] > baseline["recovery"]
                    and learned["worsened"] <= baseline["worsened"], "promoted": False}
