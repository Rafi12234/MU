"""Verification derives both dimensions from persisted evidence, not client claims."""
from __future__ import annotations

import math
import os
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import httpx
from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import select, text, update
from sqlalchemy.engine import Connection

from app.adapters.git_remediation.config import GitOpsConfig
from app.adapters.git_remediation.github_saga import GitHubSaga, clients
from app.adapters.git_remediation.live_verification import metrics_client, read_hold
from app.adapters.storage.checkpoint_store import mark_verified_on
from app.adapters.storage.progressive import preceding_verified
from app.adapters.storage.repositories import Repositories
from app.api.auth import CurrentPrincipal
from app.api.routes.commands import Command, action_from, locked, new_id, require_actor, transition
from app.api.routes.read import State, event_on
from app.core.domain.enums import ChangeSource, HistoryEventType
from app.core.domain.errors import (
    InvalidInputError,
    InvalidStateTransitionError,
    VerificationRequiredError,
)
from app.core.stages.verify import verify_recovery
from app.extension_flags import load_b15_flags

router = APIRouter()


class VerificationInput(Command):
    verification_run_id: str
    cause_removed: bool | None = None
    symptom_resolved: bool | None = None
    hold_seconds: int | None = Field(None, ge=0)
    coverage_pct: Decimal | None = Field(None, ge=0, le=100)
    before_sli: Decimal | None = Field(None, ge=0, le=1)
    after_sli: Decimal | None = Field(None, ge=0, le=1)
    note: str = ""


def observed(
    conn: Connection, repo: Repositories, run: dict[str, Any], service: str,
    route: str | None = None,
) -> tuple[Decimal | None, Decimal, int, list[str]]:
    table = repo.table("request_observations")
    stmt = select(table).where(
        table.c.run_id == run["run_id"], table.c.service == service,
        table.c.timestamp >= run["window_start"], table.c.timestamp < run["window_end"],
    )
    if route is not None:
        stmt = stmt.where(table.c.route == route)
    rows = conn.execute(stmt.order_by(table.c.timestamp, table.c.id)
                        .limit(100001)).mappings().all()
    if len(rows) > 100000:
        raise InvalidInputError("Verification data too large", "Use bounded window")
    eligible = [r for r in rows if not r["is_canary"] and not r["mesh_rejected"]
                and r["attempt_number"] == 1]
    unique = {r["request_identity"] or r["raw_req_id"]: r for r in eligible}
    seconds = int((run["window_end"] - run["window_start"]).total_seconds())
    minutes = seconds // 60
    covered = {int((r["timestamp"] - run["window_start"]).total_seconds()) // 60
               for r in unique.values()}
    coverage = min(Decimal(1), Decimal(len(covered)) / Decimal(max(1, minutes)))
    if not unique:
        return None, Decimal(0), seconds, []
    sli = Decimal(sum(r["outcome"] == "success" for r in unique.values())) / Decimal(len(unique))
    return sli, coverage, seconds, [r["id"] for r in unique.values()]


def observed_load(
    conn: Connection, repo: Repositories, run: dict[str, Any], service: str, route: str | None,
) -> tuple[int, Decimal] | None:
    table = repo.table("request_observations")
    stmt = select(table).where(
        table.c.run_id == run["run_id"], table.c.service == service,
        table.c.timestamp >= run["window_start"], table.c.timestamp < run["window_end"],
        ~table.c.is_canary, ~table.c.mesh_rejected,
    )
    if route is not None:
        stmt = stmt.where(table.c.route == route)
    rows = conn.execute(stmt.order_by(table.c.timestamp, table.c.id)
                        .limit(100001)).mappings().all()
    if len(rows) > 100000:
        raise InvalidInputError("Verification load too large", "Use bounded window")
    first = {r["request_identity"] or r["raw_req_id"]: r for r in rows
             if r["attempt_number"] == 1}
    if not first:
        return None
    latencies = sorted(r["latency_ms"] for r in first.values())
    p99 = latencies[math.ceil(len(latencies) * 0.99) - 1]
    return int(p99), Decimal(len(rows)) / Decimal(len(first))


def no_load_regression(
    conn: Connection, repo: Repositories, initial: dict[str, Any], later: dict[str, Any],
    service: str, route: str, latency_target_ms: int | None,
) -> bool:
    before = observed_load(conn, repo, initial, service, route)
    after = observed_load(conn, repo, later, service, route)
    return bool(
        before is not None and after is not None
        and after[0] <= before[0] and after[1] <= before[1]
        and (latency_target_ms is None or after[0] <= latency_target_ms)
    )


