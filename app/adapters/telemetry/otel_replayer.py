"""OpenTelemetry fixture replayer with idempotent watermarks, bounded spool, and fault detection."""

from __future__ import annotations

import hashlib
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from app.adapters.telemetry import (
    EvidenceGap,
    LogLine,
    MetricSeries,
    TraceSpan,
)
from app.adapters.telemetry.durable_spool import DurableSpool
from app.adapters.telemetry.otlp_payloads import (
    build_otlp_log_payload,
    build_otlp_metric_payload,
    build_otlp_trace_payload,
    histogram_payload,
    is_valid_traceparent,
    normalize_attributes,
)
from app.adapters.telemetry.otlp_payloads import (
    detect_signal_faults as _detect_signal_faults,
)

__all__ = [
    "OTelReplayer",
    "ReplayResult",
    "ReplayWatermark",
    "is_valid_traceparent",
    "normalize_attributes",
]


@dataclass(frozen=True, slots=True)
class ReplayWatermark:
    """Tracks replay progress per source to prevent double-counting on resume."""

    source_id: str
    last_sequence: int
    last_timestamp: datetime
    dedup_keys_count: int


@dataclass(frozen=True, slots=True)
class ReplayResult:
    """Outcome of replaying telemetry signals through the OTel Collector."""

    source_id: str
    accepted_metrics: int
    accepted_logs: int
    accepted_traces: int
    skipped_duplicates: int
    spooled_batches: int
    degraded: bool
    gaps: tuple[EvidenceGap, ...] = ()
    watermark: ReplayWatermark | None = None


@dataclass(slots=True)
class _SpooledPayload:
    signal_type: str
    dedup_key: str
    payload: dict[str, Any]
    attempts: int = 0


