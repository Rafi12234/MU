"""Helper calculations for Stage 2 Observe (dedup, budget, p99, metric exclusions)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from decimal import Decimal

from app.core.domain.models import MetricSeries, RequestObservation, SLOConfig, SLOResult
from app.core.policies.burn_ladder import BurnLadderOutcome, WindowSlice, evaluate_burn_ladder


def p99(values: Sequence[float]) -> Decimal:
    """Compute p99 latency in milliseconds."""
    if not values:
        return Decimal("0")
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, round(0.99 * (len(ordered) - 1))))
    return Decimal(str(round(ordered[idx], 3)))


def dedup_customer_requests(eligible: Sequence[RequestObservation]) -> tuple[int, int]:
    """Deduplicate by request_id before counting edge success/eligible (R1)."""
    if not eligible:
        return 0, 0
    by_req: dict[str, list[RequestObservation]] = {}
    for obs in eligible:
        by_req.setdefault(obs.request_id, []).append(obs)
    total = len(by_req)
    success = sum(
        1
        for group in by_req.values()
        if any(o.status_code < 500 and o.outcome == "success" for o in group)
    )
    return success, total


def compute_error_budget(
    failed_count: int,
    objective: Decimal,
    rolling_window_requests: int,
) -> tuple[Decimal, Decimal]:
    """Return (consumed_fraction, remaining_fraction) against the rolling 30d budget."""
    allowed_fraction = Decimal("1") - objective
    budget_allowance = Decimal(rolling_window_requests) * allowed_fraction
    consumed = Decimal(failed_count) / budget_allowance if budget_allowance > 0 else Decimal("0")
    remaining = Decimal("1") - consumed
    return consumed, remaining


def compute_route_and_merchant_health(
    observations: Sequence[RequestObservation],
    latency_target_ms: int,
) -> tuple[dict[str, Decimal], Decimal | None, dict[str, Decimal]]:
    """Compute per-route p99, latency SLI, and per-merchant SLI."""
    if not observations:
        return {}, None, {}
    lat_by_route: dict[str, list[float]] = {}
    merchants: dict[str, list[RequestObservation]] = {}
    within_latency = 0
    for obs in observations:
        lat_by_route.setdefault(obs.route, []).append(obs.latency_ms)
        if obs.latency_ms <= latency_target_ms:
            within_latency += 1
        if obs.merchant_id:
            merchants.setdefault(obs.merchant_id, []).append(obs)
    latency_p99_by_route = {r: p99(vals) for r, vals in lat_by_route.items()}
    latency_sli = Decimal(within_latency) / Decimal(len(observations))
    per_merchant_sli: dict[str, Decimal] = {}
    for mid, m_obs in merchants.items():
        m_succ, m_tot = dedup_customer_requests(m_obs)
        if m_tot > 0:
            per_merchant_sli[mid] = Decimal(m_succ) / Decimal(m_tot)
    return latency_p99_by_route, latency_sli, per_merchant_sli


def metric_exclusion_rule(labels: Mapping[str, str]) -> str | None:
    """Return exclusion rule name if a MetricSeries carries excluded labels."""
    if labels.get("traffic_class") == "canary" or labels.get("canary") == "true":
        return "canary"
    flags = labels.get("response_flags", "").replace(",", " ").split()
    if labels.get("mesh_rejected") == "true" or "RL" in flags:
        return "mesh_rejected"
    if labels.get("is_retry") == "true":
        return "retry"
    return None


def compute_metrics_slo_inputs(
    metrics: Sequence[MetricSeries],
    slo_config: SLOConfig,
    now: datetime,
    rolling_window_requests: int,
) -> tuple[
    int, int, int, int, dict[str, int], BurnLadderOutcome, SLOResult
] | None:
    """Aggregate MetricSeries into burn ladder and SLOResult; return None if no eligible."""
    svc = slo_config.service
    by_ts: dict[datetime, list[int]] = {}
    raw_total = raw_failed = total_eligible = total_failed = 0
    excluded_counts: dict[str, int] = {}

    for series in metrics:
        if series.service != svc:
            continue
        is_err = (
            "error" in series.metric_name
            or "fail" in series.metric_name
            or str(series.labels.get("http.response.status_code", "")).startswith("5")
            or str(series.labels.get("status_code", "")).startswith("5")
        )
        excl_rule = metric_exclusion_rule(series.labels) or metric_exclusion_rule(series.raw_labels)
        for sample in series.samples:
            val = max(0, round(sample.value))
            raw_total += val
            if is_err:
                raw_failed += val
            if excl_rule is not None:
                excluded_counts[excl_rule] = excluded_counts.get(excl_rule, 0) + val
                continue
            bucket = sample.timestamp.replace(second=0, microsecond=0)
            entry = by_ts.setdefault(bucket, [0, 0])
            entry[0] += val
            total_eligible += val
            if is_err:
                entry[1] += val
                total_failed += val

    if total_eligible == 0:
        return None

    slices = [
        WindowSlice(start=ts, end=ts + timedelta(minutes=1), eligible=c[0], failed=c[1])
        for ts, c in sorted(by_ts.items())
    ]
    ladder = evaluate_burn_ladder(slices, slo_config, now)
    success = total_eligible - total_failed
    edge_sli = Decimal(success) / Decimal(total_eligible)
    low_traffic = total_eligible < slo_config.low_traffic_min_requests
    budget_consumed, budget_remaining = compute_error_budget(
        total_failed, slo_config.objective, rolling_window_requests
    )
    slo_result = SLOResult(
        service=svc,
        numerator_success=success,
        denominator_eligible=total_eligible,
        raw_total=raw_total,
        sli_value=edge_sli,
        error_budget_remaining=budget_remaining,
        error_budget_consumed=budget_consumed,
        excluded_counts=excluded_counts,
        counterfactual_sli={},
        tier_evaluations=ladder.tier_evaluations,
        coverage=ladder.coverage_by_tier.get(1, Decimal("0")),
        low_traffic_triggered=low_traffic,
        evaluated_at=now,
        config_version=slo_config.version,
    )
    return raw_total, raw_failed, total_eligible, total_failed, excluded_counts, ladder, slo_result
