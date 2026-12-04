"""Pure frozen domain dataclasses and time/precision helpers (zero external imports)."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, timezone

from app.core.domain.enums import ChangeSource
from app.core.domain.incident_models import (
    ApprovalRecord,
    Attribution,
    BlastRadius,
    Incident,
    OperatorCorrection,
    RemediationAction,
    RemediationPlan,
    TrajectoryStep,
    VerificationRecord,
)
from app.core.domain.slo_models import (
    BurnTierConfig,
    ExclusionRule,
    SLOConfig,
    SLOResult,
    TierEvaluation,
)

BST_TZ = timezone(timedelta(hours=6), name="BST")


def to_utc(dt: datetime | str) -> datetime:
    """Parse or normalize an offset-aware datetime to UTC."""
    if isinstance(dt, str):
        normalized = dt.replace("Z", "+00:00")
        parsed = datetime.fromisoformat(normalized)
    else:
        parsed = dt
    if parsed.tzinfo is None:
        raise ValueError(f"Timestamp must include explicit timezone offset: {dt!r}")
    return parsed.astimezone(UTC)


def to_bst_iso(dt: datetime | str) -> str:
    """Convert an offset-aware datetime to Bangladesh Standard Time (+06:00) ISO 8601."""
    return to_utc(dt).astimezone(BST_TZ).isoformat()


def require_finite(value: float, name: str = "value") -> float:
    """Reject NaN or Infinity in numeric domain fields (ARCHITECTURE.md §6)."""
    if not math.isfinite(value):
        raise ValueError(f"{name} must be finite, got {value!r}")
    return value


@dataclass(frozen=True, slots=True)
class ServiceNode:
    """Kolapata Pay service node with explicit dependency edges and control-plane objects."""

    id: str
    name: str
    owning_team: str
    on_edge_path: bool
    dependencies: tuple[str, ...] = ()
    control_plane_objects: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class RequestObservation:
    """Normalized request observation derived from fixture or live edge telemetry."""

    observation_id: str
    run_id: str
    request_id: str
    timestamp: datetime
    route: str
    service: str
    status_code: int
    outcome: str
    attempt_number: int = 1
    is_canary: bool = False
    mesh_rejected: bool = False
    is_retry_attempt: bool = False
    latency_ms: float = 0.0
    merchant_id: str | None = None
    response_flags: str = ""

    def __post_init__(self) -> None:
        if self.attempt_number < 1:
            raise ValueError("attempt_number must be positive")
        if require_finite(self.latency_ms, "latency_ms") < 0:
            raise ValueError("latency_ms must be nonnegative")
        if self.outcome not in {"success", "error"}:
            raise ValueError("outcome must be success or error")


@dataclass(frozen=True, slots=True)
class MetricSample:
    """Single timestamped metric sample with optional exemplar trace link."""

    timestamp: datetime
    value: float
    exemplar_trace_id: str | None = None

    def __post_init__(self) -> None:
        require_finite(self.value, "MetricSample.value")


@dataclass(frozen=True, slots=True)
class MetricSeries:
    """Normalized metric series preserving both canonical and raw labels."""

    metric_name: str
    service: str
    labels: dict[str, str]
    raw_labels: dict[str, str]
    samples: tuple[MetricSample, ...]


@dataclass(frozen=True, slots=True)
class LogLine:
    """Normalized log entry with correlation identifiers."""

    timestamp: datetime
    service: str
    level: str
    message: str
    trace_id: str | None = None
    request_id: str | None = None
    attributes: dict[str, str] = field(default_factory=dict)
    raw_attributes: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class TraceSpan:
    """Normalized trace span supporting orphan CLIENT span detection."""

    trace_id: str
    span_id: str
    parent_span_id: str | None
    service: str
    operation: str
    kind: str
    status_code: str
    http_status: int | None
    start_time: datetime
    duration_ms: float
    request_id: str | None = None
    attributes: dict[str, str] = field(default_factory=dict)
    raw_attributes: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class QueryRecord:
    """Persisted record of an executed telemetry query."""

    backend: str
    query_text: str
    interval_start: datetime
    interval_end: datetime
    clickable_url: str
    result_ids: tuple[str, ...] = ()
    error: str | None = None
    duration_ms: float = 0.0


@dataclass(frozen=True, slots=True)
class EvidenceGap:
    """Explicitly recorded gap when telemetry is missing, degraded, or unjoinable."""

    gap_type: str
    backend: str
    description: str
    degraded: bool = True
    recoverable: bool = False


@dataclass(frozen=True, slots=True)
class EvidenceBatch:
    """Typed telemetry query result carrying signals, query records, and explicit gaps."""

    metrics: tuple[MetricSeries, ...] = ()
    logs: tuple[LogLine, ...] = ()
    traces: tuple[TraceSpan, ...] = ()
    queries: tuple[QueryRecord, ...] = ()
    gaps: tuple[EvidenceGap, ...] = ()
    degraded: bool = False


@dataclass(frozen=True, slots=True)
class ConfigRevision:
    """Normalized change-event record across Git, GitOps, K8s audit, and feature flags."""

    revision_id: str
    source: ChangeSource
    object_kind: str
    object_name: str
    field_path: str
    previous_value: str
    current_value: str
    author: str
    merger: str | None
    service_account: str | None
    committed_at: datetime
    effective_sync_at: datetime | None = None
    is_emergency: bool = False
    emergency_id: str | None = None
    self_heal_managed: bool = False


__all__ = [
    "ApprovalRecord",
    "Attribution",
    "BlastRadius",
    "BurnTierConfig",
    "ConfigRevision",
    "EvidenceBatch",
    "EvidenceGap",
    "ExclusionRule",
    "Incident",
    "LogLine",
    "MetricSample",
    "MetricSeries",
    "OperatorCorrection",
    "QueryRecord",
    "RemediationAction",
    "RemediationPlan",
    "RequestObservation",
    "SLOConfig",
    "SLOResult",
    "ServiceNode",
    "TierEvaluation",
    "TraceSpan",
    "TrajectoryStep",
    "VerificationRecord",
    "require_finite",
]
