"""Bounded reads of already collected, incident-scoped telemetry.

Raw log bodies, trace IDs and arbitrary queries never leave this boundary.
"""
from __future__ import annotations

from typing import Any

from app.adapters.reasoning.bounded import Tool
from app.core.domain.models import EvidenceBatch
from app.core.stages.advanced_evidence import deltas
from app.core.stages.failure_mechanisms import classify_failure


def mechanism_report(batches: tuple[EvidenceBatch, ...]) -> dict[str, Any]:
    signatures: set[tuple[str, str, str]] = set()
    for series in batches[0].metrics:
        labels = series.raw_labels
        code = labels.get("response_code", labels.get("http.response.status_code", ""))
        if not code.isdecimal():
            continue
        # Cumulative data must exhibit positive growth; a historical counter value
        # alone does not prove an active failure.
        values = [s.value for s in series.samples]
        active = (any(v > 0 for v in deltas(series)[0].values())
                  if series.labels.get("mu_sample_type") == "counter"
                  else any(v > 0 for v in values))
        if not active:
            continue
        result = classify_failure(int(code), labels.get("response_flags", "-"),
                                  labels.get("reporter", "unknown"))
        if result is not None:
            signatures.add((result.mechanism, result.reporter, result.origin))
    return {"signatures": [{"mechanism": m, "reporter": r, "origin": o}
                           for m, r, o in sorted(signatures)]}


def bind_read_tools(
    batches: tuple[EvidenceBatch, ...], observations: list[dict[str, Any]],
    candidates: list[dict[str, Any]], trace_aliases: dict[str, str],
) -> dict[str, Tool]:
    async def metrics(args: dict[str, Any]) -> dict[str, Any]:
        return {"observations": [o for o in observations if o["kind"] == "metric"][
                    :args.get("limit", 100)],
                "series_count": len(batches[0].metrics), "source": "collected scoped metrics"}

    async def logs(args: dict[str, Any]) -> dict[str, Any]:
        return {"observations": [o for o in observations if o["kind"] == "log"][
                    :args.get("limit", 100)],
                "log_count": len(batches[1].logs), "source": "collected scoped logs"}

    async def trace(args: dict[str, Any]) -> dict[str, Any]:
        trace_id = trace_aliases[args["trace_id"]]
        spans = [s for s in batches[2].traces if s.trace_id == trace_id]
        return {"span_count": len(spans), "failed_spans": sum(
            s.status_code in {"ERROR", "STATUS_CODE_ERROR"} or (s.http_status or 0) >= 500
            for s in spans), "source": "collected scoped trace"}

    async def changes(args: dict[str, Any]) -> dict[str, Any]:
        source = args.get("source")
        if source is not None and source not in {"git", "gitops", "k8s_audit", "feature_flag"}:
            raise ValueError("Unknown change source")
        return {"candidates": [{k: c[k] for k in (
            "candidate_id", "object_kind", "object_name", "field", "observed_diff",
            "source_type", "corroborated", "evidence_ids",
        )} for c in candidates if source is None or c["source_type"] == source],
                "source": "persisted incident change evidence"}

    return {"query_metrics": metrics, "query_logs": logs,
            "get_trace": trace, "list_changes": changes}
