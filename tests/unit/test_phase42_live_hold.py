"""Independent live hold contracts; only mocked read-only HTTP calls."""
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import httpx
import pytest
from app.adapters.git_remediation.live_verification import read_hold


@pytest.mark.parametrize("gap", [False, True])
def test_live_hold_requires_all_post_sync_samples(gap: bool) -> None:
    end = datetime(2026, 12, 5, 1, 0, tzinfo=UTC)
    start = end - timedelta(seconds=120)

    def respond(request: httpx.Request) -> httpx.Response:
        name = request.url.params["query"].split("{")[0]
        values = [str(i * 100) for i in range(5)]
        if name.endswith("failed_total"):
            values = ["0"] * 5
        if name.endswith("p99_ms"):
            values = ["40"] * 5
        points = [[int(start.timestamp()) + i * 30, v] for i, v in enumerate(values)]
        if gap:
            points.pop(2)
        return httpx.Response(200, json={"status": "success", "data": {
            "resultType": "matrix", "result": [{
                "metric": {"__name__": name, "service": "payments-api",
                           "namespace": "mu-demo-test"}, "values": points,
            }],
        }})

    with httpx.Client(base_url="https://example.invalid",
                      transport=httpx.MockTransport(respond)) as client:
        kwargs = {"service": "payments-api", "namespace": "mu-demo-test"}
        if gap:
            with pytest.raises(ValueError, match="Missing"):
                read_hold(client, **kwargs, synced_at=start, now=end, min_requests=100)
        else:
            hold = read_hold(client, **kwargs, synced_at=start, now=end, min_requests=100)
            assert hold.sli == hold.attempts_per_request == Decimal(1)
            assert hold.eligible == 400
            assert hold.p99_ms == Decimal(40)
            with pytest.raises(ValueError, match="not yet complete"):
                read_hold(client, **kwargs, synced_at=start + timedelta(seconds=1),
                          now=end, min_requests=100)
