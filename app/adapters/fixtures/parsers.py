"""Fixture parsing helpers for logs, trace spans, and config revisions."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import PurePosixPath
from typing import Any

from app.core.domain.enums import ChangeSource
from app.core.domain.models import ConfigRevision, LogLine, TraceSpan, to_utc


def parse_timestamp(raw: Any, default: datetime) -> datetime:
    """Parse ISO-8601 timestamp with fallback to scenario window start."""
    if isinstance(raw, str) and raw:
        try:
            return to_utc(raw)
        except ValueError:
            return default
    return default


def parse_change_source(raw: Any) -> ChangeSource:
    """Normalize change source strings to ChangeSource enum."""
    val = str(raw or "git").lower()
    if val in {"git", "git_commit"}:
        return ChangeSource.GIT
    if val in {"gitops", "argocd", "flux"}:
        return ChangeSource.GITOPS
    if val in {"k8s", "k8s_audit", "kubernetes"}:
        return ChangeSource.K8S_AUDIT
    if val in {"feature_flag", "flag", "flags"}:
        return ChangeSource.FEATURE_FLAG
    return ChangeSource.GIT


def otlp_attrs(items: Any) -> dict[str, str]:
    if not isinstance(items, list):
        return {}
    result: dict[str, str] = {}
    for item in items:
        if isinstance(item, dict) and isinstance(item.get("value"), dict):
            value = item["value"]
            for field in ("stringValue", "intValue", "doubleValue", "boolValue"):
                if field in value:
                    result[str(item.get("key", ""))] = str(value[field])
                    break
    return result


def nano_time(value: Any) -> str:
    return datetime.fromtimestamp(int(value) / 1_000_000_000, UTC).isoformat()


def otlp_logs(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return value
    records: list[dict[str, Any]] = []
    if not isinstance(value, dict):
        return records
    for resource in value.get("resourceLogs", []):
        svc = otlp_attrs(resource.get("resource", {}).get("attributes", []))
        for scope in resource.get("scopeLogs", []):
            for record in scope.get("logRecords", []):
                attrs = otlp_attrs(record.get("attributes", []))
                records.append({
                    "service": svc.get("service.name", "unknown"),
                    "timestamp": nano_time(record["timeUnixNano"]),
                    "level": record.get("severityText", "INFO"),
                    "message": record.get("body", {}).get("stringValue", ""),
                    "trace_id": record.get("traceId"),
                    "request_id": attrs.get("x-request-id") or attrs.get("request.id"),
                    "attributes": attrs,
                })
    return records


def otlp_traces(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return value
    records: list[dict[str, Any]] = []
    if not isinstance(value, dict):
        return records
    for resource in value.get("resourceSpans", []):
        svc = otlp_attrs(resource.get("resource", {}).get("attributes", []))
        for scope in resource.get("scopeSpans", []):
            for span in scope.get("spans", []):
                start = int(span["startTimeUnixNano"])
                end = int(span["endTimeUnixNano"])
                if end < start:
                    raise ValueError("Invalid OTLP span interval")
                attrs = otlp_attrs(span.get("attributes", []))
                records.append({
                    "service": svc.get("service.name", "unknown"),
                    "trace_id": span.get("traceId", ""),
                    "span_id": span.get("spanId", ""),
                    "parent_span_id": span.get("parentSpanId") or None,
                    "name": span.get("name", "unknown"),
                    "kind": {1: "INTERNAL", 2: "SERVER", 3: "CLIENT",
                             4: "PRODUCER", 5: "CONSUMER"}.get(
                        span.get("kind"), str(span.get("kind", "INTERNAL")),
                    ),
                    "status_code": {0: "UNSET", 1: "OK", 2: "ERROR"}.get(
                        span.get("status", {}).get("code"), "UNSET",
                    ),
                    "timestamp": nano_time(start),
                    "duration_ms": (end - start) / 1_000_000,
                    "attributes": attrs,
                })
    return records


def revision_target(item: dict[str, Any]) -> tuple[str, str, str]:
    kind = str(item.get("object_kind") or "Config")
    name = str(item.get("object_name") or "")
    field = str(item.get("field") or item.get("field_path") or "")
    if not name and item.get("path"):
        path = PurePosixPath(str(item["path"]))
        parents = {"destinationrules": "DestinationRule", "virtualservices": "VirtualService",
                   "deployments": "Deployment", "configmaps": "ConfigMap"}
        if path.parent.name in parents:
            kind = parents[path.parent.name]
            name = path.stem
        else:
            name = str(path)
    if not name and item.get("flag"):
        kind, name, field = "FeatureFlag", str(item["flag"]), field or "value"
    if not name and item.get("resource"):
        resource = str(item["resource"])
        raw_kind, _, name = resource.partition("/")
        kind = {"configmap": "ConfigMap", "deployment": "Deployment"}.get(raw_kind, raw_kind)
    if not name and item.get("app"):
        kind, name = "GitOpsApplication", str(item["app"])
    return kind, name or "unknown", field


def revision_value(item: dict[str, Any], primary: str, secondary: str) -> str:
    value = item.get(primary, item.get(secondary))
    return "" if value is None else str(value)


def parse_logs(
    data: dict[str, Any],
    window_start: datetime,
    allowed_services: frozenset[str],
    unknown_ids: set[str],
) -> list[LogLine]:
    """Parse baseline log_lines and advanced otlp.logs into LogLine objects."""
    logs: list[LogLine] = []
    raw_logs = list(data.get("log_lines", []))
    otlp = data.get("otlp", {})
    if isinstance(otlp, dict):
        raw_logs.extend(otlp_logs(otlp.get("logs", [])))
    for item in raw_logs:
        if not isinstance(item, dict):
            continue
        svc = str(item.get("service", "unknown"))
        if svc != "unknown" and svc not in allowed_services:
            unknown_ids.add(svc)
        ts = parse_timestamp(item.get("timestamp", window_start.isoformat()), window_start)
        raw_attrs = {
            str(k): str(v) for k, v in item.items()
            if k not in {"message", "timestamp", "attributes"}
        }
        nested = item.get("attributes")
        if isinstance(nested, dict):
            raw_attrs.update({str(k): str(v) for k, v in nested.items()})
        logs.append(
            LogLine(
                timestamp=ts,
                service=svc,
                level=str(item.get("level", "info")).upper(),
                message=str(item.get("message", "")),
                trace_id=item.get("trace_id"),
                request_id=item.get("request_id"),
                attributes=dict(raw_attrs),
                raw_attributes=raw_attrs,
            )
        )
    return logs


def parse_traces(
    data: dict[str, Any],
    window_start: datetime,
    allowed_services: frozenset[str],
    unknown_ids: set[str],
) -> list[TraceSpan]:
    """Parse baseline trace_spans and advanced otlp.traces into TraceSpan objects."""
    traces: list[TraceSpan] = []
    otlp = data.get("otlp", {})
    raw_spans = list(data.get("trace_spans", []))
    if isinstance(otlp, dict):
        raw_spans.extend(otlp_traces(otlp.get("traces", [])))
    for item in raw_spans:
        if not isinstance(item, dict):
            continue
        svc = str(item.get("service", "unknown"))
        if svc != "unknown" and svc not in allowed_services:
            unknown_ids.add(svc)
        raw_attrs = {str(k): str(v) for k, v in item.get("attributes", {}).items()}
        status_str = raw_attrs.get("http.response.status_code") or raw_attrs.get("http.status_code")
        http_status = int(status_str) if status_str and status_str.isdigit() else None
        traces.append(
            TraceSpan(
                trace_id=str(item.get("trace_id", "")),
                span_id=str(item.get("span_id", item.get("id", ""))),
                parent_span_id=item.get("parent_span_id"),
                service=svc,
                operation=str(raw_attrs.get("http.route", item.get("name", "unknown"))),
                kind=str(item.get("span_kind", item.get("kind", "SERVER"))),
                status_code=str(item.get("status_code", "UNSET")),
                http_status=http_status,
                start_time=parse_timestamp(
                    item.get("timestamp", window_start.isoformat()), window_start
                ),
                duration_ms=float(item.get("duration_ms", 0.0)),
                request_id=raw_attrs.get("x-request-id"),
                attributes=dict(raw_attrs),
                raw_attributes=raw_attrs,
            )
        )
    return traces


def parse_revisions(data: dict[str, Any], window_start: datetime) -> list[ConfigRevision]:
    """Parse config_revisions and 4-source change_events into ConfigRevision objects."""
    revisions: list[ConfigRevision] = []
    raw_revs = list(data.get("config_revisions", [])) + list(data.get("change_events", []))
    for idx, item in enumerate(raw_revs, start=1):
        if not isinstance(item, dict):
            continue
        committed_raw = item.get("committed_at") or item.get("at") or window_start.isoformat()
        sync_raw = item.get("effective_sync_at") or item.get("synced_at")
        kind, name, field = revision_target(item)
        revisions.append(
            ConfigRevision(
                revision_id=str(item.get("id") or item.get("sha") or f"REV-{idx:03d}"),
                source=parse_change_source(item.get("source")),
                object_kind=kind, object_name=name, field_path=field,
                previous_value=revision_value(item, "previous_value", "previous"),
                current_value=revision_value(item, "current_value", "current"),
                author=str(item.get("author") or item.get("actor") or item.get("user")
                           or item.get("initiated_by") or "unknown"),
                merger=item.get("merged_by") or item.get("merger"),
                service_account=item.get("service_account"),
                committed_at=to_utc(committed_raw),
                effective_sync_at=to_utc(sync_raw) if sync_raw else None,
                is_emergency=bool(item.get("is_emergency", False)),
                emergency_id=item.get("emergency_id"),
                self_heal_managed=bool(item.get("self_heal_managed", False)),
            )
        )
    return revisions
