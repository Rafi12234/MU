"""Bounded process metrics with no request identifiers, secrets or body labels."""
from __future__ import annotations

import threading
import time
from collections.abc import Awaitable, Callable

from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse, Response

from app.adapters.telemetry.self_trace import stage


class RequestMetrics:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.total = 0
        self.errors = 0
        self.duration = 0.0

    def record(self, status: int, seconds: float) -> None:
        with self.lock:
            self.total += 1
            self.errors += int(status >= 500)
            self.duration += seconds

    def render(self) -> str:
        with self.lock:
            return (
                "# TYPE mu_api_requests_total counter\n"
                f"mu_api_requests_total {self.total}\n"
                "# TYPE mu_api_errors_total counter\n"
                f"mu_api_errors_total {self.errors}\n"
                "# TYPE mu_api_request_seconds_sum counter\n"
                f"mu_api_request_seconds_sum {self.duration}\n"
            )


def install_metrics(app: FastAPI) -> None:
    metrics = RequestMetrics()

    @app.middleware("http")
    async def count(
        request: Request, call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        if request.url.path in {"/metrics", "/health/live", "/health/ready"}:
            return await call_next(request)
        start = time.monotonic()
        status = 500
        try:
            path = request.url.path
            # Only a fixed, allowlisted operation label enters platform telemetry.
            stages = {
                "plans": "stage.plan", "approvals": "stage.approve",
                "actions": "stage.execute", "verification": "stage.verify",
                "closure": "stage.close",
            }
            operation = stages.get(path.rsplit("/", 1)[-1], "api.request")
            with stage(operation):
                response = await call_next(request)
            status = response.status_code
            return response
        finally:
            metrics.record(status, time.monotonic() - start)

    @app.get("/metrics", include_in_schema=False)
    def scrape() -> PlainTextResponse:
        return PlainTextResponse(metrics.render(), media_type="text/plain; version=0.0.4")
