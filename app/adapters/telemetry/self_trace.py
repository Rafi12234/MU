"""Privacy-safe platform self telemetry; no prompts, URLs, IDs or request bodies."""
from __future__ import annotations

import os
import sqlite3
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime
from pathlib import Path

from app.adapters.telemetry.durable_spool import DurableSpool
from app.adapters.telemetry.otlp_payloads import build_otlp_log_payload, build_otlp_trace_payload
from app.core.domain.models import LogLine, TraceSpan

OPERATIONS = frozenset({
    "api.request", "stage.observe", "stage.ingest", "stage.correlate",
    "stage.reason", "stage.plan", "stage.approve", "stage.execute", "stage.verify",
    "stage.close", "reasoning.llm", "tool.query_metrics", "tool.query_logs",
    "tool.get_trace", "tool.list_changes", "worker.tick", "stage.adversarial",
})
_current: ContextVar[tuple[str, str] | None] = ContextVar("self_trace", default=None)


def enabled() -> bool:
    return os.getenv("OTEL_SELF_ENABLED") == "true" and bool(os.getenv("OTEL_REPLAY_SPOOL_PATH"))


@contextmanager
def stage(operation: str) -> Iterator[None]:
    """Record a local span and structured completion log; exporter outages never block work."""
    if operation not in OPERATIONS or not enabled():
        yield
        return
    parent = _current.get()
    trace_id = parent[0] if parent else uuid.uuid4().hex
    span_id = uuid.uuid4().hex[:16]
    token = _current.set((trace_id, span_id))
    started = datetime.now(UTC)
    clock = time.monotonic()
    failed = False
    try:
        yield
    except BaseException:
        failed = True
        raise
    finally:
        _current.reset(token)
        elapsed = (time.monotonic() - clock) * 1000
        service = "cha-bagan-ops"
        status = "ERROR" if failed else "OK"
        span = TraceSpan(
            trace_id, span_id, parent[1] if parent else None, service, operation,
            "INTERNAL", status, None, started, elapsed,
        )
        log = LogLine(
            datetime.now(UTC), service, "ERROR" if failed else "INFO",
            "Platform stage failed" if failed else "Platform stage completed",
            trace_id=trace_id, attributes={"stage": operation, "outcome": status},
        )
        try:
            queue = DurableSpool(Path(os.environ["OTEL_REPLAY_SPOOL_PATH"]))
            queue.enqueue("self-span-" + span_id, "traces", build_otlp_trace_payload(span))
            queue.enqueue("self-log-" + span_id, "logs", build_otlp_log_payload(log))
        except (OSError, sqlite3.Error, ValueError, KeyError):
            # An unavailable telemetry volume must not change incident decisions.
            pass
