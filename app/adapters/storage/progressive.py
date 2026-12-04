"""Explicit fixture partition planning; no inferred percentages or live writes."""
from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.engine import Connection

from app.adapters.storage.repositories import Repositories
from app.core.domain.errors import DomainError, InvalidInputError, InvalidStateTransitionError


def partitioned_revisions(
    conn: Connection, repo: Repositories, incident: dict[str, Any],
    ids: list[str], attributed_id: str,
) -> list[dict[str, Any]]:
    """Each partition requires stored metadata, linked revision and route errors."""
    if not 2 <= len(ids) <= 7 or len(set(ids)) != len(ids) or ids[0] != attributed_id:
        raise InvalidInputError("Invalid partition selection", "Select 2-7 exact linked revisions")
    run = repo.get_on(conn, "fixture_runs", run_id=incident["run_id"])
    if run["adapter_mode"] != "fixture" or incident["decision_state"] != "CONFIRMED":
        raise InvalidInputError("Progressive mode requires confirmed fixture scope",
                                "Use isolated fixture data and human attribution")
    links = repo.table("incident_observations")
    linked: Sequence[str] = conn.execute(select(links.c.observation_id).where(
        links.c.incident_id == incident["id"], links.c.observation_kind == "revision",
        links.c.observation_id.in_(ids),
    )).scalars().all()
    if set(linked) != set(ids):
        raise InvalidInputError("Unlinked partition revision", "Use independently linked evidence")
    requests = repo.table("request_observations")
    result: list[dict[str, Any]] = []
    routes: set[str] = set()
    targets: set[str] = set()
    group: str | None = None
    for identifier in ids:
        rev = repo.get_on(conn, "config_revisions", id=identifier)
        provenance = rev["provenance"]
        partition = (
            provenance.get("progressive_partition") if isinstance(provenance, dict) else None
        )
        if not isinstance(partition, dict):
            raise InvalidInputError("Partition metadata absent", "Do not infer a rollout scope")
        route, candidate_group = partition.get("route"), partition.get("group")
        if (
            rev["run_id"] != incident["run_id"] or rev["source_type"] != "k8s_audit"
            or rev["controller_type"] != "none" or rev["self_heal_enabled"]
            or rev["is_emergency"] or not rev["service_account"]
            or not isinstance(route, str) or not re.fullmatch(r"/[A-Za-z0-9_/-]{1,100}", route)
            or not isinstance(candidate_group, str)
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", candidate_group)
            or (group is not None and candidate_group != group)
            or not rev["previous_value"] or rev["previous_value"] == rev["current_value"]
        ):
            raise InvalidInputError("Unsupported partition", "Require exact non-Git fixture scope")
        target = f'{rev["object_kind"]}/{rev["object_name"]}'
        if route in routes or target in targets:
            raise InvalidInputError("Overlapping partitions", "Require distinct targets and routes")
        evidence = conn.execute(select(requests.c.id).join(
            links, links.c.observation_id == requests.c.id,
        ).where(
            links.c.incident_id == incident["id"], links.c.observation_kind == "request",
            requests.c.run_id == incident["run_id"], requests.c.service == incident["service_id"],
            requests.c.route == route, requests.c.outcome == "error",
            requests.c.attempt_number == 1, ~requests.c.is_canary, ~requests.c.mesh_rejected,
        ).limit(1)).scalar_one_or_none()
        if evidence is None:
            raise InvalidInputError("Partition lacks error evidence", "Link observed route errors")
        group = candidate_group
        routes.add(route)
        targets.add(target)
        result.append({**rev, "progressive_route": route})
    return result


