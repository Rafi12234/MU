"""Pure checkpoint eligibility checks. Persistence and execution are separate concerns."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal


@dataclass(frozen=True, slots=True)
class Checkpoint:
    checkpoint_id: str
    action_id: str
    target_id: str
    scope: str
    previous_revision: str
    expected_after_revision: str
    args_digest: str
    before_value_ref: str
    permitted_undo: bool
    expires_at: datetime


@dataclass(frozen=True, slots=True)
class Observation:
    current_revision: str
    effect_reconciled: bool
    sufficient_coverage: bool
    hold_complete: bool
    healthy: bool
    cause_removed: bool
    symptom_resolved: bool


def next_step(checkpoint: Checkpoint, observation: Observation, *, now: datetime,
              kill_switch: bool, next_scope: str, next_digest: str,
              approved_digest: str | None) -> Literal["RECONCILE", "HOLD", "EXPAND", "ESCALATE"]:
    """Do not expand without known effect, actual healthy hold and fresh exact approval."""
    if not observation.effect_reconciled:
        return "RECONCILE"
    if kill_switch or now >= checkpoint.expires_at:
        return "HOLD"
    if observation.current_revision != checkpoint.expected_after_revision:
        return "ESCALATE"
    if not (observation.sufficient_coverage and observation.hold_complete):
        return "HOLD"
    if not (observation.healthy and observation.cause_removed and observation.symptom_resolved):
        return "HOLD"
    if (not next_scope or next_scope == checkpoint.scope or not next_digest
            or next_digest == checkpoint.args_digest or approved_digest != next_digest):
        return "HOLD"
    return "EXPAND"


def compensation_allowed(checkpoint: Checkpoint, observation: Observation, *, now: datetime,
                         kill_switch: bool, previous_state_safe: bool, git_managed: bool,
                         authorized_undo: bool) -> bool:
    """Only advise undo for an exact reconciled revision; Git needs its own Saga."""
    return (checkpoint.permitted_undo and observation.effect_reconciled
            and observation.current_revision == checkpoint.expected_after_revision
            and now < checkpoint.expires_at and not kill_switch and previous_state_safe
            and not git_managed and authorized_undo)
