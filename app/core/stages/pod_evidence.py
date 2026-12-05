"""Pod evidence from exact fixture inventory and observed Kubernetes readiness metrics."""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime

from app.core.domain.models import MetricSeries
from app.core.policies.severity import PodStatus


def observed_pods(
    metrics: Sequence[MetricSeries],
    inventory: Mapping[str, Sequence[str]],
    now: datetime,
) -> dict[str, tuple[PodStatus, ...]]:
    """Require exact inventory identity and current unambiguous readiness evidence."""
    owners: dict[str, set[str]] = {}
    for service, names in inventory.items():
        for name in names:
            owners.setdefault(name, set()).add(service)
    ready: dict[str, set[bool]] = {}
    restarts: dict[str, set[int]] = {}
    for metric in metrics:
        pod = metric.raw_labels.get("pod", "")
        if len(owners.get(pod, set())) != 1:
            continue
        values = [sample.value for sample in metric.samples if sample.timestamp == now]
        if not values:
            continue
        if (
            metric.metric_name == "kube_pod_status_ready"
            and metric.raw_labels.get("condition", "true") == "true"
            and all(value in (0, 1) for value in values)
        ):
            ready.setdefault(pod, set()).update(bool(value) for value in values)
        elif (
            metric.metric_name == "kube_pod_container_status_restarts_total"
            and all(value >= 0 and float(value).is_integer() for value in values)
        ):
            restarts.setdefault(pod, set()).update(int(value) for value in values)
    result: dict[str, list[PodStatus]] = {}
    for pod, readiness in sorted(ready.items()):
        if readiness != {False}:
            continue
        service = next(iter(owners[pod]))
        counts = restarts.get(pod, set())
        result.setdefault(service, []).append(PodStatus(
            pod, service, False, "NotReady", next(iter(counts)) if len(counts) == 1 else 0,
        ))
    return {service: tuple(statuses) for service, statuses in result.items()}
