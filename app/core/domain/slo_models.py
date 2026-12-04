"""SLO configuration, burn-rate tier, and evaluation result domain models."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from app.core.domain.enums import BudgetingStrategy, Severity


@dataclass(frozen=True, slots=True)
class ExclusionRule:
    """Configurable SLI exclusion rule with human-readable explanation."""

    id: str
    description: str
    field: str
    operator: str
    value: str | bool
    enabled: bool = True


@dataclass(frozen=True, slots=True)
class BurnTierConfig:
    """Single paired multi-window burn-rate tier definition."""

    tier: int
    name: str
    long_window_minutes: int
    short_window_minutes: int
    burn_rate_threshold: Decimal
    severity_hint: Severity


@dataclass(frozen=True, slots=True)
class SLOConfig:
    """Service SLO configuration externalized from code."""

    id: str
    service: str
    objective: Decimal
    window_days: int
    budgeting_strategy: BudgetingStrategy
    burn_tiers: tuple[BurnTierConfig, ...]
    exclusions: tuple[ExclusionRule, ...]
    latency_target_ms: int = 500
    low_traffic_min_requests: int = 100
    version: int = 1


@dataclass(frozen=True, slots=True)
class TierEvaluation:
    """Visible decision for one paired burn-rate tier."""

    tier: int
    name: str
    long_burn_rate: Decimal
    short_burn_rate: Decimal
    threshold: Decimal
    firing: bool


@dataclass(frozen=True, slots=True)
class SLOResult:
    """Honest SLI/SLO evaluation output with exclusions, counterfactuals, and burn tiers."""

    service: str
    numerator_success: int
    denominator_eligible: int
    raw_total: int
    sli_value: Decimal
    error_budget_remaining: Decimal
    error_budget_consumed: Decimal
    excluded_counts: dict[str, int]
    counterfactual_sli: dict[str, Decimal]
    tier_evaluations: tuple[TierEvaluation, ...]
    coverage: Decimal
    low_traffic_triggered: bool
    evaluated_at: datetime
    config_version: int
