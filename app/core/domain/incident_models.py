"""Incident, remediation, verification, and learning domain models."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any

from app.core.domain.enums import (
    ApprovalDecision,
    AutonomyLevel,
    DecisionState,
    IdempotencyClass,
    IncidentStatus,
    LadderLevel,
    Reversibility,
    Role,
    Severity,
)


@dataclass(frozen=True, slots=True)
class Attribution:
    """Evidence-backed root cause attribution record."""

    object_kind: str
    object_name: str
    field: str
    previous_value: str
    current_value: str
    change_event: str
    actor: str
    ruled_out: tuple[str, ...] = ()
    evidence_ids: tuple[str, ...] = ()
    missing_evidence: tuple[str, ...] = ()
    needs_review: bool = False


@dataclass(frozen=True, slots=True)
class BlastRadius:
    """Directed blast-radius and retry-amplification computation (R3)."""

    affected_services: tuple[str, ...]
    affected_routes: tuple[str, ...]
    affected_journeys: tuple[str, ...]
    user_visible_errors: int
    internal_failed_attempts: int
    attempts_per_failed_request: Decimal
    load_amplification: Decimal
    severity: Severity
    severity_reason: str


@dataclass(frozen=True, slots=True)
class RemediationAction:
    """Single typed action on the ordered recovery ladder."""

    action_id: str
    ladder_level: LadderLevel
    action: str
    target: str
    args: dict[str, Any]
    idempotency_class: IdempotencyClass
    reversibility: Reversibility
    blast_radius_services: tuple[str, ...]
    precondition_version: int | None = None
    idempotency_key: str | None = None


@dataclass(frozen=True, slots=True)
class RemediationPlan:
    """Ordered remediation plan proposed for an incident."""

    plan_id: str
    incident_id: str
    actions: tuple[RemediationAction, ...]
    requires_approval: bool
    status: str
    created_at: datetime


@dataclass(frozen=True, slots=True)
class ApprovalRecord:
    """Human approval/edit/reject/escalate decision bound to exact args digest."""

    approval_id: str
    plan_id: str
    action_id: str | None
    decision: ApprovalDecision
    args_digest: str
    actor: str
    role: Role
    rationale: str
    decided_at: datetime


@dataclass(frozen=True, slots=True)
class VerificationRecord:
    """Independent cause_removed vs symptom_resolved verification record (R12)."""

    verification_id: str
    incident_id: str
    cause_removed: bool
    symptom_resolved: bool
    hold_seconds: int
    coverage_pct: Decimal
    before_sli: Decimal
    after_sli: Decimal
    metastable_storm_detected: bool
    verified_at: datetime
    actor: str


@dataclass(frozen=True, slots=True)
class TrajectoryStep:
    """Single recorded step in the bounded agent loop (R15)."""

    step_index: int
    input_digest: str
    reasoning_summary: str
    tool_name: str
    tool_args: dict[str, Any]
    tool_result_summary: str
    guard_decisions: tuple[str, ...]
    duration_ms: float
    tokens_used: int
    model_version: str


@dataclass(frozen=True, slots=True)
class OperatorCorrection:
    """Stored human correction reused for calibration and future attribution (R14)."""

    correction_id: str
    incident_id: str
    previous_object: str
    corrected_object: str
    actor: str
    rationale: str
    recorded_at: datetime


@dataclass(frozen=True, slots=True)
class Incident:
    """Core Incident aggregate with separate processing status and decision state."""

    id: str
    service: str
    summary: str
    severity: Severity
    severity_reason: str
    status: IncidentStatus
    decision_state: DecisionState
    autonomy_level: AutonomyLevel
    error_budget_consumed: Decimal
    error_budget_remaining: Decimal
    version: int
    created_at: datetime
    updated_at: datetime
    attribution: Attribution | None = None
    blast_radius: BlastRadius | None = None
