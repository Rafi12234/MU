"""Live LogQL LogQuery adapter with circuit breaker and bounded query load."""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

import httpx

from app.adapters.telemetry import (
    CircuitBreaker,
    EvidenceBatch,
    EvidenceGap,
    IncidentQueryBudget,
    LogLine,
    QueryRecord,
)
from app.adapters.telemetry.otel_replayer import normalize_attributes


class LokiLogAdapter:
    """Live LogQL adapter implementing the LogQuery port (R9)."""

    def __init__(
        self,
        base_url: str = "http://localhost:3100",
        *,
        budget: IncidentQueryBudget | None = None,
        breaker: CircuitBreaker | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._budget = budget or IncidentQueryBudget()
        self._breaker = breaker or CircuitBreaker()
        self._external_client = client

    def _build_url(self, logql: str, start: datetime, end: datetime) -> str:
        params = urlencode(
            {
                "query": logql,
                "start": str(int(start.timestamp() * 1_000_000_000)),
                "end": str(int(end.timestamp() * 1_000_000_000)),
            }
        )
        return f"{self._base_url}/loki/api/v1/query_range?{params}"

    async def _fetch_range(
        self, logql: str, start: datetime, end: datetime, limit: int
    ) -> dict[str, Any]:
        url = f"{self._base_url}/loki/api/v1/query_range"
        params = {
            "query": logql,
            "start": str(int(start.timestamp() * 1_000_000_000)),
            "end": str(int(end.timestamp() * 1_000_000_000)),
            "limit": str(limit),
        }
        timeout = self._budget.bounds.timeout_seconds
        if self._external_client is not None:
            resp = await self._external_client.get(url, params=params, timeout=timeout)
            resp.raise_for_status()
            return dict(resp.json())
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.get(url, params=params)
            resp.raise_for_status()
            return dict(resp.json())

    async def query(
        self,
        service: str,
        start: datetime,
        end: datetime,
        *,
        incident_id: str = "default",
        logql_override: str | None = None,
        limit: int = 500,
    ) -> EvidenceBatch:
        """Execute a bounded LogQL range query and return an EvidenceBatch."""
        logql = logql_override or f'{{service_name="{service}"}} | json'
        clickable_url = self._build_url(logql, start, end)

        window_err = self._budget.validate_window(start, end)
        if window_err is not None:
            qr = QueryRecord(
                backend="loki",
                query_text=logql,
                interval_start=start,
                interval_end=end,
                clickable_url=clickable_url,
                error=window_err,
            )
            return EvidenceBatch(
                queries=(qr,),
                gaps=(
                    EvidenceGap(
                        gap_type="QUERY_BUDGET_EXCEEDED",
                        backend="loki",
                        description=window_err,
                        degraded=True,
                    ),
                ),
                degraded=True,
            )

        if not self._budget.try_consume(incident_id):
            msg = f"Per-incident query budget exhausted for incident={incident_id}"
            qr = QueryRecord(
                backend="loki",
                query_text=logql,
                interval_start=start,
                interval_end=end,
                clickable_url=clickable_url,
                error=msg,
            )
            return EvidenceBatch(
                queries=(qr,),
                gaps=(
                    EvidenceGap(
                        gap_type="QUERY_BUDGET_EXCEEDED",
                        backend="loki",
                        description=msg,
                        degraded=True,
                    ),
                ),
                degraded=True,
            )

        if not self._breaker.allow_request():
            msg = "Loki circuit breaker is OPEN"
            qr = QueryRecord(
                backend="loki",
                query_text=logql,
                interval_start=start,
                interval_end=end,
                clickable_url=clickable_url,
                error=msg,
            )
            return EvidenceBatch(
                queries=(qr,),
                gaps=(
                    EvidenceGap(
                        gap_type="BACKEND_UNAVAILABLE",
                        backend="loki",
                        description=msg,
                        degraded=True,
                    ),
                ),
                degraded=True,
            )

        capped_limit = min(limit, self._budget.bounds.max_limit)
        t0 = time.monotonic()
        try:
            async with self._budget.semaphore:
                payload = await self._fetch_range(logql, start, end, capped_limit)
            self._breaker.record_success()
        except (httpx.HTTPError, ValueError) as exc:
            self._breaker.record_failure()
            elapsed = (time.monotonic() - t0) * 1000.0
            qr = QueryRecord(
                backend="loki",
                query_text=logql,
                interval_start=start,
                interval_end=end,
                clickable_url=clickable_url,
                error=str(exc),
                duration_ms=elapsed,
            )
            return EvidenceBatch(
                queries=(qr,),
                gaps=(
                    EvidenceGap(
                        gap_type="BACKEND_UNAVAILABLE",
                        backend="loki",
                        description=f"Loki query failed: {exc}",
                        degraded=True,
                    ),
                ),
                degraded=True,
            )

        elapsed = (time.monotonic() - t0) * 1000.0
        streams = payload.get("data", {}).get("result", [])
        lines: list[LogLine] = []
        result_ids: list[str] = []

        for stream in streams:
            raw_stream_labels = {str(k): str(v) for k, v in stream.get("stream", {}).items()}
            for ns_ts, raw_line in stream.get("values", []):
                if len(lines) >= capped_limit:
                    break
                ts = datetime.fromtimestamp(int(ns_ts) / 1_000_000_000, tz=UTC)
                parsed_body: dict[str, Any] = {}
                message = str(raw_line)
                try:
                    maybe = json.loads(raw_line)
                    if isinstance(maybe, dict):
                        parsed_body = maybe
                        message = str(maybe.get("message", raw_line))
                except json.JSONDecodeError:
                    pass

                raw_attrs = dict(raw_stream_labels)
                for k, v in parsed_body.items():
                    raw_attrs[str(k)] = str(v)
                norm_attrs = normalize_attributes(raw_attrs)
                trace_id = norm_attrs.get("trace_id") or norm_attrs.get("traceId")
                request_id = norm_attrs.get("x-request-id") or norm_attrs.get("request_id")
                level = norm_attrs.get("level", "INFO")
                svc = norm_attrs.get("service.name", norm_attrs.get("service_name", service))

                lines.append(
                    LogLine(
                        timestamp=ts,
                        service=svc,
                        level=level,
                        message=message,
                        trace_id=trace_id,
                        request_id=request_id,
                        attributes=norm_attrs,
                        raw_attributes=raw_attrs,
                    )
                )
                result_ids.append(f"{svc}:{ns_ts}")

        gaps: list[EvidenceGap] = []
        if not lines:
            gaps.append(
                EvidenceGap(
                    gap_type="EMPTY_RESULT",
                    backend="loki",
                    description=f"LogQL returned 0 lines for service={service}",
                    degraded=False,
                    recoverable=True,
                )
            )

        qr = QueryRecord(
            backend="loki",
            query_text=logql,
            interval_start=start,
            interval_end=end,
            clickable_url=clickable_url,
            result_ids=tuple(result_ids),
            duration_ms=elapsed,
        )
        return EvidenceBatch(
            logs=tuple(lines),
            queries=(qr,),
            gaps=tuple(gaps),
            degraded=False,
        )
