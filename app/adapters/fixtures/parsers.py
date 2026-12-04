"""Fixture parsing helpers for logs, trace spans, and config revisions."""

from __future__ import annotations

from datetime import datetime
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
        raw_logs.extend(otlp.get("logs", []))
    for item in raw_logs:
        if not isinstance(item, dict):
            continue
        svc = str(item.get("service", "unknown"))
        if svc != "unknown" and svc not in allowed_services:
            unknown_ids.add(svc)
        ts = parse_timestamp(item.get("timestamp", window_start.isoformat()), window_start)
        raw_attrs = {str(k): str(v) for k, v in item.items() if k not in {"message", "timestamp"}}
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
        raw_spans.extend(otlp.get("traces", []))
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
        revisions.append(
            ConfigRevision(
                revision_id=str(item.get("id") or item.get("sha") or f"REV-{idx:03d}"),
                source=parse_change_source(item.get("source")),
                object_kind=str(item.get("object_kind", "Config")),
                object_name=str(item.get("object_name") or item.get("path") or "unknown"),
                field_path=str(item.get("field") or item.get("field_path") or ""),
                previous_value=str(item.get("previous_value") or item.get("previous") or ""),
                current_value=str(item.get("current_value") or item.get("current") or ""),
                author=str(item.get("author", "unknown")),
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