def verify_live(
    conn: Connection, repo: Repositories, row: dict[str, Any],
    action: dict[str, Any], principal: Any,
) -> dict[str, Any]:
    """Only deployment-configured read-only sources may verify a connected effect."""
    receipt = action["outcome_payload"] or {}
    try:
        config = GitOpsConfig.load()
        if config is None or os.getenv("GITOPS_VERIFY_ENABLED") != "true":
            raise ValueError("Live verification disabled")
        synced = datetime.fromisoformat(receipt["synced_observed_at"])
        if (synced.tzinfo is None or receipt.get("saga_state") != "SYNCED"
                or receipt.get("live_field_readback") is not True):
            raise ValueError("Missing trusted synchronization receipt")
        # These are separate read-only deployment credentials; no mutation is permitted.
        gh, argo = clients(config, os.environ["GITOPS_VERIFY_GITHUB_TOKEN_FILE"],
                           os.environ["GITOPS_VERIFY_ARGO_TOKEN_FILE"])
        with gh, argo:
            saga = GitHubSaga(config, gh, argo)
            observed_state = saga.advance(action_from(action), mutate=False)
            cause = (observed_state.state == "SYNCED"
                     and observed_state.evidence.get("merge_commit") == receipt["merge_commit"])
            slo = repo.get_on(conn, "slo_configs", service=row["service_id"])
            with metrics_client(config) as prometheus:
                hold = read_hold(
                    prometheus, service=row["service_id"], namespace=config.namespace,
                    synced_at=synced, now=datetime.now(UTC),
                    min_requests=slo["low_traffic_min_requests"],
                )
            # Re-read the exact controller resource after the hold evidence was obtained.
            after_state = saga.advance(action_from(action), mutate=False)
            cause = (cause and after_state.state == "SYNCED"
                     and after_state.evidence.get("merge_commit") == receipt["merge_commit"])
    except (ValueError, KeyError, TypeError, OSError, httpx.HTTPError) as exc:
        raise VerificationRequiredError(
            "Independent live evidence unavailable", "Confirm demo configuration and fresh hold",
        ) from exc
    result = verify_recovery(
        before_sli=None, after_sli=hold.sli, cause_removed=cause,
        hold_seconds=120, coverage_pct=Decimal(1), target_sli=Decimal(slo["objective"]),
        retry_amplification=hold.attempts_per_request,
    )
    symptom = (result.symptom_resolved is True and hold.attempts_per_request <= Decimal(1)
               and hold.p99_ms <= Decimal(slo["latency_target_ms"]))
    verified = cause and symptom
    evidence = []
    for query in hold.queries:
        query_id = new_id("QUERY")
        repo.insert_on(conn, "query_records", {
            "id": query_id, "incident_id": row["id"], "backend": "prometheus",
            "query_text": query, "result_ids": [], "result_count": 5,
            "scope": {"source": "independent_demo_metrics", "namespace": config.namespace,
                      "interval_start": hold.start.isoformat(),
                      "interval_end": hold.end.isoformat()},
        })
        evidence.append(query_id)
    verification_id = new_id("VER")
    repo.insert_on(conn, "verifications", {
        "id": verification_id, "incident_id": row["id"], "action_id": action["id"],
        "cause_removed": cause, "symptom_resolved": symptom, "hold_seconds": 120,
        "coverage_pct": Decimal(100), "before_sli": None, "after_sli": hold.sli,
        "verified_by": principal.actor_id,
        "metastable_storm": cause and not symptom and hold.attempts_per_request > Decimal(1),
        "evidence_ids": evidence, "evaluation_window_start": hold.start,
        "evaluation_window_end": hold.end, "hold_started_at": hold.start,
        "hold_completed_at": hold.end,
        "verification_status": "VERIFIED" if verified else "INCONCLUSIVE",
    })
    event_id = event_on(conn, row["id"], HistoryEventType.RECOVERY_VERIFIED, principal,
                        "Independent live GitOps controller and edge hold evaluated", {}, {
                            "verified": verified, "cause_removed": cause,
                            "symptom_resolved": symptom, "merge_commit": receipt["merge_commit"],
                            "eligible": hold.eligible, "p99_ms": str(hold.p99_ms),
                            "attempts_per_request": str(hold.attempts_per_request),
                            "notification_action_id": action["id"],
                            "notification_verification_id": verification_id,
                        })
    if not verified:
        row = transition(conn, repo, row, "ESCALATED")
        event_on(conn, row["id"], HistoryEventType.INCIDENT_ESCALATED, principal,
                 "Live verification failed; no independently proven compensating state", {}, row)
    return {"incident_id": row["id"], "status": row["status"], "cause_removed": cause,
            "symptom_resolved": symptom, "verified": verified, "event_id": event_id,
            "mode": "live", "metastable_storm_detected": (
                cause and not symptom and hold.attempts_per_request > Decimal(1)
            )}


