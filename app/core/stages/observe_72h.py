"""R8 72-hour reset-aware cumulative counter evaluation and scrape-gap detection."""

from __future__ import annotations

import itertools
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from app.core.domain.models import MetricSeries
from app.core.policies.burn_ladder import WindowSlice


@dataclass(frozen=True, slots=True)
class CounterPoint:
    """Single 1-minute cumulative counter sample for R8 72h evaluation."""

    timestamp: datetime
    total_counter: int
    failed_counter: int
    p99_latency_ms: Decimal | None = None


@dataclass(frozen=True, slots=True)
class Counter72hResult:
    """Reset-aware 72h counter evaluation with scrape-gap detection."""

    slices: tuple[WindowSlice, ...]
    resets_detected: int
    scrape_gaps: tuple[datetime, ...]
    no_data_gap_alert: bool
    coverage: Decimal


def evaluate_72h_counters(
    points: Sequence[CounterPoint],
    *,
    expected_interval_seconds: int = 60,
    expected_total_intervals: int = 4320,
) -> Counter72hResult:
    """Compute reset-aware deltas and detect scrape gaps across 1-minute counters (R8)."""
    if len(points) < 2:
        return Counter72hResult(
            slices=(),
            resets_detected=0,
            scrape_gaps=(),
            no_data_gap_alert=len(points) == 0,
            coverage=Decimal("0"),
        )

    ordered = sorted(points, key=lambda p: p.timestamp)
    slices: list[WindowSlice] = []
    resets = 0
    gaps: list[datetime] = []

    for prev, curr in itertools.pairwise(ordered):
        delta_sec = int((curr.timestamp - prev.timestamp).total_seconds())
        if delta_sec > expected_interval_seconds:
            gaps.append(prev.timestamp + timedelta(seconds=expected_interval_seconds))
            continue

        if curr.total_counter < prev.total_counter or curr.failed_counter < prev.failed_counter:
            resets += 1
            d_total = max(0, curr.total_counter)
            d_fail = max(0, curr.failed_counter)
        else:
            d_total = curr.total_counter - prev.total_counter
            d_fail = curr.failed_counter - prev.failed_counter

        slices.append(
            WindowSlice(
                start=prev.timestamp,
                end=curr.timestamp,
                eligible=d_total,
                failed=min(d_total, d_fail),
                p99_latency_ms=curr.p99_latency_ms,
            )
        )

    coverage = min(
        Decimal("1"),
        Decimal(len(slices)) / Decimal(max(1, expected_total_intervals)),
    )
    return Counter72hResult(
        slices=tuple(slices),
        resets_detected=resets,
        scrape_gaps=tuple(gaps),
        no_data_gap_alert=bool(gaps),
        coverage=coverage,
    )


def counter_points_from_metrics(metrics: Sequence[MetricSeries]) -> list[CounterPoint]:
    """Extract CounterPoint samples from cumulative counter MetricSeries if present."""
    by_ts: dict[datetime, list[int]] = {}
    for series in metrics:
        name = series.metric_name.lower()
        if "counter" not in name and not name.endswith("_total"):
            continue
        is_err = (
            "error" in name
            or "fail" in name
            or str(series.labels.get("http.response.status_code", "")).startswith("5")
            or str(series.labels.get("status_code", "")).startswith("5")
        )
        for sample in series.samples:
            bucket = sample.timestamp.replace(second=0, microsecond=0)
            entry = by_ts.setdefault(bucket, [0, 0])
            val = max(0, int(sample.value))
            if is_err:
                entry[1] += val
            else:
                entry[0] += val
    return [
        CounterPoint(timestamp=ts, total_counter=vals[0], failed_counter=vals[1])
        for ts, vals in sorted(by_ts.items())
    ]
