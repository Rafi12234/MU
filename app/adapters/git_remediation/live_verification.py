"""Independent HTTPS demo metrics readback; never uses the fixture replay collector."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from urllib.parse import urlsplit

import httpx

from app.adapters.git_remediation.config import GitOpsConfig


@dataclass(frozen=True, slots=True)
class LiveHold:
    start: datetime
    end: datetime
    sli: Decimal
    attempts_per_request: Decimal
    eligible: int
    p99_ms: Decimal
    queries: tuple[str, ...]


def read_hold(
    client: httpx.Client, *, service: str, namespace: str, synced_at: datetime,
    now: datetime, min_requests: int,
) -> LiveHold:
    """Demand full adjacent 30-second samples and positive traffic in the entire hold."""
    if not re.fullmatch(r"[a-zA-Z0-9_.-]{1,100}", service):
        raise ValueError("Invalid service identity")
    if not re.fullmatch(r"mu-demo-[a-z0-9-]{1,48}", namespace):
        raise ValueError("Invalid demo scope")
    end = datetime.fromtimestamp(int(now.timestamp()) // 30 * 30, UTC)
    start = end - timedelta(seconds=120)
    if start < synced_at:
        raise ValueError("Independent post-sync hold not yet complete")
    label = f'namespace="{namespace}",service="{service}"'
    queries = tuple(
        f"{name}{{{label}}}" for name in (
            "mu_demo_edge_eligible_total", "mu_demo_edge_failed_total",
            "mu_demo_edge_attempts_total", "mu_demo_edge_p99_ms",
        )
    )
    series: list[list[Decimal]] = []
    stamps = [int(start.timestamp()) + i * 30 for i in range(5)]
    for query in queries:
        reply = client.get("/api/v1/query_range", params={
            "query": query, "start": stamps[0], "end": stamps[-1], "step": 30,
        })
        reply.raise_for_status()
        body = reply.json()
        if body.get("status") != "success" or body.get("warnings"):
            raise ValueError("Independent source unavailable or incomplete")
        data = body["data"]
        if data["resultType"] != "matrix" or len(data["result"]) != 1:
            raise ValueError("Expected exactly one authoritative edge series")
        result = data["result"][0]
        labels = result["metric"]
        if (labels.get("namespace") != namespace or labels.get("service") != service
                or labels.get("__name__") != query.split("{")[0]):
            raise ValueError("Unexpected metric scope")
        values = result["values"]
        if [v[0] for v in values] != stamps:
            raise ValueError("Missing, stale or duplicate hold sample")
        try:
            samples = [Decimal(v[1]) for v in values]
        except (InvalidOperation, TypeError, IndexError) as exc:
            raise ValueError("Invalid sample") from exc
        if any(not v.is_finite() or v < 0 for v in samples):
            raise ValueError("Invalid observed counter or latency")
        series.append(samples)
    eligible, failed, attempts, latency = series
    if any(v != v.to_integral_value() for seq in series[:3] for v in seq):
        raise ValueError("Fractional request counter")
    for i in range(1, 5):
        n, bad, load = (s[i] - s[i-1] for s in (eligible, failed, attempts))
        if n <= 0 or bad < 0 or bad > n or load < n:
            raise ValueError("Reset, missing traffic or incompatible edge counters")
    n, bad, load = (s[-1] - s[0] for s in (eligible, failed, attempts))
    if n < min_requests:
        raise ValueError("Low traffic hold")
    return LiveHold(start, end, (n-bad)/n, load/n, int(n), max(latency), queries)


def metrics_client(config: GitOpsConfig) -> httpx.Client:
    url = os.getenv("GITOPS_VERIFY_PROMETHEUS_URL", "").rstrip("/")
    parsed = urlsplit(url)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username
            or parsed.password or parsed.path or parsed.query or parsed.fragment
            or url == config.controller_url
            or url == os.getenv("PROMETHEUS_URL", "").rstrip("/")):
        raise ValueError("Dedicated independent HTTPS verification metrics origin required")
    return httpx.Client(base_url=url, timeout=5, trust_env=False, follow_redirects=False)
