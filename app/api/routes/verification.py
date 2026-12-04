"""Verification derives both dimensions from persisted evidence, not client claims."""
from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import select
from sqlalchemy.engine import Connection

from app.adapters.storage.checkpoint_store import mark_verified_on
from app.adapters.storage.repositories import Repositories
from app.api.auth import CurrentPrincipal
from app.api.routes.commands import Command, locked, new_id, require_actor, transition
from app.api.routes.read import State, event_on
from app.core.domain.enums import ChangeSource, HistoryEventType
from app.core.domain.errors import (
    InvalidInputError,
    InvalidStateTransitionError,
    VerificationRequiredError,
)
from app.core.stages.verify import verify_recovery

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
) -> tuple[Decimal | None, Decimal, int, list[str]]:
    table = repo.table("request_observations")
    rows = conn.execute(select(table).where(
        table.c.run_id == run["run_id"], table.c.service == service,
        table.c.timestamp >= run["window_start"], table.c.timestamp < run["window_end"],
    ).order_by(table.c.timestamp, table.c.id).limit(100001)).mappings().all()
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
        ).order_by(action_table.c.created_at.desc(), action_table.c.id.desc())
            .limit(1)).mappings().one_or_none()
        if action is None:
            raise VerificationRequiredError("No executed action", "Observe recovery after action")
        initial = repo.get_on(conn, "fixture_runs", run_id=row["run_id"])
        after_run = repo.get_on(conn, "fixture_runs", run_id=payload.verification_run_id)
        if (
            initial["adapter_mode"] != "fixture" or after_run["adapter_mode"] != "fixture"
            or after_run["window_start"] < initial["window_end"]
            or after_run["run_id"] == initial["run_id"]
        ):
            raise InvalidInputError("Invalid verification run", "Use later distinct fixture run")
        before, _, _, _ = observed(conn, repo, initial, row["service_id"])
        after, coverage, seconds, evidence = observed(conn, repo, after_run, row["service_id"])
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
        result = verify_recovery(
            before_sli=before, after_sli=after, cause_removed=cause,
            hold_seconds=seconds, coverage_pct=coverage,
            target_sli=Decimal(config["objective"]),
        )
        verified = (
            result.cause_removed is True and result.symptom_resolved is True
            and bool(evidence) and result.hold_satisfied and result.coverage_satisfied
        )
        # Require every observed eligible request across the hold to be successful.
        # This conservative initial fixture gate cannot hide transient regressions.
        verified = verified and after == Decimal(1)
        repo.insert_on(conn, "verifications", {
            "id": new_id("VER"), "incident_id": id, "action_id": action["id"],
            "cause_removed": cause, "symptom_resolved": result.symptom_resolved,
            "hold_seconds": 120, "coverage_pct": coverage * 100,
            "before_sli": before, "after_sli": after, "verified_by": principal.actor_id,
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
                            })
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
        ).order_by(actions.c.created_at.desc(), actions.c.id.desc())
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