@router.post("/incidents/{id}/verification")
def verify(id: str, payload: VerificationInput, principal: CurrentPrincipal,
           app: State) -> dict[str, Any]:
    principal.require("verify")
    require_actor(principal, payload.actor)
    repo = app.repositories()
    with repo.db.transaction() as conn:
        row = locked(conn, repo, id)
        if row["status"] != "VERIFYING":
            raise InvalidStateTransitionError("Verification not pending", "Require VERIFYING")
        action_table = repo.table("remediation_actions")
        action = conn.execute(select(action_table).where(
            action_table.c.incident_id == id, action_table.c.execution_state == "EXECUTED",
        ).order_by(action_table.c.created_at.desc(), action_table.c.action_number.desc(),
                  action_table.c.id.desc())
            .limit(1)).mappings().one_or_none()
        if action is None:
            raise VerificationRequiredError("No executed action", "Observe recovery after action")
        if "gitops" in action["args"]:
            if payload.verification_run_id != "live":
                raise VerificationRequiredError(
                    "GitOps recovery needs independent live telemetry verification",
                    "Fixture evidence cannot verify a connected controller effect",
                )
            return verify_live(conn, repo, row, dict(action), principal)
        initial = repo.get_on(conn, "fixture_runs", run_id=row["run_id"])
        after_run = repo.get_on(conn, "fixture_runs", run_id=payload.verification_run_id)
        if (
            initial["adapter_mode"] != "fixture" or after_run["adapter_mode"] != "fixture"
            or after_run["window_start"] < initial["window_end"]
            or after_run["run_id"] == initial["run_id"]
        ):
            raise InvalidInputError("Invalid verification run", "Use later distinct fixture run")
        route = action["args"].get("progressive_route")
        following = None
        if route is not None:
            preceding_verified(conn, repo, dict(action))
            previous_end: datetime | None = conn.execute(text("""
                SELECT max(v.evaluation_window_end) FROM verifications v
                JOIN remediation_actions a ON a.id=v.action_id
                WHERE a.plan_id=:plan AND a.action_number<:number
                AND v.verification_status='VERIFIED'
            """), {"plan": action["plan_id"], "number": action["action_number"]}).scalar_one()
            if previous_end is not None and after_run["window_start"] < previous_end:
                raise InvalidInputError("Overlapping hold window", "Use fresh step observations")
            following = conn.execute(select(action_table).where(
                action_table.c.plan_id == action["plan_id"],
                action_table.c.action_number == action["action_number"] + 1,
            )).mappings().one_or_none()
        before, _, _, _ = observed(conn, repo, initial, row["service_id"], route)
        after, coverage, seconds, evidence = observed(
            conn, repo, after_run, row["service_id"], route,
        )
        original = repo.get_on(conn, "config_revisions", id=action["args"]["revision_id"])
        revisions = repo.table("config_revisions")
        restored = conn.execute(select(revisions).where(
            revisions.c.run_id == after_run["run_id"],
            revisions.c.object_kind == original["object_kind"],
            revisions.c.object_name == original["object_name"],
            revisions.c.field == original["field"],
        ).limit(2)).mappings().all()
        cause = None if len(restored) != 1 else (
            restored[0]["current_value"] == original["previous_value"]
        )
        if len(restored) == 1:
            evidence.append(restored[0]["id"])
        config = repo.get_on(conn, "slo_configs", service=row["service_id"])
        load = observed_load(conn, repo, after_run, row["service_id"], route)
        result = verify_recovery(
            before_sli=before, after_sli=after, cause_removed=cause,
            hold_seconds=seconds, coverage_pct=coverage,
            target_sli=Decimal(config["objective"]),
            retry_amplification=load[1] if load else Decimal(1),
        )
        verified = (
            result.cause_removed is True and result.symptom_resolved is True
            and bool(evidence) and result.hold_satisfied and result.coverage_satisfied
        )
        # Require a sufficiently covered hold and no persistent retry amplification.
        # Progressive partitions retain their stricter full-success safety gate.
        verified = verified and load is not None and load[1] <= Decimal(1)
        if route is not None:
            verified = verified and after == Decimal(1)
            verified = verified and no_load_regression(
                conn, repo, initial, after_run, row["service_id"], route,
                config["latency_target_ms"],
            )
        if route is not None and following is not None:
            # Unchanged future scopes must not regress while the current scope is held.
            future = conn.execute(select(action_table).where(
                action_table.c.plan_id == action["plan_id"],
                action_table.c.action_number > action["action_number"],
            ).order_by(action_table.c.action_number)).mappings().all()
            for pending in future:
                pending_route = pending["args"]["progressive_route"]
                old_sli, _, _, _ = observed(conn, repo, initial, row["service_id"], pending_route)
                new_sli, new_coverage, new_seconds, pending_evidence = observed(
                    conn, repo, after_run, row["service_id"], pending_route,
                )
                verified = (
                    verified and old_sli is not None and new_sli is not None
                    and new_sli >= old_sli and new_coverage >= Decimal("0.95")
                    and new_seconds >= 120
                    and no_load_regression(
                        conn, repo, initial, after_run, row["service_id"],
                        pending_route, config["latency_target_ms"],
                    )
                )
                evidence = list(dict.fromkeys(evidence + pending_evidence))
        if route is not None and following is None:
            # Require all earlier scopes again and service-wide health at the final hold.
            full_sli, full_coverage, full_seconds, full_evidence = observed(
                conn, repo, after_run, row["service_id"],
            )
            verified = (verified and full_sli == Decimal(1)
                        and full_coverage >= Decimal("0.95") and full_seconds >= 120)
            evidence = list(dict.fromkeys(evidence + full_evidence))
            for prior in preceding_verified(conn, repo, dict(action)):
                previous_revision = repo.get_on(
                    conn, "config_revisions", id=prior["args"]["revision_id"],
                )
                previous_scope = conn.execute(select(revisions).where(
                    revisions.c.run_id == after_run["run_id"],
                    revisions.c.object_kind == previous_revision["object_kind"],
                    revisions.c.object_name == previous_revision["object_name"],
                    revisions.c.field == previous_revision["field"],
                ).limit(2)).mappings().all()
                prior_sli, prior_coverage, prior_seconds, prior_evidence = observed(
                    conn, repo, after_run, row["service_id"], prior["args"]["progressive_route"],
                )
                verified = (
                    verified and len(previous_scope) == 1
                    and previous_scope[0]["current_value"] == prior["args"]["previous_value"]
                    and prior_sli == Decimal(1) and prior_coverage >= Decimal("0.95")
                    and prior_seconds >= 120
                    and no_load_regression(
                        conn, repo, initial, after_run, row["service_id"],
                        prior["args"]["progressive_route"], config["latency_target_ms"],
                    )
                )
                if len(previous_scope) == 1:
                    prior_evidence.append(previous_scope[0]["id"])
                evidence = list(dict.fromkeys(evidence + prior_evidence))
        verification_id = new_id("VER")
        repo.insert_on(conn, "verifications", {
            "id": verification_id, "incident_id": id, "action_id": action["id"],
            "cause_removed": cause, "symptom_resolved": result.symptom_resolved,
            "hold_seconds": 120, "coverage_pct": coverage * 100,
            "before_sli": before, "after_sli": after, "verified_by": principal.actor_id,
            "metastable_storm": result.metastable_storm_detected,
            "evidence_ids": evidence,
            "evaluation_window_start": after_run["window_start"],
            "evaluation_window_end": after_run["window_end"],
            "hold_started_at": after_run["window_start"],
            "hold_completed_at": after_run["window_end"],
            "verification_status": "VERIFIED" if verified else "INCONCLUSIVE",
        })
        checkpoint = mark_verified_on(conn, action["id"], verified=verified)
        if checkpoint is not None:
            event_on(conn, id, HistoryEventType.STEP_VERIFIED if verified
                     else HistoryEventType.EXPANSION_HELD, principal,
                     "Checkpointed step evaluated against later fixture observations", {},
                     {"checkpoint_id": checkpoint, "verified": verified})
        event_id = event_on(conn, id, HistoryEventType.RECOVERY_VERIFIED, principal,
                            "Fixture-time observed verification; not live recovery", {}, {
                                "verified": verified, "cause_removed": cause,
                                "symptom_resolved": result.symptom_resolved,
                                "verification_run_id": after_run["run_id"],
                                "notification_action_id": action["id"],
                                "notification_verification_id": verification_id,
                            })
        if route is not None and verified and following is not None:
            global_stop: bool = conn.execute(text("""
                SELECT kill_switch_active FROM global_agent_control
                WHERE singleton_id=1 FOR UPDATE
            """)).scalar_one()
            if (load_b15_flags().checkpoints and not global_stop
                    and not row["kill_switch_active"] and row["autonomy_level"] in {"L2", "L3"}):
                plans = repo.table("remediation_plans")
                conn.execute(update(plans).where(plans.c.id == action["plan_id"])
                             .values(approval_state="PENDING"))
                planning = transition(conn, repo, row, "PLANNING")
                event_on(conn, id, HistoryEventType.STAGE_TRANSITIONED, principal,
                         "Verified partition; new scope needs fresh exact approval", row, planning)
                row = transition(conn, repo, planning, "AWAITING_APPROVAL")
                event_on(conn, id, HistoryEventType.APPROVAL_REQUESTED, principal,
                         "Next partition awaits approval", planning, row)
            else:
                event_on(conn, id, HistoryEventType.EXPANSION_HELD, principal,
                         "Expansion held by flags, autonomy or stop", {}, {})
        elif (route is not None and not verified
              and result.hold_satisfied and result.coverage_satisfied):
            # The pre-rollback state was the known incident state, not a proven safe undo.
            old = row
            row = transition(conn, repo, row, "ESCALATED")
            event_on(conn, id, HistoryEventType.INCIDENT_ESCALATED, principal,
                     "Partition recovery failed; no proven safe compensating state", old, row)
        return {"incident_id": id, "status": row["status"], "cause_removed": cause,
                "symptom_resolved": result.symptom_resolved, "verified": verified,
                "metastable_storm_detected": result.metastable_storm_detected,
                "event_id": event_id, "mode": "fixture"}


