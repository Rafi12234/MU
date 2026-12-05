"""Closure phase regression: detected symptoms are not causal or edge-SLI claims."""
from datetime import UTC, datetime, timedelta

import pytest

from app.core.domain.models import MetricSample, MetricSeries
from app.core.stages.advanced_evidence import advisory_signals, diagnostics
from app.core.stages.failure_mechanisms import classify_failure


@pytest.mark.parametrize(("code", "flags", "reporter", "mechanism"), [
    (503, "UO", "source", "upstream_overflow"),
    (503, "-", "destination", "reported_application_failure"),
    (429, "RL", "source", "local_rate_limit"),
    (503, "UO,UT", "source", "ambiguous_flags"),
    (503, "UO", "unknown", "unknown"),
])
def test_failure_signatures(code: int, flags: str, reporter: str, mechanism: str) -> None:
    result = classify_failure(code, flags, reporter)
    assert result is not None and result.mechanism == mechanism
    assert result.edge_eligibility == "unknown"


def test_counter_symptom_not_edge_sli() -> None:
    now = datetime.now(UTC)
    labels = {"reporter": "source", "source_workload": "payments-api",
              "destination_service": "ledger-service", "response_code": "503",
              "response_flags": "UO", "mu_sample_type": "counter"}
    series = MetricSeries("istio_requests_total", "payments-api", labels, labels, (
        MetricSample(now - timedelta(minutes=1), 100), MetricSample(now, 101),
    ))
    report = diagnostics([series], now)
    assert advisory_signals(report, {"payments-api", "ledger-service"}) == {
        "payments-api": ["Observed source proxy overflow"],
    }
    assert not report["availability_observed"]
    assert not advisory_signals(report, {"payments-api"})
