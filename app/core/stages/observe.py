"""Stage 2 (observe): honest edge SLI/SLO, exclusions, 30d budget, and R8 72h evaluator."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from app.core.domain.models import (
    MetricSeries,
    RequestObservation,
    ServiceNode,
    SLOConfig,
    SLOResult,
)
from app.core.policies.burn_ladder import (
    BurnLadderOutcome,
    WindowSlice,
    evaluate_burn_ladder,
)
from app.core.policies.exclusions import (
    DEFAULT_EXCLUSION_SPECS,
    ExclusionOutcome,
    apply_exclusions,
    build_specs_from_config,
)
from app.core.stages.observe_72h import (
    Counter72hResult,
    CounterPoint,
    counter_points_from_metrics,
    evaluate_72h_counters,
)
from app.core.stages.observe_helpers import (
    compute_error_budget as _compute_error_budget,
)
from app.core.stages.observe_helpers import (
    compute_metrics_slo_inputs as _compute_metrics_slo_inputs,
)
from app.core.stages.observe_helpers import (
    compute_route_and_merchant_health as _compute_route_and_merchant_health,
)
from app.core.stages.observe_helpers import (
    dedup_customer_requests as _dedup_customer_requests,
)

__all__ = [
    "Counter72hResult",
    "CounterPoint",
    "ObserveStageOutput",
    "evaluate_72h_counters",
    "evaluate_from_metrics",
    "evaluate_from_requests",
    "evaluate_observe_stage",
]


@dataclass(frozen=True, slots=True)
class ObserveStageOutput:
    """Complete Stage 2 Observe output for edge or off-path services."""

    service: str
    on_edge_path: bool
    edge_sli: Decimal | None
    raw_error_rate: Decimal | None
    eligible_error_rate: Decimal | None
    sli_unknown: bool
    low_traffic_triggered: bool
    slo_result: SLOResult | None
    exclusions: ExclusionOutcome | None
    burn_ladder: BurnLadderOutcome | None
    latency_p99_by_route: dict[str, Decimal]
    latency_sli: Decimal | None
    per_merchant_sli: dict[str, Decimal]
    no_data_gap_alert: bool
    resets_detected: int = 0


def evaluate_from_requests(
    requests: Sequence[RequestObservation],
    slo_config: SLOConfig,
    *,
    on_edge_path: bool = True,
    now: datetime,
    assume_clean_prior_rps: int = 0,
    rolling_window_requests: int = 259_200_000,
) -> ObserveStageOutput:
    """Compute honest SLI, exclusions, counterfactuals, 4-tier ladder, and R8 SLIs."""
    svc = slo_config.service
    if not slo_config.objective.is_finite() or not Decimal(0) < slo_config.objective < Decimal(1):
        raise ValueError("SLO objective must be finite and between zero and one")
    if rolling_window_requests <= 0:
        raise ValueError("Rolling window request count must be positive")
    if not on_edge_path:
        raw_failed = sum(1 for r in requests if r.status_code >= 500 or r.outcome != "success")
        raw_err = Decimal(raw_failed) / Decimal(len(requests)) if requests else None
        lat_p99, lat_sli, merch_sli = _compute_route_and_merchant_health(
            requests, slo_config.latency_target_ms
        )
        return ObserveStageOutput(
            service=svc,
            on_edge_path=False,
            edge_sli=None,
            raw_error_rate=raw_err,
            eligible_error_rate=None,
            sli_unknown=False,
            low_traffic_triggered=False,
            slo_result=None,
            exclusions=None,
            burn_ladder=None,
            latency_p99_by_route=lat_p99,
            latency_sli=lat_sli,
            per_merchant_sli=merch_sli,
            no_data_gap_alert=False,
        )

    specs = (
        build_specs_from_config(slo_config.exclusions)
        if slo_config.exclusions
        else DEFAULT_EXCLUSION_SPECS
    )
    excl = apply_exclusions(requests, specs)
    success, eligible_count = _dedup_customer_requests(excl.eligible)

    if eligible_count == 0:
        return ObserveStageOutput(
            service=svc,
            on_edge_path=True,
            edge_sli=None,
            raw_error_rate=None,
            eligible_error_rate=None,
            sli_unknown=True,
            low_traffic_triggered=True,
            slo_result=None,
            exclusions=excl,
            burn_ladder=None,
            latency_p99_by_route={},
            latency_sli=None,
            per_merchant_sli={},
            no_data_gap_alert=True,
        )

    raw_failed = sum(1 for r in requests if r.status_code >= 500 or r.outcome != "success")
    raw_error_rate = Decimal(raw_failed) / Decimal(len(requests))
    failed_eligible = eligible_count - success
    edge_sli = Decimal(success) / Decimal(eligible_count)
    eligible_error_rate = Decimal(failed_eligible) / Decimal(eligible_count)
    low_traffic = eligible_count < slo_config.low_traffic_min_requests

    by_min: dict[datetime, list[RequestObservation]] = {}
    for obs in excl.eligible:
        bucket = obs.timestamp.replace(second=0, microsecond=0)
        by_min.setdefault(bucket, []).append(obs)
    slices = [
        WindowSlice(
            start=b,
            end=b + timedelta(minutes=1),
            eligible=_dedup_customer_requests(items)[1],
            failed=(_dedup_customer_requests(items)[1] - _dedup_customer_requests(items)[0]),
        )
        for b, items in sorted(by_min.items())
    ]

    ladder = evaluate_burn_ladder(
        slices, slo_config, now, assume_clean_prior_rps=assume_clean_prior_rps
    )
    budget_consumed_frac, budget_remaining_frac = _compute_error_budget(
        failed_eligible, slo_config.objective, rolling_window_requests
    )
    latency_p99_by_route, latency_sli, per_merchant_sli = _compute_route_and_merchant_health(
        excl.eligible, slo_config.latency_target_ms
    )

    slo_result = SLOResult(
        service=svc,
        numerator_success=success,
        denominator_eligible=eligible_count,
        raw_total=len(requests),
        sli_value=edge_sli,
        error_budget_remaining=budget_remaining_frac,
        error_budget_consumed=budget_consumed_frac,
        excluded_counts=excl.removed_counts_by_rule,
        counterfactual_sli=excl.counterfactual_sli,
        tier_evaluations=ladder.tier_evaluations,
        coverage=ladder.coverage_by_tier.get(1, Decimal("0")),
        low_traffic_triggered=low_traffic,
        evaluated_at=now,
        config_version=slo_config.version,
    )
    return ObserveStageOutput(
        service=svc,
        on_edge_path=True,
        edge_sli=edge_sli,
        raw_error_rate=raw_error_rate,
        eligible_error_rate=eligible_error_rate,
        sli_unknown=False,
        low_traffic_triggered=low_traffic,
        slo_result=slo_result,
        exclusions=excl,
        burn_ladder=ladder,
        latency_p99_by_route=latency_p99_by_route,
        latency_sli=latency_sli,
        per_merchant_sli=per_merchant_sli,
        no_data_gap_alert=False,
    )


def evaluate_from_metrics(
    metrics: Sequence[MetricSeries],
    slo_config: SLOConfig,
    *,
    on_edge_path: bool = True,
    now: datetime,
    rolling_window_requests: int = 259_200_000,
    resets_detected: int = 0,
    no_data_gap_alert: bool = False,
) -> ObserveStageOutput:
    """Compute ObserveStageOutput from Prometheus MetricSeries when request logs are absent."""
    svc = slo_config.service
    if not on_edge_path:
        return evaluate_from_requests((), slo_config, on_edge_path=False, now=now)

    agg = _compute_metrics_slo_inputs(metrics, slo_config, now, rolling_window_requests)
    if agg is None:
        return evaluate_from_requests((), slo_config, on_edge_path=True, now=now)

    raw_total, raw_failed, total_eligible, total_failed, _excl, ladder, slo_result = agg
    raw_err_rate = Decimal(raw_failed) / Decimal(raw_total) if raw_total > 0 else Decimal("0")
    eligible_err_rate = Decimal(total_failed) / Decimal(total_eligible)
    return ObserveStageOutput(
        service=svc,
        on_edge_path=True,
        edge_sli=slo_result.sli_value,
        raw_error_rate=raw_err_rate,
        eligible_error_rate=eligible_err_rate,
        sli_unknown=False,
        low_traffic_triggered=slo_result.low_traffic_triggered,
        slo_result=slo_result,
        exclusions=None,
        burn_ladder=ladder,
        latency_p99_by_route={},
        latency_sli=None,
        per_merchant_sli={},
        no_data_gap_alert=no_data_gap_alert,
        resets_detected=resets_detected,
    )


def evaluate_observe_stage(
    requests: Sequence[RequestObservation],
    metrics: Sequence[MetricSeries],
    slo_config: SLOConfig,
    topology: Mapping[str, ServiceNode],
    clock_now: datetime,
    *,
    assume_clean_prior_rps: int = 0,
) -> ObserveStageOutput:
    """Unified Stage 2 Observe entrypoint choosing request or metric evaluation."""
    node = topology.get(slo_config.service)
    on_edge = node.on_edge_path if node is not None else True
    if requests:
        return evaluate_from_requests(
            requests,
            slo_config,
            on_edge_path=on_edge,
            now=clock_now,
            assume_clean_prior_rps=assume_clean_prior_rps,
        )
    counter_pts = counter_points_from_metrics(metrics)
    resets = 0
    gap_alert = False
    if len(counter_pts) >= 2:
        c72 = evaluate_72h_counters(counter_pts)
        resets = c72.resets_detected
        gap_alert = c72.no_data_gap_alert
    return evaluate_from_metrics(
        metrics,
        slo_config,
        on_edge_path=on_edge,
        now=clock_now,
        resets_detected=resets,
        no_data_gap_alert=gap_alert,
    )
