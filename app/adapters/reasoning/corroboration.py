"""Fixture mechanism ranking with exact run evidence, not recency or model assertions."""
from __future__ import annotations

import itertools
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from typing import Any

from app.adapters.fixtures.ingest import evidence_id
from app.adapters.fixtures.loader import ScenarioBundle
from app.core.domain.models import MetricSeries

FIELD_METRIC = {
    "trafficPolicy.connectionPool.tcp.maxConnections": "envoy_cluster_upstream_cx_overflow",
    "trafficPolicy.connectionPool.http.http1MaxPendingRequests":
        "envoy_cluster_upstream_rq_pending_overflow",
}


@dataclass(frozen=True)
class PoolProof:
    revision_id: str
    score: int
    evidence_ids: tuple[str, ...]


def _time(row: dict[str, Any]) -> datetime:
    value = row.get("effective_at") or row["committed_at"]
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise ValueError("Missing revision time")
    return value


def _positive(
    metric: MetricSeries, offset: int, effective: datetime, start: datetime,
    end: datetime,
) -> tuple[int, ...]:
    if metric.labels.get("mu_sample_type") != "counter":
        if effective > start:
            return ()
        return tuple(offset + i for i, s in enumerate(metric.samples)
                     if start <= s.timestamp <= end and s.value > 0)[:1]
    # A counter's historical value is not evidence. Require a post-change positive
    # contiguous interval and refuse a series with pre-existing positive growth.
    for i, (a, b) in enumerate(itertools.pairwise(metric.samples)):
        if b.timestamp - a.timestamp != timedelta(minutes=1) or b.value <= a.value:
            continue
        if b.timestamp <= effective and b.timestamp > effective - timedelta(minutes=30):
            return ()
        if effective <= a.timestamp and b.timestamp <= end:
            return (offset + i, offset + i + 1)
    return ()


def rank_pool_candidates(
    bundle: ScenarioBundle, caller: str, revisions: list[dict[str, Any]],
) -> list[PoolProof]:
    """Rank a reduced pool field only on matching proxy, overflow, log and trace evidence."""
    ranked: list[PoolProof] = []
    run = bundle.run_id
    for row in revisions:
        target, field = row["object_name"], row["field"]
        if row["object_kind"] != "DestinationRule" or field not in FIELD_METRIC:
            continue
        if row["source_type"] != "git" or row.get("author") in (None, "", "unknown"):
            continue
        try:
            previous = Decimal(row["previous_value"])
            current = Decimal(row["current_value"])
            effective = _time(row)
            if not (previous.is_finite() and current.is_finite() and 0 < current < previous):
                continue
            # A later revision of the same field supersedes this candidate, even
            # if the old mechanism's symptoms persist (e.g. a metastable storm).
            if any(
                other["id"] != row["id"] and other["object_kind"] == row["object_kind"]
                and other["object_name"] == target and other["field"] == field
                and effective < _time(other) <= bundle.window_end
                for other in revisions
            ):
                continue
        except (InvalidOperation, ValueError, TypeError, KeyError):
            continue
        if not isinstance(target, str):
            continue
        source_ids: list[str] = []
        overflow_ids: list[str] = []
        active_ids: list[str] = []
        offset = 1
        for metric in bundle.metrics:
            labels = metric.raw_labels
            cluster = labels.get("cluster", "").split("|")[-1].split(".")[0]
            scope = labels.get("workload") == caller and cluster == target
            is_source = (
                metric.metric_name == "istio_requests_total"
                and labels.get("reporter") == "source"
                and labels.get("source_workload") == caller
                and labels.get("destination_service") == target
                and labels.get("response_code") == "503" and labels.get("response_flags") == "UO"
            )
            is_overflow = scope and metric.metric_name == FIELD_METRIC[field]
            if is_source or is_overflow:
                ids = [evidence_id(run, "MET", i) for i in _positive(
                    metric, offset, effective, bundle.window_start, bundle.window_end,
                )]
                (source_ids if is_source else overflow_ids).extend(ids)
            if scope and field.endswith("maxConnections") and (
                metric.metric_name == "envoy_cluster_upstream_cx_active"
            ):
                active_ids.extend(
                    evidence_id(run, "MET", offset + i) for i, s in enumerate(metric.samples)
                    if effective <= s.timestamp <= bundle.window_end
                    and current < Decimal(str(s.value)) <= previous
                )
            offset += len(metric.samples)
        if not source_ids or not overflow_ids:
            continue
        pair: tuple[str, str] | None = None
        for i, span in enumerate(bundle.traces):
            if (
                span.service != caller or span.kind.removeprefix("SPAN_KIND_") != "CLIENT"
                or span.attributes.get("server.address") != target
                or span.attributes.get("response_flags") != "UO" or span.http_status != 503
                or not effective <= span.start_time <= bundle.window_end
            ):
                continue
            for j, log in enumerate(bundle.logs):
                if (
                    log.service == caller and log.trace_id and log.trace_id == span.trace_id
                    and effective <= log.timestamp <= bundle.window_end
                    and "overflow" in log.message.lower()
                    and log.attributes.get("reporter", "source") == "source"
                ):
                    pair = (evidence_id(run, "SPAN", i), evidence_id(run, "LOG", j))
                    break
            if pair is not None:
                break
        if pair is None:
            continue
        evidence = tuple(dict.fromkeys(
            source_ids[:2] + overflow_ids[:2] + active_ids[:1] + list(pair)
        ))
        ranked.append(PoolProof(str(row["id"]), 3 if active_ids else 2, evidence))
    return sorted(ranked, key=lambda p: (-p.score, p.revision_id))


def unique_best(proofs: list[PoolProof]) -> PoolProof | None:
    if not proofs or (len(proofs) > 1 and proofs[0].score == proofs[1].score):
        return None
    return proofs[0]