def preceding_verified(
    conn: Connection, repo: Repositories, action: dict[str, Any],
) -> list[dict[str, Any]]:
    """Every earlier action has independently verified recovery; no skipped steps."""
    number = action["action_number"]
    table = repo.table("remediation_actions")
    previous = [dict(row) for row in conn.execute(select(table).where(
        table.c.plan_id == action["plan_id"], table.c.action_number < number,
    ).order_by(table.c.action_number)).mappings()]
    if len(previous) != number - 1:
        raise InvalidStateTransitionError("Missing earlier step", "Reload exact progressive plan")
    for row in previous:
        status = conn.execute(text("""
            SELECT v.verification_status FROM verifications v
            WHERE v.action_id=:id ORDER BY v.created_at DESC,v.id DESC LIMIT 1
        """), {"id": row["id"]}).scalar_one_or_none()
        checkpoint = conn.execute(text("""
            SELECT s.status FROM checkpoints c JOIN progress_steps s ON s.checkpoint_id=c.id
            WHERE c.action_id=:id
        """), {"id": row["id"]}).scalar_one_or_none()
        if row["execution_state"] != "EXECUTED" or status != "VERIFIED" or checkpoint != "VERIFIED":
            raise InvalidStateTransitionError("Earlier step not verified", "Hold scope expansion")
    return previous


def validate_partition_plan(
    conn: Connection, repo: Repositories, incident: dict[str, Any], action: dict[str, Any],
) -> list[dict[str, Any]]:
    """Revalidate all stored scope bindings before approval and new dispatch."""
    plans = repo.table("remediation_plans")
    latest: str = conn.execute(select(plans.c.id).where(
        plans.c.incident_id == incident["id"],
    ).order_by(plans.c.created_at.desc(), plans.c.id.desc()).limit(1)).scalar_one()
    if latest != action["plan_id"]:
        raise InvalidStateTransitionError("Stale progressive plan", "Use latest plan")
    table = repo.table("remediation_actions")
    rows = [dict(row) for row in conn.execute(select(table).where(
        table.c.plan_id == action["plan_id"],
    ).order_by(table.c.action_number)).mappings()]
    ids = [row["args"]["revision_id"] for row in rows]
    claim = incident["attributed_cause"] or {}
    revisions = partitioned_revisions(conn, repo, incident, ids, claim.get("change_event", ""))
    for index, (row, revision) in enumerate(zip(rows, revisions, strict=True), 1):
        args = row["args"]
        if (
            row["action_number"] != index or args.get("progressive_step") != index
            or args.get("progressive_route") != revision["progressive_route"]
            or row["target"] != f'{revision["object_kind"]}/{revision["object_name"]}'
            or args.get("field") != revision["field"]
            or args.get("previous_value") != revision["previous_value"]
            or args.get("current_value") != revision["current_value"]
            or row["action"] != "roll_back"
        ):
            raise InvalidStateTransitionError("Partition binding changed", "Replan exact scope")
    return preceding_verified(conn, repo, action)


def eligible_partitions(
    conn: Connection, repo: Repositories, incident: dict[str, Any],
) -> list[dict[str, str]]:
    """Return one exact stored group only if all its scopes pass plan validation."""
    claim = incident["attributed_cause"] or {}
    attributed = claim.get("change_event")
    if not attributed or incident["status"] not in {"ATTRIBUTED", "PLANNING"}:
        return []
    links = repo.table("incident_observations")
    revisions = repo.table("config_revisions")
    rows = conn.execute(select(revisions).join(
        links, links.c.observation_id == revisions.c.id,
    ).where(
        links.c.incident_id == incident["id"], links.c.observation_kind == "revision",
        revisions.c.run_id == incident["run_id"],
    ).order_by(revisions.c.id).limit(101)).mappings().all()
    if len(rows) > 100:
        return []
    group = None
    for row in rows:
        provenance = row["provenance"]
        partition = (
            provenance.get("progressive_partition") if isinstance(provenance, dict) else None
        )
        if row["id"] == attributed and isinstance(partition, dict):
            group = partition.get("group")
    if not isinstance(group, str):
        return []
    ids = [attributed]
    for row in rows:
        provenance = row["provenance"]
        partition = (
            provenance.get("progressive_partition") if isinstance(provenance, dict) else None
        )
        if row["id"] != attributed and isinstance(partition, dict) and (
            partition.get("group") == group
        ):
            ids.append(row["id"])
    try:
        selected = partitioned_revisions(conn, repo, incident, ids, attributed)
    except DomainError:
        return []
    return [{"revision_id": row["id"], "route": row["progressive_route"],
             "target": f'{row["object_kind"]}/{row["object_name"]}'} for row in selected]
