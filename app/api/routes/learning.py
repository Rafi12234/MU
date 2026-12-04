"""R14: authenticated local correction memory, calibration and incident review."""
from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import select

from app.adapters.reasoning.learning import POLICY_VERSION, LearningStore, scope
from app.adapters.storage.audit_store import AuditStore
from app.adapters.storage.privacy_sanitizer import Denied, sanitize_for_purpose
from app.api.auth import CurrentPrincipal
from app.api.routes.commands import Command, locked, new_id, require_actor
from app.api.routes.read import State, event_on, incident_dto
from app.core.domain.enums import HistoryEventType
from app.core.domain.errors import InvalidInputError, InvalidStateTransitionError

router = APIRouter()


class CorrectionInput(Command):
    failure_mechanism: str = Field(min_length=1, max_length=100)
    decision: Literal["claim", "abstain"]
    revision_id: str | None = None
    evidence_ids: list[str] = Field(default_factory=list, max_length=100)
    rationale: str = Field(min_length=1, max_length=1000)
    evidence_path_valid: bool | None = None


@router.post("/incidents/{id}/corrections")
def correct(id: str, payload: CorrectionInput, principal: CurrentPrincipal,
            app: State) -> dict[str, Any]:
    principal.require("attribution:write")
    require_actor(principal, payload.actor)
    repo = app.repositories()
    with repo.db.transaction() as conn:
        row = locked(conn, repo, id)
        if row["decision_state"] not in {"CONFIRMED", "DECLINED", "OVERRIDDEN"}:
            raise InvalidStateTransitionError("No adjudicated decision", "Review attribution first")
        old = row["attributed_cause"]
        previous: dict[str, Any] = {"decision": "claim" if old else "abstain", "claim": old}
        corrected: dict[str, Any] = {"decision": payload.decision}
        if payload.decision == "claim":
            if not payload.revision_id or not payload.evidence_ids:
                raise InvalidInputError("Evidence required", "Select exact revision and evidence")
            rev = repo.get_on(conn, "config_revisions", id=payload.revision_id)
            if row["run_id"] is None or rev["run_id"] != row["run_id"]:
                raise InvalidInputError("Revision outside incident", "Use same incident run")
            linked = repo.table("incident_observations")
            links = conn.execute(select(linked).where(
                linked.c.incident_id == id, linked.c.observation_id.in_(payload.evidence_ids),
            )).mappings().all()
            if {item["observation_id"] for item in links} != set(payload.evidence_ids):
                raise InvalidInputError("Unlinked evidence", "Use observed incident evidence")
            if not any(item["observation_kind"] != "revision" for item in links):
                raise InvalidInputError("Observed evidence required", "Link non-revision evidence")
            corrected.update({
                "object_kind": rev["object_kind"], "object_name": rev["object_name"],
                "field": rev["field"], "previous_value": rev["previous_value"],
                "current_value": rev["current_value"], "change_event": rev["id"],
                "evidence_ids": payload.evidence_ids,
            })
            if scope(corrected) is None:
                raise InvalidInputError("Incomplete revision", "Cannot reuse incomplete changes")
        elif payload.revision_id is not None or payload.evidence_ids:
            raise InvalidInputError("Abstention has no causal claim", "Remove claim identifiers")
        previous["claim_correct"] = (
            bool(payload.decision == "claim" and scope(old) == scope(corrected)
                 and old.get("change_event") == corrected.get("change_event"))
            if isinstance(old, dict) else None
        )
        previous["appropriate_abstention"] = payload.decision == "abstain" if not old else None
        previous["evidence_path_valid"] = payload.evidence_path_valid
        check = sanitize_for_purpose(
            {"previous": previous, "corrected": corrected, "summary": payload.rationale,
             "mechanism": payload.failure_mechanism},
            principal.role, "internal_ui", "operator correction",
        )
        if isinstance(check, Denied):
            raise InvalidInputError("Sensitive correction content", "Remove restricted material")
        correction = repo.insert_on(conn, "operator_corrections", {
            "id": new_id("COR"), "incident_id": id, "service_id": row["service_id"],
            "failure_mechanism": payload.failure_mechanism, "previous_claim": previous,
            "corrected_claim": corrected, "rationale": payload.rationale,
            "actor": principal.actor_id, "policy_version": POLICY_VERSION,
        })
        # Advisory only: never silently mutate active plans, approvals or closed incidents.
        event_id = event_on(conn, id, HistoryEventType.CORRECTION_RECORDED, principal,
                            "Operator adjudication recorded for future evidence matching", {},
                            {"correction_id": correction["id"], "decision": payload.decision})
        return {"correction": correction, "event_id": event_id, "advisory_only": True}


@router.get("/learning/calibration")
def metrics(principal: CurrentPrincipal, app: State) -> dict[str, Any]:
    principal.require("read")
    return LearningStore(app.repositories()).calibration()


@router.get("/incidents/{id}/review")
def incident_review(id: str, principal: CurrentPrincipal, app: State) -> dict[str, Any]:
    principal.require("read")
    repo = app.repositories()
    with repo.db.engine.connect() as conn:
        row = repo.get_on(conn, "incidents", id=id)
        plans = repo.list_on(conn, "remediation_plans", {"incident_id": id})
        return {
            "incident": incident_dto(row), "attribution": row["attributed_cause"],
            "plans": plans,
            "actions": repo.list_on(conn, "remediation_actions", {"incident_id": id}),
            "approvals": [a for p in plans for a in repo.list_on(
                conn, "approvals", {"plan_id": p["id"]},
            )],
            "verification": repo.list_on(conn, "verifications", {"incident_id": id}),
            "corrections": repo.list_on(conn, "operator_corrections", {"incident_id": id}),
            "timeline": AuditStore(repo.db).history(id),
            "limitations": ["Review uses recorded events only", "No synthetic benchmark score"],
        }
