"""Pinned pod degradation and fail-closed inventory matching."""
from datetime import UTC, datetime, timedelta

from app.adapters.fixtures.ingest import load_pinned
from app.core.domain.models import MetricSample, MetricSeries
from app.core.stages.pod_evidence import observed_pods


def test_pinned_e_detects_failed_pod() -> None:
    bundle, _ = load_pinned("E", "phase42-pod")
    pods = observed_pods(bundle.metrics, bundle.metadata["pods"], bundle.window_end)
    assert set(pods) == {"payments-api"}
    assert len(pods["payments-api"]) == 1
    assert not pods["payments-api"][0].ready
    assert pods["payments-api"][0].restarts == 7


def test_pod_identity_and_readiness_are_not_guessed() -> None:
    now = datetime.now(UTC)
    labels = {"pod": "pod-a"}
    sample = MetricSample(now, 0)
    metric = MetricSeries("kube_pod_status_ready", "unknown", labels, labels, (sample,))
    assert not observed_pods([metric], {}, now)
    assert not observed_pods([metric], {"a": ["pod-a"], "b": ["pod-a"]}, now)
    assert not observed_pods([metric], {"a": ["pod-a"]}, now + timedelta(minutes=1))
    conflicting = MetricSeries(
        metric.metric_name, metric.service, labels, labels, (MetricSample(now, 1),),
    )
    assert not observed_pods([metric, conflicting], {"a": ["pod-a"]}, now)
