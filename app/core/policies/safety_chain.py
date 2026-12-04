"""Composable Chain of Responsibility safety gate (R4, §19, zero external imports)."""

from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import timedelta

from app.core.domain.enums import (
    ApprovalDecision,
    AutonomyLevel,
    ErrorCode,
    IdempotencyClass,
    LadderLevel,
    Reversibility,
    Role,
)
from app.core.policies.safety_types import (
    ControllerState,
    GuardDecision,
    SafetyContext,
    SafetyGuard,
    SafetyVerdict,
    compute_args_digest,
)

__all__ = [
    "DEFAULT_GUARDS",
    "ApprovalGuard",
    "AutonomyLevelGuard",
    "BlastRadiusGuard",
    "ControllerState",
    "EmergencyGuard",
    "GuardDecision",
    "HumanRecencyGuard",
    "IdempotencyGuard",
    "SafetyChain",
    "SafetyContext",
    "SafetyGuard",
    "SafetyVerdict",
    "SelfHealOwnershipGuard",
    "SyncWindowGuard",
    "compute_args_digest",
]


class HumanRecencyGuard:
    """Blocks auto-revert if a human changed the target within <=30 minutes (Case F)."""

    name = "human_recency"

    def check(self, ctx: SafetyContext) -> GuardDecision:
        rev = ctx.target_revision
        if rev is None or rev.service_account is not None:
            return GuardDecision(guard_name=self.name, passed=True)
        age = ctx.clock_now - rev.committed_at
        if age <= timedelta(minutes=ctx.human_recency_minutes):
            age_min = max(0, int(age.total_seconds() // 60))
            return GuardDecision(
                guard_name=self.name,
                passed=False,
                code=ErrorCode.RECENT_HUMAN_CHANGE,
                message=f"Target {ctx.action.target} changed by human within recency window",
                detail=(
                    f"Human {rev.author} modified {rev.object_kind}/{rev.object_name} "
                    f"{age_min}m ago (limit {ctx.human_recency_minutes}m); "
                    f"incident left in {ctx.incident.status.value} for human review."
                ),
                evidence=(rev.revision_id, rev.author),
            )
        return GuardDecision(guard_name=self.name, passed=True)


class EmergencyGuard:
    """Blocks auto-revert on declared emergency changes (NOT bare word 'hotfix')."""

    name = "emergency"

    def check(self, ctx: SafetyContext) -> GuardDecision:
        rev = ctx.target_revision
        if rev is None:
            return GuardDecision(guard_name=self.name, passed=True)
        pattern_match = bool(
            rev.emergency_id and re.match(ctx.emergency_pattern, rev.emergency_id)
        )
        if rev.is_emergency or pattern_match:
            return GuardDecision(
                guard_name=self.name,
                passed=False,
                code=ErrorCode.RECENT_HUMAN_CHANGE,
                message=f"Declared emergency change on {ctx.action.target} cannot auto-revert",
                detail=(
                    f"Revision {rev.revision_id} is a declared emergency "
                    f"(emergency_id={rev.emergency_id}); human review required."
                ),
                evidence=(rev.revision_id, rev.emergency_id or "declared"),
            )
        return GuardDecision(guard_name=self.name, passed=True)


class SelfHealOwnershipGuard:
    """Refuses direct out-of-band writes when GitOps self-heal owns the target (Case G)."""

    name = "self_heal_ownership"

    def check(self, ctx: SafetyContext) -> GuardDecision:
        ctrl = ctx.controller_state
        rev_managed = ctx.target_revision.self_heal_managed if ctx.target_revision else False
        if (ctrl.self_heal_enabled or rev_managed) and not ctrl.via_git_pr_saga:
            return GuardDecision(
                guard_name=self.name,
                passed=False,
                code=ErrorCode.SELF_HEAL_CONFLICT,
                message=f"Self-healing controller {ctrl.controller_name} owns {ctx.action.target}",
                detail=(
                    f"Direct out-of-band write to {ctx.action.target} would be reverted by "
                    f"{ctrl.controller_name}; route remediation through Git PR Saga."
                ),
                evidence=(ctrl.controller_name, ctx.action.target),
            )
        return GuardDecision(guard_name=self.name, passed=True)


class SyncWindowGuard:
    """Holds mutable writes during an active deployment/freeze sync window."""

    name = "sync_window"

    def check(self, ctx: SafetyContext) -> GuardDecision:
        if ctx.controller_state.sync_window_active:
            return GuardDecision(
                guard_name=self.name,
                passed=False,
                code=ErrorCode.INVALID_STATE_TRANSITION,
                message=f"Active sync window blocks mutation on {ctx.action.target}",
                detail=ctx.controller_state.sync_window_reason or "Sync window active; hold plan.",
                evidence=(ctx.controller_state.controller_name, "sync_window_active"),
            )
        return GuardDecision(guard_name=self.name, passed=True)


class IdempotencyGuard:
    """Holds non-idempotent or irreversible actions when no human approval is attached."""

    name = "idempotency"

    def check(self, ctx: SafetyContext) -> GuardDecision:
        if (
            ctx.action.idempotency_class
            in (IdempotencyClass.NON_IDEMPOTENT, IdempotencyClass.IRREVERSIBLE)
            and ctx.approval is None
        ):
            return GuardDecision(
                guard_name=self.name,
                passed=False,
                code=ErrorCode.APPROVAL_REQUIRED,
                message=f"Action {ctx.action.action} is {ctx.action.idempotency_class.value}",
                detail="Platform engineer must approve non-idempotent/irreversible action.",
                evidence=(ctx.action.action_id, ctx.action.idempotency_class.value),
            )
        return GuardDecision(guard_name=self.name, passed=True)


class BlastRadiusGuard:
    """Holds multi-service blast-radius actions when no human approval is attached."""

    name = "blast_radius"

    def check(self, ctx: SafetyContext) -> GuardDecision:
        if (
            len(ctx.action.blast_radius_services) > ctx.max_auto_blast_radius_services
            and ctx.approval is None
        ):
            return GuardDecision(
                guard_name=self.name,
                passed=False,
                code=ErrorCode.APPROVAL_REQUIRED,
                message="Blast radius exceeds auto-execution threshold",
                detail=(
                    f"Action affects {len(ctx.action.blast_radius_services)} services "
                    f"(max auto={ctx.max_auto_blast_radius_services}); approval required."
                ),
                evidence=ctx.action.blast_radius_services,
            )
        return GuardDecision(guard_name=self.name, passed=True)


class AutonomyLevelGuard:
    """Enforces L0-L3 autonomy boundaries (PS §20)."""

    name = "autonomy_level"

    _L3_SAFE_LEVELS = frozenset(
        {
            LadderLevel.RETRY_WITH_BACKOFF,
            LadderLevel.REFRESH,
            LadderLevel.CIRCUIT_BREAK,
        }
    )

    def check(self, ctx: SafetyContext) -> GuardDecision:
        if (
            ctx.kill_switch_active
            or ctx.autonomy_level == AutonomyLevel.L0
            or ctx.incident.autonomy_level == AutonomyLevel.L0
        ):
            return GuardDecision(
                guard_name=self.name,
                passed=False,
                code=ErrorCode.APPROVAL_REQUIRED,
                message="Autonomy level L0 is observe-only",
                detail="Raise autonomy or execute manually with platform_engineer approval.",
                evidence=("L0", ctx.action.action_id),
            )
        if (
            ctx.autonomy_level == AutonomyLevel.L3
            and ctx.action.ladder_level in self._L3_SAFE_LEVELS
            and ctx.incident.autonomy_level == AutonomyLevel.L3
            and ctx.action.idempotency_class == IdempotencyClass.IDEMPOTENT
            and ctx.action.reversibility == Reversibility.REVERSIBLE
            and not ctx.controller_state.via_git_pr_saga
            and not ctx.action.args.get("ai_synthesized", False)
        ):
            return GuardDecision(guard_name=self.name, passed=True)
        if ctx.approval is None:
            return GuardDecision(
                guard_name=self.name,
                passed=False,
                code=ErrorCode.APPROVAL_REQUIRED,
                message=f"Autonomy {ctx.autonomy_level.value} requires human approval",
                detail="Platform engineer must approve exact arguments before execution.",
                evidence=(ctx.autonomy_level.value, ctx.action.ladder_level.value),
            )
        return GuardDecision(guard_name=self.name, passed=True)


class ApprovalGuard:
    """Verifies exact approved args digest when an ApprovalRecord is provided."""

    name = "approval"

    def check(self, ctx: SafetyContext) -> GuardDecision:
        if ctx.approval is None:
            return GuardDecision(guard_name=self.name, passed=True)
        if (
            ctx.approval.role != Role.PLATFORM_ENGINEER
            or ctx.approval.action_id != ctx.action.action_id
            or (ctx.plan_id is not None and ctx.approval.plan_id != ctx.plan_id)
            or ctx.approval.decided_at > ctx.clock_now
        ):
            return GuardDecision(
                guard_name=self.name,
                passed=False,
                code=ErrorCode.APPROVAL_REQUIRED,
                message="Approval authority or scope mismatch",
                detail="Require current platform-engineer approval bound to this exact action.",
                evidence=(ctx.approval.approval_id,),
            )
        if ctx.approval.decision != ApprovalDecision.APPROVED:
            return GuardDecision(
                guard_name=self.name,
                passed=False,
                code=ErrorCode.APPROVAL_REQUIRED,
                message=f"Approval decision is {ctx.approval.decision.value}, not approved",
                detail="Platform engineer approval is required before execution.",
                evidence=(ctx.approval.approval_id, ctx.approval.decision.value),
            )
        expected_digest = compute_args_digest(ctx.action)
        if ctx.approval.args_digest != expected_digest:
            return GuardDecision(
                guard_name=self.name,
                passed=False,
                code=ErrorCode.APPROVAL_REQUIRED,
                message="Approved args digest mismatch; reapproval required",
                detail=(
                    f"Action args digest {expected_digest[:12]} does not match "
                    f"approved digest {ctx.approval.args_digest[:12]}."
                ),
                evidence=(ctx.approval.approval_id, expected_digest),
            )
        return GuardDecision(guard_name=self.name, passed=True)


DEFAULT_GUARDS: tuple[SafetyGuard, ...] = (
    HumanRecencyGuard(),
    EmergencyGuard(),
    SelfHealOwnershipGuard(),
    SyncWindowGuard(),
    IdempotencyGuard(),
    BlastRadiusGuard(),
    AutonomyLevelGuard(),
    ApprovalGuard(),
)


class SafetyChain:
    """Executes ordered SafetyGuard handlers and stops at the first refusal."""

    def __init__(self, guards: Sequence[SafetyGuard] = DEFAULT_GUARDS) -> None:
        self._guards = tuple(guards)

    def evaluate(self, ctx: SafetyContext) -> SafetyVerdict:
        """Run all guards in order and return a SafetyVerdict."""
        decisions: list[GuardDecision] = []
        for guard in self._guards:
            decision = guard.check(ctx)
            decisions.append(decision)
            if not decision.passed:
                return SafetyVerdict(
                    allowed=False,
                    decisions=tuple(decisions),
                    blocking_guard=decision,
                    route_to_git_saga=(decision.code == ErrorCode.SELF_HEAL_CONFLICT),
                )
        return SafetyVerdict(allowed=True, decisions=tuple(decisions))
