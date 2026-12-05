"""Restart and competing worker tests for the durable telemetry queue."""
from datetime import UTC, datetime
from pathlib import Path

import httpx
from app.adapters.telemetry.durable_spool import DurableSpool
from app.adapters.telemetry.otel_replayer import OTelReplayer
from app.core.domain.models import MetricSample, MetricSeries


def test_capacity_and_lease_fencing(tmp_path: Path) -> None:
    path = tmp_path / "queue.sqlite3"
    first, other = DurableSpool(path, 1), DurableSpool(path, 1)
    assert first.enqueue("a", "metrics", {"value": 1}) == "PENDING"
    assert other.enqueue("b", "metrics", {}) == "FULL"
    claimed = first.claim()
    assert claimed is not None
    assert other.claim() is None
    assert not other.finish("a", "wrong", True)
    assert first.finish("a", claimed[3], False)
    renewed = other.claim()
    assert renewed is not None and renewed[3] != claimed[3]
    assert not first.finish("a", claimed[3], True)
    assert other.finish("a", renewed[3], True)
    assert first.enqueue("a", "metrics", {"value": 1}) == "DONE"
    assert first.enqueue("b", "metrics", {}) == "PENDING"


async def test_restart_flushes_pending_and_deduplicates_ack(tmp_path: Path) -> None:
    path = tmp_path / "queue.sqlite3"
    now = datetime.now(UTC)
    series = MetricSeries("request_count", "payments", {}, {}, (MetricSample(now, 3),))
    available = False
    requests = 0

    def handler(_request: httpx.Request) -> httpx.Response:
        nonlocal requests
        requests += 1
        return httpx.Response(200 if available else 503, json={})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        first = OTelReplayer(client=client, spool_path=path)
        result = await first.replay_batch("a", sequence=1, metrics=[series])
        assert result.degraded and result.spooled_batches == 1
        available = True
        second = OTelReplayer(client=client, spool_path=path)
        assert await second.flush_spool() == 1
        third = OTelReplayer(client=client, spool_path=path)
        result = await third.replay_batch("a", sequence=1, metrics=[series])
        assert result.skipped_duplicates == 1 and not result.degraded
        assert requests == 2
