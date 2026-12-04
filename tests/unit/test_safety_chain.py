"""Unit tests for 8-link SafetyChain of Responsibility and RecoveryLadder."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.core.domain.enums import (
    ApprovalDecision,
    AutonomyLevel,
    ChangeSource,
    DecisionState,
    ErrorCode,
    IdempotencyClass,
    IncidentStatus,
    LadderLevel,
    Reversibility,
    Role,
    Severity,
)
from app.core.domain.models import (
    ApprovalRecord,
    Attribution,
    BlastRadius,
    ConfigRevision,
    Incident,
    RemediationAction,
)
from app.core.policies.safety_chain import (
    ControllerState,
    SafetyChain,
    SafetyContext,
    compute_args_digest,
)
from app.core.stages.decide import build_recovery_plan


def _make_incident() -> Incident:
    now = datetime(2026, 12, 3, 20, 0, tzinfo=UTC)
    return Incident(
        id="INC-F",
        service="ledger-service",
        summary="Connection pool reduced",
        severity=Severity.SEV_1,
        severity_reason="Tier 1",
        status=IncidentStatus.PLANNING,
        decision_state=DecisionState.CONFIRMED,
        autonomy_level=AutonomyLevel.L3,
        error_budget_consumed=Decimal("0.02"),
        error_budget_remaining=Decimal("0.98"),
        version=1,
        created_at=now,
        updated_at=now,
    )


def _make_action(
    *,
    ladder_level: LadderLevel = LadderLevel.ROLL_BACK,
    idem: IdempotencyClass = IdempotencyClass.NON_IDEMPOTENT,
    blast: tuple[str, ...] = ("ledger-service",),
) -> RemediationAction:
    return RemediationAction(
        action_id="ACT-1",
        ladder_level=ladder_level,
        action=ladder_level.value,
        target="DestinationRule/ledger-service",
        args={"maxConnections": 200},
        idempotency_class=idem,
        reversibility=(
            Reversibility.REVERSIBLE if idem == IdempotencyClass.IDEMPOTENT
            else Reversibility.PARTIALLY_REVERSIBLE
        ),
        blast_radius_services=blast,
    )


def test_case_f_recent_human_hotfix_without_emergency_is_refused() -> None:
    """Commit by human 22m ago with 'hotfix' (is_emergency=False) is held by human_recency."""
    now = datetime(2026, 12, 3, 20, 30, tzinfo=UTC)
    rev = ConfigRevision(
        revision_id="abc123",
        source=ChangeSource.GIT,
        object_kind="DestinationRule",
        object_name="ledger-service",
        field_path="maxConnections",
        previous_value="200",
        current_value="20",
        author="alice@kolapata.pay",
        merger="alice@kolapata.pay",
        service_account=None,
        committed_at=now - timedelta(minutes=22),
        is_emergency=False,
    )
    verdict = SafetyChain().evaluate(
        SafetyContext(
            action=_make_action(),
            incident=_make_incident(),
            target_revision=rev,
            controller_state=ControllerState(),
            autonomy_level=AutonomyLevel.L3,
            approval=None,
            clock_now=now,
        )
    )
    assert not verdict.allowed
    assert verdict.blocking_guard is not None
    assert verdict.blocking_guard.guard_name == "human_recency"
    assert verdict.blocking_guard.code == ErrorCode.RECENT_HUMAN_CHANGE


def test_case_g_self_heal_ownership_refuses_direct_write_and_routes_to_git_saga() -> None:
    """GitOps self-heal enabled refuses direct write (SELF_HEAL_CONFLICT) & routes to Git Saga."""
    now = datetime(2026, 12, 3, 20, 30, tzinfo=UTC)
    verdict = SafetyChain().evaluate(
        SafetyContext(
            action=_make_action(),
            incident=_make_incident(),
            target_revision=None,
            controller_state=ControllerState(self_heal_enabled=True, controller_name="argocd"),
            autonomy_level=AutonomyLevel.L3,
            approval=None,
            clock_now=now,
        )
    )
    assert not verdict.allowed
    assert verdict.route_to_git_saga is True
    assert verdict.blocking_guard is not None
    assert verdict.blocking_guard.code == ErrorCode.SELF_HEAL_CONFLICT


def test_l3_idempotent_safe_action_allowed_while_l0_blocked_and_approval_digest_checked() -> None:
    """L3 permits idempotent circuit_break; L0 blocks; approval checks exact args_digest."""
    now = datetime(2026, 12, 3, 20, 30, tzinfo=UTC)
    safe_action = _make_action(
        ladder_level=LadderLevel.CIRCUIT_BREAK,
        idem=IdempotencyClass.IDEMPOTENT,
    )

    l3_verdict = SafetyChain().evaluate(
        SafetyContext(
            action=safe_action,
            incident=_make_incident(),
            target_revision=None,
            controller_state=ControllerState(),
            autonomy_level=AutonomyLevel.L3,
            approval=None,
            clock_now=now,
        )
    )
    assert l3_verdict.allowed

    l0_verdict = SafetyChain().evaluate(
        SafetyContext(
            action=safe_action,
            incident=_make_incident(),
            target_revision=None,
            controller_state=ControllerState(),
            autonomy_level=AutonomyLevel.L0,
            approval=None,
            clock_now=now,
        )
    )
    assert not l0_verdict.allowed
    assert l0_verdict.blocking_guard is not None
    assert l0_verdict.blocking_guard.guard_name == "autonomy_level"

    rollback = _make_action()
    good_approval = ApprovalRecord(
        approval_id="APR-1",
        plan_id="PLAN-1",
        action_id=rollback.action_id,
        decision=ApprovalDecision.APPROVED,
        args_digest=compute_args_digest(rollback),
        actor="platform-demo",
        role=Role.PLATFORM_ENGINEER,
        rationale="Approved",
        decided_at=now,
    )
    approved_verdict = SafetyChain().evaluate(
        SafetyContext(
            action=rollback,
            incident=_make_incident(),
            target_revision=None,
            controller_state=ControllerState(),
            autonomy_level=AutonomyLevel.L2,
            approval=good_approval,
            clock_now=now,
        )
    )
    assert approved_verdict.allowed


def test_recovery_plan_ordered_least_to_most_invasive() -> None:
    """build_recovery_plan orders circuit_break before roll_back and attaches metadata."""
    now = datetime(2026, 12, 3, 20, 0, tzinfo=UTC)
    plan = build_recovery_plan(
        "INC-1",
        Attribution(
            object_kind="DestinationRule",
            object_name="ledger-service",
            field="maxConnections",
            previous_value="200",
            current_value="20",
            change_event="abc123",
            actor="sre-demo",
        ),
        BlastRadius(
            affected_services=("payments-api", "ledger-service"),
            affected_routes=("/pay",),
            affected_journeys=("checkout",),
            user_visible_errors=100,
            internal_failed_attempts=300,
            attempts_per_failed_request=Decimal("3"),
            load_amplification=Decimal("1.08"),
            severity=Severity.SEV_1,
            severity_reason="Tier 1",
        ),
        plan_id="PLAN-1",
        created_at=now,
    )
    assert [a.ladder_level for a in plan.actions] == [
        LadderLevel.CIRCUIT_BREAK,
        LadderLevel.ROLL_BACK,
    ]


def test_remaining_safety_guards_emergency_sync_idem_blast_and_approval() -> None:
    """Emergency, SyncWindow, Idempotency, BlastRadius, and Approval guards enforce rules."""
    now = datetime(2026, 12, 3, 20, 30, tzinfo=UTC)
    old_human_rev = ConfigRevision(
        revision_id="REV-OLD",
        source=ChangeSource.GIT,
        object_kind="DestinationRule",
        object_name="ledger-service",
        field_path="maxConnections",
        previous_value="200",
        current_value="20",
        author="alice@kolapata.pay",
        merger="alice@kolapata.pay",
        service_account=None,
        committed_at=now - timedelta(hours=2),
        is_emergency=True,
        emergency_id="EMERGENCY-99",
    )
    em_verdict = SafetyChain().evaluate(
        SafetyContext(
            action=_make_action(),
            incident=_make_incident(),
            target_revision=old_human_rev,
            controller_state=ControllerState(),
            autonomy_level=AutonomyLevel.L3,
            approval=None,
            clock_now=now,
        )
    )
    assert not em_verdict.allowed
    assert em_verdict.blocking_guard is not None
    assert em_verdict.blocking_guard.guard_name == "emergency"

    sync_verdict = SafetyChain().evaluate(
        SafetyContext(
            action=_make_action(),
            incident=_make_incident(),
            target_revision=None,
            controller_state=ControllerState(sync_window_active=True, sync_window_reason="freeze"),
            autonomy_level=AutonomyLevel.L3,
            approval=None,
            clock_now=now,
        )
    )
    assert not sync_verdict.allowed
    assert sync_verdict.blocking_guard is not None
    assert sync_verdict.blocking_guard.guard_name == "sync_window"

    no_idem_action = RemediationAction(
        action_id="ACT-NONIDEM",
        ladder_level=LadderLevel.ROLL_BACK,
        action="roll_back",
        target="DestinationRule/ledger-service",
        args={},
        idempotency_class=IdempotencyClass.NON_IDEMPOTENT,
        reversibility=Reversibility.REVERSIBLE,
        blast_radius_services=("ledger-service",),
        idempotency_key="k-nonidem",
    )
    idem_verdict = SafetyChain().evaluate(
        SafetyContext(
            action=no_idem_action,
            incident=_make_incident(),
            target_revision=None,
            controller_state=ControllerState(),
            autonomy_level=AutonomyLevel.L3,
            approval=None,
            clock_now=now,
        )
    )
    assert not idem_verdict.allowed
    assert idem_verdict.blocking_guard is not None
    assert idem_verdict.blocking_guard.guard_name == "idempotency"

    wide_action = _make_action(
        ladder_level=LadderLevel.CIRCUIT_BREAK,
        idem=IdempotencyClass.IDEMPOTENT,
    )
    wide_action = RemediationAction(
        action_id=wide_action.action_id,
        ladder_level=wide_action.ladder_level,
        action=wide_action.action,
        target=wide_action.target,
        args=wide_action.args,
        idempotency_class=wide_action.idempotency_class,
        reversibility=wide_action.reversibility,
        blast_radius_services=("payments-api", "ledger-service", "kyc-service"),
        idempotency_key="k-wide",
    )
    blast_verdict = SafetyChain().evaluate(
        SafetyContext(
            action=wide_action,
            incident=_make_incident(),
            target_revision=None,
            controller_state=ControllerState(),
            autonomy_level=AutonomyLevel.L3,
            approval=None,
            clock_now=now,
        )
    )
    assert not blast_verdict.allowed
    assert blast_verdict.blocking_guard is not None
    assert blast_verdict.blocking_guard.guard_name == "blast_radius"

    bad_approval = ApprovalRecord(
        approval_id="APR-BAD",
        plan_id="PLAN-1",
        action_id="ACT-1",
        decision=ApprovalDecision.REJECTED,
        args_digest=compute_args_digest(_make_action()),
        actor="pe-demo",
        role=Role.PLATFORM_ENGINEER,
        rationale="Rejected",
        decided_at=now,
    )
    rej_verdict = SafetyChain().evaluate(
        SafetyContext(
            action=_make_action(),
            incident=_make_incident(),
            target_revision=None,
            controller_state=ControllerState(),
            autonomy_level=AutonomyLevel.L2,
            approval=bad_approval,
            clock_now=now,
        )
    )
    assert not rej_verdict.allowed
    assert rej_verdict.blocking_guard is not None
    assert rej_verdict.blocking_guard.guard_name == "approval"


def test_approval_is_bound_to_scope_and_version_and_kill_switch() -> None:
    now = datetime(2026, 12, 3, 20, 30, tzinfo=UTC)
    action = _make_action()
    approval = ApprovalRecord(
        approval_id="APR-1", plan_id="PLAN-1", action_id=action.action_id,
        decision=ApprovalDecision.APPROVED, args_digest=compute_args_digest(action),
        actor="platform-demo", role=Role.PLATFORM_ENGINEER, rationale="Approved", decided_at=now,
    )
    context = SafetyContext(
        action=action, incident=_make_incident(), target_revision=None,
        controller_state=ControllerState(), autonomy_level=AutonomyLevel.L3,
        approval=approval, clock_now=now, plan_id="PLAN-1",
    )
    assert SafetyChain().evaluate(context).allowed
    assert not SafetyChain().evaluate(replace(context, kill_switch_active=True)).allowed
    assert not SafetyChain().evaluate(replace(context, plan_id="PLAN-2")).allowed
    stale = replace(action, precondition_version=2)
    assert not SafetyChain().evaluate(replace(context, action=stale)).allowed
    bad_role = replace(approval, role=Role.VIEWER)
    assert not SafetyChain().evaluate(replace(context, approval=bad_role)).allowed
