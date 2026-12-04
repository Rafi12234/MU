"""Live PromQL MetricsQuery adapter with circuit breaker and bounded query load."""

from __future__ import annotations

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
    MetricSample,
    MetricSeries,
    QueryRecord,
)
from app.adapters.telemetry.otel_replayer import normalize_attributes


class PrometheusMetricsAdapter:
    """Live PromQL adapter implementing the MetricsQuery port (R9)."""

    def __init__(
        self,
        base_url: str = "http://localhost:9090",
        *,
        budget: IncidentQueryBudget | None = None,
        breaker: CircuitBreaker | None = None,
        client: httpx.AsyncClient | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._budget = budget or IncidentQueryBudget()
        self._breaker = breaker or CircuitBreaker()
        self._external_client = client

    def _build_url(self, promql: str, start: datetime, end: datetime) -> str:
        params = urlencode(
            {
                "g0.expr": promql,
                "g0.range_input": f"{max(1, int((end - start).total_seconds() // 60))}m",
                "g0.tab": "0",
            }
        )
        return f"{self._base_url}/graph?{params}"

    async def _fetch_range(
        self, promql: str, start: datetime, end: datetime, step: str
    ) -> dict[str, Any]:
        url = f"{self._base_url}/api/v1/query_range"
        params = {
            "query": promql,
            "start": str(start.timestamp()),
            "end": str(end.timestamp()),
            "step": step,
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

    async def _fetch_exemplars(
        self, promql: str, start: datetime, end: datetime
    ) -> dict[tuple[str, float], str]:
        """Query /api/v1/query_exemplars and return {(service, timestamp): trace_id}."""
        url = f"{self._base_url}/api/v1/query_exemplars"
        params = {
            "query": promql,
            "start": str(start.timestamp()),
            "end": str(end.timestamp()),
        }
        timeout = self._budget.bounds.timeout_seconds
        try:
            if self._external_client is not None:
                resp = await self._external_client.get(url, params=params, timeout=timeout)
            else:
                async with httpx.AsyncClient(timeout=timeout) as client:
                    resp = await client.get(url, params=params)
            if resp.status_code != 200:
                return {}
            data = resp.json().get("data", [])
        except (httpx.HTTPError, ValueError):
            return {}

        exemplar_map: dict[tuple[str, float], str] = {}
        for item in data if isinstance(data, list) else []:
            labels = item.get("seriesLabels", {})
            svc = str(labels.get("service", ""))
            for ex in item.get("exemplars", []):
                ex_labels = ex.get("labels", {})
                trace_id = ex_labels.get("trace_id") or ex_labels.get("traceID")
                ts = ex.get("timestamp")
                if trace_id and ts is not None:
                    exemplar_map[(svc, float(ts))] = str(trace_id)
        return exemplar_map

    async def query(
        self,
        service: str,
        start: datetime,
        end: datetime,
        *,
        incident_id: str = "default",
        promql_override: str | None = None,
        limit: int = 1000,
    ) -> EvidenceBatch:
        """Execute a bounded PromQL range query and return an EvidenceBatch."""
        promql = promql_override or (
            f'sum by (service, status_code, response_flags) '
            f'(rate(http_requests_total{{service="{service}"}}[1m]))'
        )
        clickable_url = self._build_url(promql, start, end)

        window_err = self._budget.validate_window(start, end)
        if window_err is not None:
            qr = QueryRecord(
                backend="prometheus",
                query_text=promql,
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
                        backend="prometheus",
                        description=window_err,
                        degraded=True,
                    ),
                ),
                degraded=True,
            )

        if not self._budget.try_consume(incident_id):
            msg = f"Per-incident query budget exhausted for incident={incident_id}"
            qr = QueryRecord(
                backend="prometheus",
                query_text=promql,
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
                        backend="prometheus",
                        description=msg,
                        degraded=True,
                    ),
                ),
                degraded=True,
            )

        if not self._breaker.allow_request():
            msg = "Prometheus circuit breaker is OPEN"
            qr = QueryRecord(
                backend="prometheus",
                query_text=promql,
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
                        backend="prometheus",
                        description=msg,
                        degraded=True,
                    ),
                ),
                degraded=True,
            )

        t0 = time.monotonic()
        try:
            async with self._budget.semaphore:
                payload = await self._fetch_range(promql, start, end, step="60s")
            self._breaker.record_success()
        except (httpx.HTTPError, ValueError) as exc:
            self._breaker.record_failure()
            elapsed = (time.monotonic() - t0) * 1000.0
            qr = QueryRecord(
                backend="prometheus",
                query_text=promql,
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
                        backend="prometheus",
                        description=f"Prometheus query failed: {exc}",
                        degraded=True,
                    ),
                ),
                degraded=True,
            )

        elapsed = (time.monotonic() - t0) * 1000.0
        exemplar_map = await self._fetch_exemplars(promql, start, end)
        capped_limit = min(limit, self._budget.bounds.max_limit)
        raw_results = payload.get("data", {}).get("result", [])[:capped_limit]
        series_list: list[MetricSeries] = []
        result_ids: list[str] = []

        for idx, item in enumerate(raw_results):
            raw_labels = {str(k): str(v) for k, v in item.get("metric", {}).items()}
            norm_labels = normalize_attributes(raw_labels)
            metric_name = raw_labels.get("__name__", "http_requests_total")
            svc = raw_labels.get("service", service)
            samples = tuple(
                MetricSample(
                    timestamp=datetime.fromtimestamp(float(ts), tz=UTC),
                    value=float(val),
                    exemplar_trace_id=exemplar_map.get((svc, float(ts)))
                    or exemplar_map.get(("", float(ts))),
                )
                for ts, val in item.get("values", [])
            )
            series_list.append(
                MetricSeries(
                    metric_name=metric_name,
                    service=svc,
                    labels=norm_labels,
                    raw_labels=raw_labels,
                    samples=samples,
                )
            )
            result_ids.append(f"{metric_name}:{svc}:{idx}")

        gaps: list[EvidenceGap] = []
        if not series_list:
            gaps.append(
                EvidenceGap(
                    gap_type="EMPTY_RESULT",
                    backend="prometheus",
                    description=f"PromQL returned 0 series for service={service}",
                    degraded=False,
                    recoverable=True,
                )
            )

        qr = QueryRecord(
            backend="prometheus",
            query_text=promql,
            interval_start=start,
            interval_end=end,
            clickable_url=clickable_url,
            result_ids=tuple(result_ids),
            duration_ms=elapsed,
        )
        return EvidenceBatch(
            metrics=tuple(series_list),
            queries=(qr,),
            gaps=tuple(gaps),
            degraded=False,
        )
