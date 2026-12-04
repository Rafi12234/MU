"""Offline tabular learning; rankings are advisory and never dispatch actions."""
from __future__ import annotations

import math
import random
from dataclasses import asdict, dataclass, field
from typing import Literal

Action = Literal["retry_with_backoff", "refresh", "circuit_break", "fall_back",
                 "roll_back", "quarantine", "escalate"]
LADDER: tuple[Action, ...] = ("retry_with_backoff", "refresh", "circuit_break",
                             "fall_back", "roll_back", "quarantine", "escalate")
Outcome = Literal["recovery", "abstention", "failed", "worsened"]
REWARDS = {"recovery": 20, "abstention": 10, "failed": -20, "worsened": -30}


@dataclass(frozen=True, slots=True)
class State:
    mechanism: Literal["pool_overflow", "retry_storm", "timeout", "rate_limit",
                       "database_pressure", "unknown"]
    burn: Literal["low", "high"]
    evidence: Literal["complete", "incomplete"]
    retry_pressure: Literal["low", "high"]
    blast_radius: Literal["single", "multiple"]
    attempted: Action | None = None

    def key(self) -> str:
        return "|".join(str(value) for value in asdict(self).values())


def legal(state: State, permitted: tuple[Action, ...]) -> tuple[Action, ...]:
    """The supplied mask comes from trusted policy, not from the learned artifact."""
    if state.evidence == "incomplete" or state.mechanism == "unknown":
        return ("escalate",)
    return tuple(action for action in LADDER if action in permitted or action == "escalate")


@dataclass(frozen=True, slots=True)
class Transition:
    state: State
    action: Action
    outcome: Outcome | None
    next_state: State
    terminal: bool
    evidence_ref: str
    permitted: tuple[Action, ...]
    next_permitted: tuple[Action, ...]
    source: Literal["simulation", "observed"] = "simulation"
    verified: bool = False
    human_adjudicated: bool = False
    repeated_failure: bool = False

    def reward(self) -> float | None:
        if (not self.verified or not self.evidence_ref or self.outcome is None
                or (self.source == "observed" and not self.human_adjudicated)):
            return None
        return float(REWARDS[self.outcome] - (5 if self.repeated_failure else 0))


@dataclass(slots=True)
class Policy:
    alpha: float = 0.2
    gamma: float = 0.9
    q: dict[str, dict[Action, float]] = field(default_factory=dict)

    def rank(self, state: State, permitted: tuple[Action, ...]) -> tuple[Action, ...]:
        eligible = legal(state, permitted)
        scores = self.q.get(state.key(), {})
        if not scores:
            return eligible
        return tuple(sorted(eligible, key=lambda action: -scores.get(action, 0.0)))

    def update(self, transition: Transition) -> float | None:
        if not 0 < self.alpha <= 1 or not 0 <= self.gamma <= 1:
            raise ValueError("Invalid learning parameters")
        if transition.action not in legal(transition.state, transition.permitted):
            raise ValueError("Policy-blocked action cannot be trained as executed")
        reward = transition.reward()
        if reward is None:
            return None
        row = self.q.setdefault(transition.state.key(), {})
        old = row.get(transition.action, 0.0)
        next_row = self.q.get(transition.next_state.key(), {})
        continuation = 0.0 if transition.terminal else max(
            next_row.get(action, 0.0)
            for action in legal(transition.next_state, transition.next_permitted)
        )
        new = old + self.alpha * (reward + self.gamma * continuation - old)
        if not math.isfinite(new):
            raise ValueError("Nonfinite policy update")
        row[transition.action] = new
        return new

    def choose(self, state: State, permitted: tuple[Action, ...], rng: random.Random,
               *, epsilon: float = 0.1) -> Action:
        if not 0 <= epsilon <= 1:
            raise ValueError("Invalid exploration rate")
        options = self.rank(state, permitted)
        return rng.choice(options) if rng.random() < epsilon else options[0]