class OTelReplayer:
    """Idempotent OTLP HTTP replayer with bounded retry spool and fault detection (R7)."""

    def __init__(
        self,
        otlp_http_endpoint: str = "http://localhost:4318",
        *,
        max_spool_size: int = 100,
        max_retries: int = 3,
        timeout_seconds: float = 5.0,
        client: httpx.AsyncClient | None = None,
        spool_path: Path | None = None,
    ) -> None:
        self._endpoint = otlp_http_endpoint.rstrip("/")
        self._max_spool_size = max_spool_size
        self._max_retries = max_retries
        self._timeout = timeout_seconds
        self._external_client = client
        self._durable = DurableSpool(spool_path) if spool_path is not None else None
        self._seen_keys: set[str] = set()
        self._watermarks: dict[str, ReplayWatermark] = {}
        self._spool: deque[_SpooledPayload] = deque(maxlen=max_spool_size)
        self._outage_started_at: datetime | None = None

    @staticmethod
    def compute_dedup_key(source_id: str, signal_type: str, record_id: str) -> str:
        """Compute deterministic deduplication key."""
        raw = f"{source_id}:{signal_type}:{record_id}".encode()
        return hashlib.sha256(raw).hexdigest()

    def get_watermark(self, source_id: str) -> ReplayWatermark | None:
        """Return current watermark for a replay source."""
        return self._watermarks.get(source_id)

    def detect_signal_faults(
        self,
        *,
        metrics: Sequence[MetricSeries] = (),
        logs: Sequence[LogLine] = (),
        traces: Sequence[TraceSpan] = (),
        traceparents: Sequence[str] = (),
        expected_exemplars: bool = False,
    ) -> list[EvidenceGap]:
        """Detect broken traceparent, split tail sampler, and dropped exemplars."""
        _ = logs
        return _detect_signal_faults(
            metrics=metrics,
            traces=traces,
            traceparents=traceparents,
            expected_exemplars=expected_exemplars,
        )

    async def _post_otlp(self, path: str, payload: dict[str, Any]) -> tuple[bool, str | None]:
        """Send OTLP JSON payload to Collector HTTP endpoint."""
        url = f"{self._endpoint}{path}"
        if self._external_client is not None:
            try:
                resp = await self._external_client.post(url, json=payload, timeout=self._timeout)
                if resp.status_code >= 400:
                    return False, f"OTLP HTTP {resp.status_code}"
                return True, None
            except httpx.HTTPError as exc:
                return False, str(exc)

        async with httpx.AsyncClient(timeout=self._timeout) as client:
            try:
                resp = await client.post(url, json=payload)
                if resp.status_code >= 400:
                    return False, f"OTLP HTTP {resp.status_code}"
                return True, None
            except httpx.HTTPError as exc:
                return False, str(exc)

    async def replay_batch(
        self,
        source_id: str,
        *,
        sequence: int,
        metrics: Sequence[MetricSeries] = (),
        logs: Sequence[LogLine] = (),
        traces: Sequence[TraceSpan] = (),
        traceparents: Sequence[str] = (),
        expected_exemplars: bool = False,
        now: datetime | None = None,
    ) -> ReplayResult:
        """Replay a batch idempotently through OTel Collector with bounded spool fallback."""
        current_time = now or datetime.now(UTC)
        metrics_list = list(metrics)
        logs_list = list(logs)
        traces_list = list(traces)

        gaps = self.detect_signal_faults(
            metrics=metrics_list,
            logs=logs_list,
            traces=traces_list,
            traceparents=traceparents,
            expected_exemplars=expected_exemplars,
        )

        skipped = 0
        accepted_m = 0
        accepted_l = 0
        accepted_t = 0
        spooled = 0

        items: list[tuple[str, str, dict[str, Any]]] = []
        histograms: dict[tuple[str, str, tuple[tuple[str, str], ...]], list[MetricSeries]] = {}
        for idx, m in enumerate(metrics_list):
            if m.metric_name.endswith("_bucket") and "le" in m.labels:
                group = (m.metric_name, m.service, tuple(sorted(
                    (k, v) for k, v in m.labels.items() if k != "le"
                )))
                histograms.setdefault(group, []).append(m)
                continue
            rec_id = f"{sequence}:m:{m.metric_name}:{m.service}:{idx}"
            key = self.compute_dedup_key(source_id, "metrics", rec_id)
            if key in self._seen_keys:
                skipped += 1
                continue
            try:
                items.append(("metrics", key, build_otlp_metric_payload(m, source_id)))
            except ValueError:
                gaps.append(EvidenceGap("INVALID_COUNTER", "otel-collector",
                                        "Invalid cumulative sample omitted", recoverable=False))
        for group, buckets in sorted(histograms.items()):
            key = self.compute_dedup_key(source_id, "metrics", f"{sequence}:hist:{group}")
            if key in self._seen_keys:
                skipped += 1
                continue
            try:
                items.append(("metrics", key, histogram_payload(buckets)))
            except ValueError:
                gaps.append(EvidenceGap("INCOMPLETE_HISTOGRAM", "otel-collector",
                                        "Incoherent histogram omitted", recoverable=False))

        for idx, log in enumerate(logs_list):
            rec_id = f"{sequence}:l:{log.service}:{log.timestamp.isoformat()}:{idx}"
            key = self.compute_dedup_key(source_id, "logs", rec_id)
            if key in self._seen_keys:
                skipped += 1
                continue
            items.append(("logs", key, build_otlp_log_payload(log, source_id)))

        for span in traces_list:
            rec_id = f"{span.trace_id}:{span.span_id}"
            key = self.compute_dedup_key(source_id, "traces", rec_id)
            if key in self._seen_keys:
                skipped += 1
                continue
            items.append(("traces", key, build_otlp_trace_payload(span, source_id)))

        collector_failed = False
        for sig, key, payload in items:
            if self._durable is not None:
                state = self._durable.enqueue(key, sig, payload)
                if state == "DONE":
                    skipped += 1
                    continue
                if state == "FULL":
                    collector_failed = True
                    gaps.append(EvidenceGap(
                        "SPOOL_FULL", "otel-collector", "Durable queue capacity exceeded",
                        recoverable=False,
                    ))
                    continue
                item = self._durable.claim(key)
                if item is None:
                    collector_failed = True
                    spooled += 1
                    continue
                _, _, payload, lease = item
                ok, err = await self._post_otlp(f"/v1/{sig}", payload)
                ok = self._durable.finish(key, lease, ok) and ok
            else:
                ok, err = await self._post_otlp(f"/v1/{sig}", payload)
            if ok:
                self._seen_keys.add(key)
                self._outage_started_at = None
                if sig == "metrics":
                    accepted_m += 1
                elif sig == "logs":
                    accepted_l += 1
                else:
                    accepted_t += 1
            else:
                collector_failed = True
                if self._outage_started_at is None:
                    self._outage_started_at = current_time
                if self._durable is None:
                    self._spool.append(
                        _SpooledPayload(signal_type=sig, dedup_key=key, payload=payload, attempts=1)
                    )
                spooled += 1
                outage_seconds = (current_time - self._outage_started_at).total_seconds()
                gaps.append(
                    EvidenceGap(
                        gap_type="COLLECTOR_OUTAGE",
                        backend="otel-collector",
                        description=(
                            f"OTel Collector unreachable ({err}); spooled {sig} "
                            f"(outage_duration={outage_seconds:.0f}s)"
                        ),
                        degraded=True,
                        recoverable=outage_seconds < 90.0,
                    )
                )

        watermark = ReplayWatermark(
            source_id=source_id,
            last_sequence=max(sequence, self._watermarks[source_id].last_sequence)
            if source_id in self._watermarks
            else sequence,
            last_timestamp=current_time,
            dedup_keys_count=len(self._seen_keys),
        )
        self._watermarks[source_id] = watermark

        return ReplayResult(
            source_id=source_id,
            accepted_metrics=accepted_m,
            accepted_logs=accepted_l,
            accepted_traces=accepted_t,
            skipped_duplicates=skipped,
            spooled_batches=spooled,
            degraded=collector_failed or bool(gaps),
            gaps=tuple(gaps),
            watermark=watermark,
        )

    async def flush_spool(self) -> int:
        """Retry spooled payloads up to max_retries; return count flushed."""
        flushed = 0
        if self._durable is not None:
            # Bound each drain; stop on the first failure to avoid a tight retry loop.
            for _ in range(self._max_spool_size):
                claimed = self._durable.claim()
                if claimed is None:
                    break
                key, signal, payload, lease = claimed
                ok, _ = await self._post_otlp(f"/v1/{signal}", payload)
                if not self._durable.finish(key, lease, ok) or not ok:
                    break
                flushed += 1
            return flushed
        remaining: deque[_SpooledPayload] = deque(maxlen=self._max_spool_size)
        while self._spool:
            item = self._spool.popleft()
            if item.dedup_key in self._seen_keys:
                continue
            ok, _ = await self._post_otlp(f"/v1/{item.signal_type}", item.payload)
            if ok:
                self._seen_keys.add(item.dedup_key)
                flushed += 1
            elif item.attempts < self._max_retries:
                item.attempts += 1
                remaining.append(item)
        self._spool = remaining
        return flushed
