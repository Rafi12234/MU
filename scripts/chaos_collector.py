"""Stop/restart the isolated CI collector and verify a buffered metric survives."""
from __future__ import annotations

import asyncio
import os
import subprocess
import time
import uuid
from datetime import UTC, datetime

import httpx

from app.adapters.telemetry import MetricSample, MetricSeries
from app.adapters.telemetry.otel_replayer import OTelReplayer
from scripts.smoke_telemetry import wait_for

COMPOSE = ["docker", "compose", "-f", "infra/compose/docker-compose.yml"]


async def exercise() -> None:
    if os.getenv("GITHUB_ACTIONS") != "true" and os.getenv("CHAOS_TEST_ALLOWED") != "true":
        raise RuntimeError("Only run on an isolated test stack with explicit opt-in")
    source = uuid.uuid4().hex
    name = "mu_collector_chaos_" + source
    metrics = [MetricSeries(name, "chaos-test", {}, {}, (MetricSample(datetime.now(UTC), 7),))]
    replayer = OTelReplayer("http://127.0.0.1:4318", max_retries=30, timeout_seconds=2)
    start = time.monotonic()
    try:
        subprocess.run([*COMPOSE, "stop", "collector"], check=True, timeout=60)
        result = await replayer.replay_batch(source, sequence=1, metrics=metrics)
        assert result.degraded and result.spooled_batches == 1
        assert result.accepted_metrics == 0
        assert any(g.gap_type == "COLLECTOR_OUTAGE" for g in result.gaps)
        async with httpx.AsyncClient(timeout=5) as client:
            response = await client.get("http://127.0.0.1:9090/-/ready")
            response.raise_for_status()
        print("PASS: collector stopped; replay gap recorded; Prometheus still ready", flush=True)
    finally:
        subprocess.run([*COMPOSE, "start", "collector"], check=True, timeout=60)
    deadline = time.monotonic() + 60
    flushed = 0
    while time.monotonic() < deadline:
        flushed += await replayer.flush_spool()
        if flushed:
            break
        await asyncio.sleep(2)
    assert flushed == 1, "Buffered metric did not recover"
    duplicate = await replayer.replay_batch(source, sequence=1, metrics=metrics)
    assert duplicate.skipped_duplicates == 1 and duplicate.accepted_metrics == 0
    with httpx.Client(timeout=5) as client:
        def observed() -> bool:
            rows = client.get("http://127.0.0.1:9090/api/v1/query",
                              params={"query": name}).raise_for_status().json()
            return any(float(r["value"][1]) == 7 for r in rows["data"]["result"])

        wait_for("recovered metric visible in Prometheus", observed, seconds=60)
    print(f"PASS: recovery + readback + duplicate suppression in "
          f"{time.monotonic()-start:.2f}s", flush=True)


if __name__ == "__main__":
    asyncio.run(exercise())
