"""Pinned fixture ingestion; run-scoped evidence IDs and fail-closed data boundaries."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert

from app.adapters.fixtures.loader import ScenarioBundle, load_scenario_bundle
from app.adapters.storage.privacy_sanitizer import Denied, sanitize_for_purpose
from app.adapters.storage.repositories import Repositories
from app.core.domain.enums import Role
from app.core.domain.errors import InvalidInputError
from app.core.domain.models import to_utc

ROOT = Path(__file__).resolve().parents[3] / "fixtures"
SCENARIOS = {
    **{c: f"corrected/scenario-{c}.compact.json" for c in "ABCDEFGH"},
    **{c: f"advanced/scenario-{c}.json" for c in "IJKLMNOP"},
    **{f"variant-{name}": f"advanced/variants/{name}.json" for name in (
        "ambient-waypoint", "authorship-ambiguity", "gitops-flux-slow",
        "gitops-revert-conflict", "gitops-sync-window", "http2", "latency-queueing",
        "outlier-full", "outlier-partial", "stats-missing",
    )},
}


def load_pinned(case: str, run_id: str) -> tuple[ScenarioBundle, dict[str, Any]]:
    if case not in SCENARIOS:
        raise InvalidInputError(
            "Unsupported scenario", "Select A-P or a pinned variant; Q/R use isolated tests",
        )
    relative = SCENARIOS[case]
    path = ROOT / "official" / relative
    manifest = json.loads((ROOT / "PINNED_TREE.json").read_text())
    entry = next(x for x in manifest["tree"] if x["path"] == "fixtures/" + relative)
    if not path.is_file():
        raise InvalidInputError("Fixture unavailable", "Run make fixtures before starting API")
    raw = path.read_bytes()
    digest = hashlib.sha1(
        f"blob {len(raw)}\0".encode() + raw, usedforsecurity=False,
    ).hexdigest()
    if len(raw) != entry["size"] or digest != entry["sha"]:
        raise InvalidInputError("Fixture integrity mismatch", "Restore pinned original fixture")
    return load_scenario_bundle(path, run_id), json.loads(raw)


def evidence_id(run: str, kind: str, index: int) -> str:
    return f"{run}:{kind}:{index:06d}"


def safe_text(value: str) -> str:
    result = sanitize_for_purpose({"summary": value}, Role.SRE, "internal_ui", "fixture ingest")
    return "[restricted]" if isinstance(result, Denied) else value


def persist(repo: Repositories, case: str, bundle: ScenarioBundle,
            raw: dict[str, Any]) -> bool:
    run = bundle.run_id
    with repo.db.transaction() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:run))"), {"run": run})
        prior = conn.execute(text(
            "SELECT source_digest FROM fixture_runs WHERE run_id=:run"
        ), {"run": run}).scalar_one_or_none()
        if prior is not None:
            if prior != bundle.raw_digest:
                raise InvalidInputError("Run ID conflict", "Use a new replay run ID")
            return False
        known = {r["id"] for r in repo.list_on(conn, "services")}
        repo.insert_on(conn, "fixture_runs", {
            "run_id": run, "scenario_code": case, "adapter_mode": "fixture",
            "window_start": bundle.window_start, "window_end": bundle.window_end,
            "source_digest": bundle.raw_digest,
        })
        requests = [{
            "id": o.observation_id, "run_id": run, "raw_req_id": o.observation_id,
            "request_identity": o.request_id, "timestamp": o.timestamp, "route": o.route,
            "service": o.service, "is_known_service": o.service in known,
            "outcome": o.outcome, "attempt_number": o.attempt_number,
            "is_canary": o.is_canary, "mesh_rejected": o.mesh_rejected,
            "latency_ms": round(o.latency_ms), "merchant_id": None,
        } for o in bundle.requests]
        for offset in range(0, len(requests), 1000):
            conn.execute(insert(repo.table("request_observations")), requests[offset:offset+1000])
        index = 0
        metric_rows: list[dict[str, Any]] = []
        for m in bundle.metrics:
            for sample in m.samples:
                index += 1
                metric_rows.append({
                    "id": evidence_id(run, "MET", index), "run_id": run, "name": m.metric_name,
                    "labels": {**m.labels, "service": m.service},
                    "window_start": bundle.window_start, "window_end": sample.timestamp,
                    "value": sample.value,
                })
                if len(metric_rows) >= 1000:
                    conn.execute(insert(repo.table("metric_series")), metric_rows)
                    metric_rows.clear()
        if metric_rows:
            conn.execute(insert(repo.table("metric_series")), metric_rows)
        for i, log in enumerate(bundle.logs):
            repo.insert_on(conn, "log_lines", {
                "id": evidence_id(run, "LOG", i), "run_id": run, "timestamp": log.timestamp,
                "service": log.service, "level": log.level, "message": safe_text(log.message),
                "trace_id": log.trace_id, "request_id": log.request_id,
            })
        seen: set[tuple[str, str]] = set()
        for i, span in enumerate(bundle.traces):
            key = (span.trace_id, span.span_id)
            if not all(key) or key in seen:
                continue
            seen.add(key)
            kind = span.kind.removeprefix("SPAN_KIND_").upper()
            repo.insert_on(conn, "trace_spans", {
                "id": evidence_id(run, "SPAN", i), "run_id": run, "trace_id": span.trace_id,
                "span_id": span.span_id, "parent_span_id": span.parent_span_id,
                "service": span.service, "span_kind": kind if kind in {
                    "CLIENT", "SERVER", "INTERNAL"
                } else "INTERNAL",
                "status_code": span.http_status or 0, "started_at": span.start_time,
                "duration_ns": round(span.duration_ms * 1_000_000),
                "attributes": {"operation": span.operation, "otel_status": span.status_code},
            })
        originals = list(raw.get("config_revisions", [])) + list(raw.get("change_events", []))
        seen_revs: set[tuple[str, ...]] = set()
        for i, rev in enumerate(bundle.revisions):
            item = originals[i] if i < len(originals) else {}
            key_rev = (rev.source.value, rev.revision_id, rev.object_kind,
                       rev.object_name, rev.field_path)
            if key_rev in seen_revs:
                continue
            seen_revs.add(key_rev)
            if rev.source.value == "git" and not all(
                (item.get("repository") or item.get("repo"), item.get("path"),
                 item.get("commit_sha") or item.get("sha"), item.get("author"))
            ):
                # Do not manufacture mandatory Git provenance.
                continue
            repo.insert_on(conn, "config_revisions", {
                "id": evidence_id(run, "REV", i), "run_id": run, "external_id": rev.revision_id,
                "source_type": rev.source.value,
                "repository": item.get("repository") or item.get("repo"),
                "path": item.get("path"), "commit_sha": item.get("commit_sha") or item.get("sha"),
                "object_kind": rev.object_kind, "object_name": rev.object_name,
                "field": rev.field_path, "previous_value": safe_text(rev.previous_value),
                "current_value": safe_text(rev.current_value), "author": rev.author,
                "merger": rev.merger, "service_account": rev.service_account,
                "committed_at": rev.committed_at, "effective_at": rev.effective_sync_at,
                "synced_at": to_utc(item["synced_at"]) if item.get("synced_at") else None,
                "message": safe_text(str(item.get("message", ""))),
                "is_emergency": rev.is_emergency, "emergency_change_id": rev.emergency_id,
                "self_heal_enabled": rev.self_heal_managed,
            })
    return True
