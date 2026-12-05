"""OTLP/HTTP JSON payload builders for metrics, logs, and traces."""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Sequence
from datetime import datetime
from typing import Any

from app.core.domain.models import EvidenceGap, LogLine, MetricSeries, TraceSpan

_TRACEPARENT_RE = re.compile(r"^00-[0-9a-f]{32}-[0-9a-f]{16}-[0-9a-f]{2}$")
_ZERO_TRACE_ID = "0" * 32


def normalize_attributes(raw: dict[str, str]) -> dict[str, str]:
    """Normalize legacy OTel/Istio attributes while leaving raw dict untouched."""
    normalized = dict(raw)
    mappings = (
        ("http.status_code", "http.response.status_code"),
        ("response_code", "http.response.status_code"),
        ("http.target", "url.path"),
        ("net.peer.name", "server.address"),
    )
    for old_key, new_key in mappings:
        if old_key in raw and new_key not in normalized:
            normalized[new_key] = raw[old_key]
    return normalized


def is_valid_traceparent(traceparent: str | None) -> bool:
    """Validate W3C traceparent format and reject all-zero trace IDs."""
    if not traceparent:
        return False
    if not _TRACEPARENT_RE.match(traceparent.strip()):
        return False
    parts = traceparent.strip().split("-")
    return parts[1] != _ZERO_TRACE_ID and parts[2] != "0" * 16


def _to_unix_nanos(dt: datetime) -> str:
    return str(int(dt.timestamp() * 1_000_000_000))


def _kv_attributes(attrs: dict[str, str]) -> list[dict[str, Any]]:
    return [{"key": k, "value": {"stringValue": v}} for k, v in attrs.items()]


def wire_id(value: str, width: int, namespace: str = "") -> str:
    """Keep valid OTLP IDs; deterministically encode compact fixture identifiers."""
    if re.fullmatch(rf"[0-9a-fA-F]{{{width}}}", value) and int(value, 16):
        return value.lower()
    return hashlib.sha256(f"{namespace}:{width}:{value}".encode()).hexdigest()[:width]


def build_otlp_metric_payload(
    series: MetricSeries, namespace: str = "",
) -> dict[str, Any]:
    """Convert a MetricSeries into standard OTLP/HTTP JSON ExportMetricsServiceRequest."""
    data_points: list[dict[str, Any]] = []
    kind = series.labels.get("mu_sample_type", "gauge")
    labels = {k: v for k, v in series.labels.items() if k != "mu_sample_type"}
    start: datetime | None = None
    previous: float | None = None
    for sample in sorted(series.samples, key=lambda s: s.timestamp):
        dp: dict[str, Any] = {
            "attributes": _kv_attributes(labels),
            "timeUnixNano": _to_unix_nanos(sample.timestamp),
            "asDouble": sample.value,
        }
        if kind == "counter":
            if sample.value < 0:
                raise ValueError("negative cumulative counter")
            if start is None or (previous is not None and sample.value < previous):
                start = sample.timestamp
            dp["startTimeUnixNano"] = _to_unix_nanos(start)
            previous = sample.value
        if sample.exemplar_trace_id:
            dp["exemplars"] = [
                {
                    "timeUnixNano": _to_unix_nanos(sample.timestamp),
                    "asDouble": sample.value,
                    "traceId": wire_id(sample.exemplar_trace_id, 32, namespace),
                }
            ]
        data_points.append(dp)
    return {
        "resourceMetrics": [
            {
                "resource": {"attributes": _kv_attributes({"service.name": series.service})},
                "scopeMetrics": [
                    {
                        "scope": {"name": "cha-bagan-ops.replayer"},
                        "metrics": [
                            {
                                "name": series.metric_name,
                                **(
                                    {"sum": {"aggregationTemporality":
                                             "AGGREGATION_TEMPORALITY_CUMULATIVE",
                                             "isMonotonic": True, "dataPoints": data_points}}
                                    if kind == "counter" else
                                    {"gauge": {"dataPoints": data_points}}
                                ),
                            }
                        ],
                    }
                ],
            }
        ]
    }


