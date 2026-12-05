"""Contracts for cumulative fixture OTLP conversion."""
from datetime import UTC, datetime, timedelta

from app.adapters.telemetry.otlp_payloads import (
    build_otlp_metric_payload,
    histogram_payload,
    wire_id,
)
from app.core.domain.models import MetricSample, MetricSeries


def test_counter_resets_and_histogram_alignment() -> None:
    start = datetime(2026, 12, 3, tzinfo=UTC)
    times = [start + timedelta(minutes=i) for i in range(3)]

    def metric(name: str, labels: dict[str, str], values: list[float]) -> MetricSeries:
        return MetricSeries(
            name, "service", labels, labels,
            tuple(MetricSample(t, v) for t, v in zip(times, values, strict=True)),
        )

    counter = metric("requests", {"mu_sample_type": "counter"}, [10., 20., 2.])
    payload = build_otlp_metric_payload(counter)
    data = payload["resourceMetrics"][0]["scopeMetrics"][0]["metrics"][0]["sum"]
    assert data["isMonotonic"] is True
    assert data["dataPoints"][0]["startTimeUnixNano"] == data["dataPoints"][1][
        "startTimeUnixNano"
    ]
    assert data["dataPoints"][2]["startTimeUnixNano"] == data["dataPoints"][2][
        "timeUnixNano"
    ]
    histogram = histogram_payload([
        metric("latency_bucket", {"le": "10"}, [1., 3., 4.]),
        metric("latency_bucket", {"le": "+Inf"}, [2., 5., 7.]),
    ])
    hist = histogram["resourceMetrics"][0]["scopeMetrics"][0]["metrics"][0]["histogram"]
    assert hist["dataPoints"][1]["bucketCounts"] == ["3", "2"]
    assert hist["dataPoints"][1]["count"] == "5"
    assert hist["dataPoints"][1]["explicitBounds"] == [10.]


def test_compact_ids_are_stable_and_run_scoped() -> None:
    assert len(wire_id("fixture-trace", 32, "run-a")) == 32
    assert wire_id("fixture-trace", 32, "run-a") != wire_id("fixture-trace", 32, "run-b")
    assert wire_id("a" * 32, 32, "run-a") == "a" * 32
