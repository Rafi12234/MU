"""OTLP/HTTP JSON payload builders for metrics, logs, and traces."""

from __future__ import annotations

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


def build_otlp_metric_payload(series: MetricSeries) -> dict[str, Any]:
    """Convert a MetricSeries into standard OTLP/HTTP JSON ExportMetricsServiceRequest."""
    data_points = []
    for sample in series.samples:
        dp: dict[str, Any] = {
            "attributes": _kv_attributes(series.labels),
            "timeUnixNano": _to_unix_nanos(sample.timestamp),
            "asDouble": sample.value,
        }
        if sample.exemplar_trace_id:
            dp["exemplars"] = [
                {
                    "timeUnixNano": _to_unix_nanos(sample.timestamp),
                    "asDouble": sample.value,
                    "traceId": sample.exemplar_trace_id,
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
                                "gauge": {"dataPoints": data_points},
                            }
                        ],
                    }
                ],
            }
        ]
    }


def build_otlp_log_payload(log: LogLine) -> dict[str, Any]:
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
        record["traceId"] = log.trace_id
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


def build_otlp_trace_payload(span: TraceSpan) -> dict[str, Any]:
    """Convert a TraceSpan into standard OTLP/HTTP JSON ExportTraceServiceRequest."""
    start_ns = int(span.start_time.timestamp() * 1_000_000_000)
    end_ns = start_ns + int(span.duration_ms * 1_000_000)
    attrs = dict(span.attributes)
    if span.http_status is not None:
        attrs.setdefault("http.response.status_code", str(span.http_status))
    otlp_span: dict[str, Any] = {
        "traceId": span.trace_id,
        "spanId": span.span_id,
        "name": span.operation,
        "kind": _otlp_span_kind(span.kind),
        "startTimeUnixNano": str(start_ns),
        "endTimeUnixNano": str(end_ns),
        "attributes": _kv_attributes(attrs),
        "status": {"code": _otlp_status_code(span.status_code)},
    }
    if span.parent_span_id:
        otlp_span["parentSpanId"] = span.parent_span_id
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