def histogram_payload(series: Sequence[MetricSeries]) -> dict[str, Any]:
    """Reconstruct cumulative Prometheus buckets; omit unobserved/inconsistent points."""
    if not series:
        raise ValueError("empty histogram")
    ordered = sorted(series, key=lambda s: float(s.labels["le"]))
    bounds = [float(s.labels["le"]) for s in ordered]
    if bounds[-1] != math.inf or len(set(bounds)) != len(bounds):
        raise ValueError("histogram requires distinct bounds and +Inf")
    if any(not math.isfinite(b) for b in bounds[:-1]):
        raise ValueError("invalid explicit bounds")
    maps = [{s.timestamp: s.value for s in m.samples} for m in ordered]
    common = set(maps[0]).intersection(*(set(m) for m in maps[1:]))
    labels = {k: v for k, v in ordered[0].labels.items()
              if k not in {"le", "mu_sample_type"}}
    points: list[dict[str, Any]] = []
    start: datetime | None = None
    last: list[float] | None = None
    for stamp in sorted(common):
        values = [m[stamp] for m in maps]
        if any(v < 0 or not float(v).is_integer() for v in values):
            continue
        if any(a > b for a, b in zip(values, values[1:], strict=False)):
            continue
        if start is None or (last is not None and any(
            a > b for a, b in zip(last, values, strict=True)
        )):
            start = stamp
        last = values
        counts = [values[0], *(b - a for a, b in zip(values, values[1:], strict=False))]
        points.append({
            "attributes": _kv_attributes(labels), "timeUnixNano": _to_unix_nanos(stamp),
            "startTimeUnixNano": _to_unix_nanos(start), "count": str(int(values[-1])),
            "bucketCounts": [str(int(v)) for v in counts], "explicitBounds": bounds[:-1],
        })
    if not points:
        raise ValueError("no coherent observed histogram points")
    return {"resourceMetrics": [{
        "resource": {"attributes": _kv_attributes({"service.name": ordered[0].service})},
        "scopeMetrics": [{"scope": {"name": "cha-bagan-ops.replayer"}, "metrics": [{
            "name": ordered[0].metric_name.removesuffix("_bucket"),
            "histogram": {"aggregationTemporality": "AGGREGATION_TEMPORALITY_CUMULATIVE",
                          "dataPoints": points},
        }]}],
    }]}


def build_otlp_log_payload(log: LogLine, namespace: str = "") -> dict[str, Any]:
    """Convert a LogLine into standard OTLP/HTTP JSON ExportLogsServiceRequest."""
    attrs = dict(log.attributes)
    if log.request_id:
        attrs.setdefault("request.id", log.request_id)
    record: dict[str, Any] = {
        "timeUnixNano": _to_unix_nanos(log.timestamp),
        "severityText": log.level,
        "body": {"stringValue": log.message},
        "attributes": _kv_attributes(attrs),
    }
    if log.trace_id:
        record["traceId"] = wire_id(log.trace_id, 32, namespace)
    return {
        "resourceLogs": [
            {
                "resource": {"attributes": _kv_attributes({"service.name": log.service})},
                "scopeLogs": [
                    {
                        "scope": {"name": "cha-bagan-ops.replayer"},
                        "logRecords": [record],
                    }
                ],
            }
        ]
    }


_SPAN_KIND_MAP: dict[str, str] = {
    "UNSPECIFIED": "SPAN_KIND_UNSPECIFIED",
    "INTERNAL": "SPAN_KIND_INTERNAL",
    "SERVER": "SPAN_KIND_SERVER",
    "CLIENT": "SPAN_KIND_CLIENT",
    "PRODUCER": "SPAN_KIND_PRODUCER",
    "CONSUMER": "SPAN_KIND_CONSUMER",
}

_STATUS_CODE_MAP: dict[str, str] = {
    "UNSET": "STATUS_CODE_UNSET",
    "OK": "STATUS_CODE_OK",
    "ERROR": "STATUS_CODE_ERROR",
}