class CloseInput(Command):
    note: str = Field(min_length=1, max_length=1000)


@router.post("/incidents/{id}/closure")
def close(id: str, payload: CloseInput, principal: CurrentPrincipal,
          app: State) -> dict[str, Any]:
    principal.require("close")
    require_actor(principal, payload.actor)
    repo = app.repositories()
    with repo.db.transaction() as conn:
        row = locked(conn, repo, id)
        actions = repo.table("remediation_actions")
        executed = conn.execute(select(actions).where(
            actions.c.incident_id == id, actions.c.execution_state == "EXECUTED",
        ).order_by(actions.c.created_at.desc(), actions.c.action_number.desc(),
                  actions.c.id.desc())
            .limit(1)).mappings().one_or_none()
        table = repo.table("verifications")
        latest = conn.execute(select(table).where(table.c.incident_id == id)
                              .order_by(table.c.created_at.desc(), table.c.id.desc())
                              .limit(1)).mappings().one_or_none()
        if (
            row["status"] != "VERIFYING" or executed is None or latest is None
            or latest["action_id"] != executed["id"]
            or latest["verification_status"] != "VERIFIED"
        ):
            raise VerificationRequiredError(
                "Closure refused", "Latest action must have independently verified recovery"
            )
        if executed["args"].get("progressive_step") is not None:
            preceding_verified(conn, repo, dict(executed))
            pending = conn.execute(select(actions.c.id).where(
                actions.c.plan_id == executed["plan_id"], actions.c.execution_state != "EXECUTED",
            ).limit(1)).scalar_one_or_none()
            if pending is not None:
                raise VerificationRequiredError("Progressive plan incomplete", "Verify every scope")
        after = transition(conn, repo, row, "RESOLVED")
        event_id = event_on(conn, id, HistoryEventType.INCIDENT_RESOLVED, principal,
                            payload.note, row, after)
        return {"incident_id": id, "status": "RESOLVED", "event_id": event_id}


@router.get("/revisions")
def revisions(principal: CurrentPrincipal, app: State, run_id: str | None = None,
              source: ChangeSource | None = None, since: datetime | None = None,
              service: str | None = None) -> dict[str, Any]:
    principal.require("read")
    repo = app.repositories()
    sources = [source.value] if source else [s.value for s in ChangeSource]
    with repo.db.engine.connect() as conn:
        table = repo.table("config_revisions")
        stmt = select(table).where(table.c.source_type.in_(sources))
        if run_id:
            stmt = stmt.where(table.c.run_id == run_id)
        if service:
            stmt = stmt.where(table.c.object_name == service)
        if since:
            stmt = stmt.where(table.c.effective_at >= since)
        rows = conn.execute(stmt.order_by(table.c.id).limit(1000)).mappings().all()
        return {"revisions": [dict(r) for r in rows], "sources_searched": sources,
                "coverage": "persisted records only; live source coverage unverified"}
