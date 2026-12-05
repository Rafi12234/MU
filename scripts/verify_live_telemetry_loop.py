"""End-to-end live telemetry simulation: OTel Collector -> Prometheus, Loki, Tempo -> App adapters.

Run while Docker Compose (collector, metrics, logs, traces) is up:
    uv run python scripts/verify_live_telemetry_loop.py
"""
from __future__ import annotations

import asyncio
import json
import os
import secrets
import time
from datetime import UTC, datetime, timedelta

import httpx
from app.adapters.telemetry.loki_adapter import LokiLogAdapter
from app.adapters.telemetry.prometheus_adapter import PrometheusMetricsAdapter
from app.adapters.telemetry.tempo_adapter import TempoTraceAdapter

OTLP_HTTP = os.getenv("OTEL_HTTP_ENDPOINT", "http://127.0.0.1:4318").rstrip("/")
PROM_URL = os.getenv("PROMETHEUS_URL", "http://127.0.0.1:9090").rstrip("/")
LOKI_URL = os.getenv("LOKI_URL", "http://127.0.0.1:3100").rstrip("/")
TEMPO_URL = os.getenv("TEMPO_URL", "http://127.0.0.1:3200").rstrip("/")
SERVICE = "payments-api"


async def push_live_failure_signals(client: httpx.AsyncClient) -> str:
    """Emit synchronized 503 failure signals (metric, log, trace) via OTel Collector."""
    now = datetime.now(UTC)
    t1_ns = str(int((now - timedelta(seconds=20)).timestamp() * 1_000_000_000))
    t2_ns = str(int(now.timestamp() * 1_000_000_000))
    trace_id = secrets.token_hex(16)
    span_id = secrets.token_hex(8)

    # 1. Metric -> Prometheus (2 cumulative points 20s apart so rate(...[1m]) > 0)
    metric_payload = {
        "resourceMetrics": [{
            "resource": {"attributes": [
                {"key": "service.name", "value": {"stringValue": SERVICE}},
            ]},
            "scopeMetrics": [{
                "metrics": [{
                    "name": "http_requests_total",
                    "sum": {
                        "aggregationTemporality": 2,
                        "isMonotonic": True,
                        "dataPoints": [
                            {
                                "startTimeUnixNano": t1_ns,
                                "timeUnixNano": t1_ns,
                                "asInt": "100",
                                "attributes": [
                                    {"key": "service", "value": {"stringValue": SERVICE}},
                                    {"key": "status_code", "value": {"stringValue": "503"}},
                                    {"key": "response_flags", "value": {"stringValue": "UO"}},
                                ],
                            },
                            {
                                "startTimeUnixNano": t1_ns,
                                "timeUnixNano": t2_ns,
                                "asInt": "240",
                                "attributes": [
                                    {"key": "service", "value": {"stringValue": SERVICE}},
                                    {"key": "status_code", "value": {"stringValue": "503"}},
                                    {"key": "response_flags", "value": {"stringValue": "UO"}},
                                ],
                            },
                        ],
                    },
                }],
            }],
        }],
    }

    # 2. JSON Log -> Loki (matches LokiLogAdapter's `{service_name="payments-api"} | json`)
    log_body = json.dumps({
        "level": "ERROR",
        "message": "upstream_reset_before_response_started #pending_overflow",
        "route": "/v1/payments/authorize",
        "status_code": 503,
        "response_flags": "UO",
        "cluster": "outbound|8080||ledger-service.payments.svc.cluster.local",
        "trace_id": trace_id,
    })
    log_payload = {
        "resourceLogs": [{
            "resource": {"attributes": [
                {"key": "service.name", "value": {"stringValue": SERVICE}},
            ]},
            "scopeLogs": [{
                "logRecords": [{
                    "timeUnixNano": t2_ns,
                    "severityText": "ERROR",
                    "body": {"stringValue": log_body},
                    "traceId": trace_id,
                    "spanId": span_id,
                    "attributes": [
                        {"key": "http.response.status_code", "value": {"intValue": "503"}},
                    ],
                }],
            }],
        }],
    }

    # 3. Error Trace Span -> Tempo (retained by tail_sampling retain-errors policy)
    span_start_ns = str(int((now - timedelta(milliseconds=650)).timestamp() * 1_000_000_000))
    trace_payload = {
        "resourceSpans": [{
            "resource": {"attributes": [
                {"key": "service.name", "value": {"stringValue": SERVICE}},
            ]},
            "scopeSpans": [{
                "spans": [{
                    "traceId": trace_id,
                    "spanId": span_id,
                    "name": "POST /v1/payments/authorize",
                    "kind": 3,  # CLIENT
                    "startTimeUnixNano": span_start_ns,
                    "endTimeUnixNano": t2_ns,
                    "status": {"code": 2, "message": "upstream_reset_before_response_started"},
                    "attributes": [
                        {"key": "http.response.status_code", "value": {"intValue": "503"}},
                        {"key": "server.address", "value": {"stringValue": "ledger-service"}},
                    ],
                }],
            }],
        }],
    }

    for kind, path, payload in (
        ("metrics", "/v1/metrics", metric_payload),
        ("logs", "/v1/logs", log_payload),
        ("traces", "/v1/traces", trace_payload),
    ):
        resp = await client.post(f"{OTLP_HTTP}{path}", json=payload)
        resp.raise_for_status()
        print(f"[OTel -> {kind:7s}] HTTP {resp.status_code} accepted")
    return trace_id