def _otlp_span_kind(kind: str) -> str:
    upper = kind.upper()
    if upper.startswith("SPAN_KIND_"):
        return upper
    return _SPAN_KIND_MAP.get(upper, "SPAN_KIND_UNSPECIFIED")


def _otlp_status_code(status_code: str) -> str:
    upper = status_code.upper()
    if upper.startswith("STATUS_CODE_"):
        return upper
    return _STATUS_CODE_MAP.get(upper, "STATUS_CODE_UNSET")


def build_otlp_trace_payload(span: TraceSpan, namespace: str = "") -> dict[str, Any]:
    """Convert a TraceSpan into standard OTLP/HTTP JSON ExportTraceServiceRequest."""
    start_ns = int(span.start_time.timestamp() * 1_000_000_000)
    end_ns = start_ns + int(span.duration_ms * 1_000_000)
    attrs = dict(span.attributes)
    if span.http_status is not None:
        attrs.setdefault("http.response.status_code", str(span.http_status))
    otlp_span: dict[str, Any] = {
        "traceId": wire_id(span.trace_id, 32, namespace),
        "spanId": wire_id(span.span_id, 16, f"{namespace}:{span.trace_id}"),
        "name": span.operation,
        "kind": _otlp_span_kind(span.kind),
        "startTimeUnixNano": str(start_ns),
        "endTimeUnixNano": str(end_ns),
        "attributes": _kv_attributes(attrs),
        "status": {"code": _otlp_status_code(span.status_code)},
    }
    if span.parent_span_id:
        otlp_span["parentSpanId"] = wire_id(
            span.parent_span_id, 16, f"{namespace}:{span.trace_id}",
        )
    return {
        "resourceSpans": [
            {
                "resource": {"attributes": _kv_attributes({"service.name": span.service})},
                "scopeSpans": [
                    {
                        "scope": {"name": "cha-bagan-ops.replayer"},
                        "spans": [otlp_span],
                    }
                ],
            }
        ]
    }


def detect_signal_faults(
    *,
    metrics: Sequence[MetricSeries] = (),
    traces: Sequence[TraceSpan] = (),
    traceparents: Sequence[str] = (),
    expected_exemplars: bool = False,
) -> list[EvidenceGap]:
    """Detect broken traceparent, split tail sampler, and dropped exemplars."""
    gaps: list[EvidenceGap] = []
    for tp in traceparents:
        if not is_valid_traceparent(tp):
            gaps.append(
                EvidenceGap(
                    gap_type="BROKEN_TRACEPARENT",
                    backend="otel-collector",
                    description=f"Invalid or zero W3C traceparent header detected: {tp!r}",
                    degraded=True,
                    recoverable=False,
                )
            )
    by_trace: dict[str, list[TraceSpan]] = {}
    for span in traces:
        by_trace.setdefault(span.trace_id, []).append(span)
    for trace_id, spans in by_trace.items():
        span_ids = {s.span_id for s in spans}
        has_orphan_parent = any(
            s.parent_span_id is not None and s.parent_span_id not in span_ids for s in spans
        )
        if has_orphan_parent and len(spans) == 1:
            gaps.append(
                EvidenceGap(
                    gap_type="SPLIT_TAIL_SAMPLER",
                    backend="tempo",
                    description=(
                        f"Trace {trace_id} has child span {spans[0].span_id} "
                        f"missing parent {spans[0].parent_span_id} (split tail sampler)"
                    ),
                    degraded=True,
                    recoverable=False,
                )
            )
    if expected_exemplars:
        for series in metrics:
            has_positive = any(s.value > 0 for s in series.samples)
            has_exemplar = any(s.exemplar_trace_id is not None for s in series.samples)
            if has_positive and not has_exemplar:
                gaps.append(
                    EvidenceGap(
                        gap_type="DROPPED_EXEMPLAR",
                        backend="prometheus",
                        description=(
                            f"Metric {series.metric_name} for {series.service} "
                            "has non-zero samples without exemplar trace_id"
                        ),
                        degraded=True,
                        recoverable=False,
                    )
                )
    return gaps
