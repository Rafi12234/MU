"""Bounded fixture twin snapshots derived from recorded requests and configuration."""
from __future__ import annotations

import hashlib
from typing import Any

from extensions.twin.simulator import Candidate, Snapshot
from sqlalchemy import select
from sqlalchemy.engine import Connection

from app.adapters.storage.repositories import Repositories
from app.adapters.storage.twin_store import CONNECTION_FIELDS, canonical


def from_observations(
    run: dict[str, Any], revision: dict[str, Any], target: str,
    rows: list[dict[str, Any]], *, shared_pool: bool = False,
) -> tuple[Snapshot, Candidate]:
    """Explicit assumptions prevent an uncalibrated forecast from returning PASS."""
    if run["adapter_mode"] != "fixture" or revision["field"] not in CONNECTION_FIELDS:
        raise ValueError("Unsupported modeled fixture revision")
    seconds = (run["window_end"] - run["window_start"]).total_seconds()
    if seconds <= 0 or not rows or len(rows) > 100000:
        raise ValueError("Missing or unbounded observed traffic")
    eligible = [
        row for row in rows
        if not row["is_canary"] and not row["mesh_rejected"] and row["attempt_number"] == 1
    ]
    unique = {row["request_identity"] or row["raw_req_id"]: row for row in eligible}
    if len(unique) < 10:
        raise ValueError("Insufficient unique observed requests")
    routes = sorted({row["route"] for row in unique.values()})
    if len(routes) != 1 and not shared_pool:
        raise ValueError("Snapshot must cover one unambiguous observed route")
    if shared_pool and (
        revision.get("object_kind") != "DestinationRule"
        or target != f'DestinationRule/{revision.get("object_name")}'
    ):
        raise ValueError("Shared pool snapshot requires the exact DestinationRule target")
    success = [float(row["latency_ms"]) / 1000 for row in unique.values()
               if row["outcome"] == "success" and row["latency_ms"] > 0]
    if not success:
        raise ValueError("No observed successful latency")
    current, previous = int(revision["current_value"]), int(revision["previous_value"])
    identity = hashlib.sha256(canonical([
        run["run_id"], run["source_digest"], revision["id"], target, shared_pool,
        [[key, row["id"], row["route"], row["latency_ms"], row["outcome"]]
         for key, row in sorted(unique.items())],
    ]).encode()).hexdigest()
    # These defaults are illustrative assumptions, not measured capacity or live inputs.
    snap = Snapshot(
        "SNAP-" + identity, revision["id"], target, len(unique) / seconds,
        current, 100, 50, sum(success) / len(success), 2.0,
        horizon_seconds=60, seeds=(11, 23, 37),
        assumptions=(
            "Successful end-to-end latency is a proxy for downstream service time",
            "Pending limit, downstream concurrency and timeout are illustrative defaults",
            "Retry limit is zero; observed retry load is not calibrated",
            "Arrival rate averages a recorded fixture window; not live traffic",
        ) + ((
            "Service-wide arrivals across observed routes approximate shared pool load; "
            "per-route downstream routing and pool occupancy are not calibrated",
        ) if shared_pool else ()),
    )
    snap.validate()
    candidate = Candidate(snap.digest(), snap.target_revision, target, "connections", previous)
    candidate.apply(snap)
    return snap, candidate


def load_snapshot(
    conn: Connection, repo: Repositories, incident: dict[str, Any], action: dict[str, Any],
) -> tuple[Snapshot, Candidate]:
    if action["action"] != "roll_back" or action["execution_state"] != "PROPOSED":
        raise ValueError("Only proposed modeled rollbacks are supported")
    run = repo.get_on(conn, "fixture_runs", run_id=incident["run_id"])
    revision = repo.get_on(conn, "config_revisions", id=action["args"].get("revision_id"))
    if revision["run_id"] != incident["run_id"]:
        raise ValueError("Revision not in the incident run")
    table = repo.table("request_observations")
    stmt = select(table).where(
        table.c.run_id == run["run_id"], table.c.service == incident["service_id"],
        table.c.timestamp >= run["window_start"], table.c.timestamp < run["window_end"],
    )
    route = action["args"].get("progressive_route")
    if route is not None:
        stmt = stmt.where(table.c.route == route)
    rows = conn.execute(stmt.order_by(table.c.id).limit(100001)).mappings()
    # Only a confirmed, exact non-progressive DestinationRule rollback may use the
    # service-wide arrival approximation. Route-specific plans keep strict isolation.
    cause = incident.get("attributed_cause") or {}
    shared_pool = (
        route is None and action["args"].get("progressive_step") is None
        and incident.get("decision_state") == "CONFIRMED"
        and cause.get("change_event") == revision["id"]
        and cause.get("field") == revision["field"]
        and cause.get("object_kind") == "DestinationRule"
        and cause.get("object_name") == revision.get("object_name")
        and action["target"] == f'DestinationRule/{revision.get("object_name")}'
    )
    return from_observations(
        run, revision, action["target"], [dict(row) for row in rows], shared_pool=shared_pool,
    )