async def main() -> None:
    async with httpx.AsyncClient(timeout=10.0) as client:
        trace_id = await push_live_failure_signals(client)

    print("Waiting 8s for OTel tail_sampling (5s) + batch flush into Prometheus/Loki/Tempo...")
    await asyncio.sleep(8)

    end = datetime.now(UTC) + timedelta(seconds=30)
    start = end - timedelta(minutes=5)
    inc_id = f"SIM-{int(time.time())}"

    prom_batch, loki_batch, tempo_batch = await asyncio.gather(
        PrometheusMetricsAdapter(PROM_URL).query(SERVICE, start, end, incident_id=inc_id),
        LokiLogAdapter(LOKI_URL).query(SERVICE, start, end, incident_id=inc_id),
        TempoTraceAdapter(TEMPO_URL).query(SERVICE, start, end, incident_id=inc_id),
    )

    print("\n=== LIVE EVIDENCE RECEIVED BY APP ADAPTERS ===")
    print(
        f"1. PrometheusMetricsAdapter -> {len(prom_batch.metrics)} series "
        f"| degraded={prom_batch.degraded}"
    )
    for q in prom_batch.queries:
        print(f"   PromQL:  {q.query_text}")
        print(f"   URL:     {q.clickable_url}")
    if prom_batch.metrics:
        s0 = prom_batch.metrics[0]
        print(f"   Sample:  labels={s0.labels} points={len(s0.samples)}")
    elif prom_batch.gaps:
        print(f"   Gaps:    {[g.description for g in prom_batch.gaps]}")

    print(
        f"\n2. LokiLogAdapter           -> {len(loki_batch.logs)} logs   "
        f"| degraded={loki_batch.degraded}"
    )
    for q in loki_batch.queries:
        print(f"   LogQL:   {q.query_text}")
        print(f"   URL:     {q.clickable_url}")
    if loki_batch.logs:
        l0 = loki_batch.logs[0]
        print(f"   Sample:  level={l0.level} msg={l0.message[:100]}")
    elif loki_batch.gaps:
        print(f"   Gaps:    {[g.description for g in loki_batch.gaps]}")

    print(
        f"\n3. TempoTraceAdapter        -> {len(tempo_batch.traces)} spans  "
        f"| degraded={tempo_batch.degraded}"
    )
    for q in tempo_batch.queries:
        print(f"   TraceQL: {q.query_text}")
        print(f"   URL:     {q.clickable_url}")
    if tempo_batch.traces:
        t0 = tempo_batch.traces[0]
        print(f"   Sample:  trace_id={t0.trace_id} op={t0.operation} status={t0.status_code}")
    elif tempo_batch.gaps:
        print(f"   Gaps:    {[g.description for g in tempo_batch.gaps]}")

    print(f"\nPushed trace_id for Grafana Explore -> Tempo: {trace_id}")


if __name__ == "__main__":
    asyncio.run(main())
