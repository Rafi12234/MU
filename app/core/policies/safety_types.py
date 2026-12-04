"""Shared types and Protocol for the SafetyChain (R4, §19)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from app.core.domain.enums import AutonomyLevel, ErrorCode
from app.core.domain.models import (
    ApprovalRecord,
    ConfigRevision,
    Incident,
    RemediationAction,
)


@dataclass(frozen=True, slots=True)
class ControllerState:
    """GitOps / sync controller state for a target object."""

    self_heal_enabled: bool = False
    controller_name: str = "argocd"
    sync_window_active: bool = False
    sync_window_reason: str = ""
    via_git_pr_saga: bool = False


@dataclass(frozen=True, slots=True)
class SafetyContext:
    """Inputs evaluated by every guard in the safety chain."""

    action: RemediationAction
    incident: Incident
    target_revision: ConfigRevision | None
    controller_state: ControllerState
    autonomy_level: AutonomyLevel
    approval: ApprovalRecord | None
    clock_now: datetime
    human_recency_minutes: int = 30
    emergency_pattern: str = r"^EMERGENCY-"
    max_auto_blast_radius_services: int = 1
    kill_switch_active: bool = False
    plan_id: str | None = None


@dataclass(frozen=True, slots=True)
class GuardDecision:
    """Single guard evaluation result with named reason and evidence."""

    guard_name: str
    passed: bool
    code: ErrorCode | None = None
    message: str = ""
    detail: str = ""
    evidence: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class SafetyVerdict:
    """Aggregated outcome of the full safety chain."""

    allowed: bool
    decisions: tuple[GuardDecision, ...]
    blocking_guard: GuardDecision | None = None
    route_to_git_saga: bool = False


def compute_args_digest(action: RemediationAction) -> str:
    """Deterministic SHA-256 digest of action target and exact arguments."""
    canonical = json.dumps(
        {
            "action": action.action,
            "action_id": action.action_id,
            "target": action.target,
            "args": action.args,
            "precondition_version": action.precondition_version,
        },
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class SafetyGuard(Protocol):
    """Protocol for an independent link in the SafetyChain."""

    name: str

    def check(self, ctx: SafetyContext) -> GuardDecision: ...
