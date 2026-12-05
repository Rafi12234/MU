"""Audited human commands. Execution is queued, not performed by the HTTP API."""
from __future__ import annotations

import hashlib
import uuid
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update
from sqlalchemy.engine import Connection

from app.adapters.git_remediation.config import GitOpsConfig
from app.adapters.storage.checkpoint_store import create_checkpoint_on
from app.adapters.storage.outbox import Outbox
from app.adapters.storage.progressive import partitioned_revisions, validate_partition_plan
from app.adapters.storage.repositories import Repositories
from app.api.auth import CurrentPrincipal, Principal
from app.api.routes.read import State, encoded, event_on
from app.core.domain.enums import (
    ApprovalDecision,
    AutonomyLevel,
    ChangeSource,
    DecisionState,
    ErrorCode,
    HistoryEventType,
    IdempotencyClass,
    IncidentStatus,
    LadderLevel,
    Reversibility,
    Role,
    Severity,
)
from app.core.domain.errors import DomainError, InvalidInputError, InvalidStateTransitionError
from app.core.domain.models import (
    ApprovalRecord,
    Attribution,
    ConfigRevision,
    Incident,
    RemediationAction,
)
from app.core.policies.safety_chain import SafetyChain
from app.core.policies.safety_types import ControllerState, SafetyContext, compute_args_digest
from app.core.stages.decide import build_recovery_plan
from app.extension_flags import load_b15_flags

router = APIRouter()


def new_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex}"


def locked(conn: Connection, repo: Repositories, incident_id: str) -> dict[str, Any]:
    table = repo.table("incidents")
    row = conn.execute(select(table).where(table.c.id == incident_id)
                       .with_for_update()).mappings().one_or_none()
    if row is None:
        return repo.get_on(conn, "incidents", id=incident_id)
    return dict(row)


def require_actor(principal: Principal, actor: str) -> None:
    if principal.actor_id != actor:
        raise InvalidInputError("Actor mismatch", "Use authenticated actor")


def transition(
    conn: Connection, repo: Repositories, row: dict[str, Any], status: str,
    **extra: Any,
) -> dict[str, Any]:
    return repo.update_incident_on(conn, row["id"], row["version"], {
        "status": status, "updated_at": datetime.now(UTC), **extra,
    })


def domain_incident(row: dict[str, Any]) -> Incident:
    return Incident(
        id=row["id"], service=row["service_id"], summary=row["summary"],
        severity=Severity(row["severity"]), severity_reason=row["severity_reason"],
        status=IncidentStatus(row["status"]), decision_state=DecisionState(row["decision_state"]),
        autonomy_level=AutonomyLevel(row["autonomy_level"]),
        error_budget_consumed=row["error_budget_consumed"],
        error_budget_remaining=row["error_budget_remaining"], version=row["version"],
        created_at=row["created_at"], updated_at=row["updated_at"],
    )


def action_from(row: dict[str, Any]) -> RemediationAction:
    return RemediationAction(
        row["id"], LadderLevel(row["ladder_level"]), row["action"], row["target"], row["args"],
        IdempotencyClass(row["idempotency_class"]), Reversibility(row["reversibility"]),
        tuple(row["blast_radius"]), None, row["idempotency_key"],
    )


def revision_from(row: dict[str, Any]) -> ConfigRevision:
    return ConfigRevision(
        revision_id=row["id"], source=ChangeSource(row["source_type"]),
        object_kind=row["object_kind"], object_name=row["object_name"],
        field_path=row["field"], previous_value=row["previous_value"] or "",
        current_value=row["current_value"],
        author=row["author"] or row["source_actor"] or "",
        merger=row["merger"], service_account=row["service_account"],
        committed_at=row["committed_at"] or row["source_event_at"] or row["effective_at"],
        effective_sync_at=row["effective_at"] or row["synced_at"],
        is_emergency=row["is_emergency"], emergency_id=row["emergency_change_id"],
        self_heal_managed=row["self_heal_enabled"],
    )


def check_action(
    conn: Connection, repo: Repositories, incident: dict[str, Any], action: dict[str, Any],
) -> None:
    domain = action_from(action)
    control = repo.table("global_agent_control")
    global_state = conn.execute(select(control).where(control.c.singleton_id == 1)
                                .with_for_update()).mappings().one()
    if global_state["kill_switch_active"]:
        raise DomainError(ErrorCode.APPROVAL_REQUIRED, "Kill switch active", "Observe only", 409)
    if incident["autonomy_level"] not in {"L2", "L3"}:
        raise DomainError(ErrorCode.APPROVAL_REQUIRED, "Execution autonomy unavailable",
                          "L2 or L3 required", 409)
    revision = repo.get_on(conn, "config_revisions", id=domain.args["revision_id"])
    if revision["run_id"] != incident["run_id"]:
        raise InvalidInputError("Revision scope mismatch", "Use same incident run")
    table = repo.table("approvals")
    approval_row = conn.execute(select(table).where(
        table.c.action_id == action["id"], table.c.plan_id == action["plan_id"],
    ).order_by(table.c.decided_at.desc(), table.c.id.desc()).limit(1)).mappings().one_or_none()
    approval = None
    if (
        approval_row is not None and approval_row["expires_at"] > datetime.now(UTC)
        and approval_row["target_version"] == revision["id"]
    ):
        approval = ApprovalRecord(
            approval_row["id"], approval_row["plan_id"], approval_row["action_id"],
            ApprovalDecision(approval_row["decision"]), approval_row["args_digest"],
            approval_row["approver_actor"], Role(approval_row["approver_role"]),
            approval_row["rationale"], approval_row["decided_at"],
        )
    if approval is None:
        raise DomainError(ErrorCode.APPROVAL_REQUIRED, "Valid exact approval required",
                          "Approve this action and target revision", 409)
    if domain.args["current_value"] != revision["current_value"]:
        raise InvalidStateTransitionError("Target changed", "Replan before execution")
    gitops = "gitops" in domain.args
    if gitops:
        try:
            configured = GitOpsConfig.load()
            if configured is None:
                raise ValueError("GitOps disabled")
            configured.check(revision, domain.target, domain.args)
        except (ValueError, KeyError, TypeError) as exc:
            raise InvalidInputError(
                "GitOps scope unavailable", "Review approved demo target",
            ) from exc
    result = SafetyChain().evaluate(SafetyContext(
        action=domain, incident=domain_incident(incident), target_revision=revision_from(revision),
        controller_state=ControllerState(self_heal_enabled=revision["self_heal_enabled"],
                                         via_git_pr_saga=gitops),
        autonomy_level=AutonomyLevel(incident["autonomy_level"]), approval=approval,
        clock_now=datetime.now(UTC), plan_id=action["plan_id"],
        kill_switch_active=incident["kill_switch_active"] or global_state["kill_switch_active"],
    ))
    if not result.allowed:
        guard = result.blocking_guard
        assert guard is not None
        raise DomainError(guard.code or ErrorCode.INVALID_STATE_TRANSITION,
                          guard.message, guard.detail, 409)


class Command(BaseModel):
    model_config = ConfigDict(extra="forbid")
    actor: str


class AttributionInput(Command):
    object_kind: str | None = None
    object_name: str | None = None
    field: str | None = None
    previous_value: str | None = None
    current_value: str | None = None
    change_event: str | None = None
    ruled_out: list[str] = Field(default_factory=list, max_length=20)
    action: Literal["decline"] | None = None
    missing_evidence: list[str] = Field(default_factory=list, max_length=20)
    question: str | None = None


@router.post("/incidents/{id}/attribution")
def attribute(id: str, payload: AttributionInput, principal: CurrentPrincipal,
              app: State) -> dict[str, Any]:
    principal.require("attribution:write")
    require_actor(principal, payload.actor)
    repo = app.repositories()
    with repo.db.transaction() as conn:
        row = locked(conn, repo, id)
        if row["status"] != "ATTRIBUTING":
            raise InvalidStateTransitionError("Invalid attribution state", "Require ATTRIBUTING")
        if payload.action == "decline":
            if not payload.missing_evidence:
                raise InvalidInputError("Missing evidence required", "Explain evidence gap")
            status, decision = "NEEDS_REVIEW", "DECLINED"
            claim = None
            event = HistoryEventType.CAUSE_DECLINED
        else:
            table = repo.table("config_revisions")
            matched = conn.execute(select(table).where(
                table.c.run_id == row["run_id"],
                (table.c.id == payload.change_event) | (table.c.external_id == payload.change_event)
                | (table.c.commit_sha == payload.change_event),
                table.c.object_kind == payload.object_kind,
                table.c.object_name == payload.object_name,
                table.c.field == payload.field,
                table.c.previous_value == payload.previous_value,
                table.c.current_value == payload.current_value,
            ).limit(2)).mappings().all()
            if len(matched) != 1:
                raise InvalidInputError("Unverified attribution", "Match one stored exact revision")
            evidence = repo.list_on(conn, "incident_observations", {"incident_id": id})
            if not any(e["observation_kind"] != "revision" for e in evidence):
                raise InvalidInputError("Insufficient evidence", "Link observed incident evidence")
            claim = {
                "object_kind": payload.object_kind, "object_name": payload.object_name,
                "field": payload.field, "previous_value": payload.previous_value,
                "current_value": payload.current_value, "change_event": matched[0]["id"],
                "actor": principal.actor_id, "ruled_out": payload.ruled_out,
                "evidence_ids": [e["observation_id"] for e in evidence],
                "missing_evidence": [], "needs_review": False,
            }
            status, decision = "ATTRIBUTED", "CONFIRMED"
            event = HistoryEventType.CAUSE_ATTRIBUTED
        repo.insert_on(conn, "attributions", {
            "id": new_id("ATTR"), "incident_id": id, "actor": principal.actor_id,
            "is_confirmed": claim is not None, "missing_evidence": payload.missing_evidence,
            "operator_question": payload.question,
            **{k: v for k, v in (claim or {}).items()
               if k not in {"actor", "missing_evidence", "needs_review"}},
        })
        after = transition(conn, repo, row, status, decision_state=decision, attributed_cause=claim)
        event_id = event_on(conn, id, event, principal, "Human attribution decision", row, after)
        return {"incident_id": id, "status": status, "decision_state": decision,
                "attribution": claim, "event_id": event_id}


class PlanInput(Command):
    actions: list[dict[str, Any]] = Field(min_length=1, max_length=7)
    progressive_revision_ids: list[str] = Field(default_factory=list, max_length=7)
    execution_adapter: Literal["fixture", "github_demo"] = "fixture"


@router.post("/incidents/{id}/plans")
def plan(id: str, payload: PlanInput, principal: CurrentPrincipal,
         app: State) -> dict[str, Any]:
    principal.require("plan:write")
    require_actor(principal, payload.actor)
    repo = app.repositories()
    with repo.db.transaction() as conn:
        row = locked(conn, repo, id)
        if row["status"] not in {"ATTRIBUTED", "PLANNING"} or not row["attributed_cause"]:
            raise InvalidStateTransitionError("Plan needs attribution", "Confirm exact cause first")
        claim = row["attributed_cause"]
        if not claim.get("change_event"):
            raise InvalidInputError("Rollback lacks change evidence", "Escalate for human review")
        revision = repo.get_on(conn, "config_revisions", id=claim["change_event"])
        progressive = bool(payload.progressive_revision_ids)
        if payload.execution_adapter == "github_demo" and progressive:
            raise InvalidInputError("GitOps progressive not supported", "Use one scoped action")
        if progressive:
            if not load_b15_flags().checkpoints:
                raise InvalidInputError("Progressive extension disabled", "Use ordinary recovery")
            revisions = partitioned_revisions(
                conn, repo, row, payload.progressive_revision_ids, revision["id"],
            )
        else:
            revisions = [revision]
        if len(payload.actions) != len(revisions):
            raise InvalidInputError("Plan scope mismatch", "Select exact supported rollback scopes")
        plan_id = new_id("PLAN")
        actions: list[RemediationAction] = []
        for index, rev in enumerate(revisions, 1):
            target = f'{rev["object_kind"]}/{rev["object_name"]}'
            request = payload.actions[index - 1]
            if request.get("action") != "roll_back" or request.get("target") != target:
                raise InvalidInputError("Unsupported action", "Choose the exact rollback target")
            args: dict[str, Any] = {
                "field": rev["field"], "current_value": rev["current_value"],
                "previous_value": rev["previous_value"], "revision_id": rev["id"],
            }
            if payload.execution_adapter == "github_demo":
                try:
                    configured = GitOpsConfig.load()
                    if configured is None:
                        raise ValueError("GitOps disabled")
                    args.update(configured.bind(rev, target))
                except (ValueError, KeyError, TypeError) as exc:
                    raise InvalidInputError(
                        "GitOps demo scope unavailable", "Configure exact isolated target",
                    ) from exc
            if progressive:
                args["progressive_route"] = rev["progressive_route"]
                args["progressive_step"] = index
            action = RemediationAction(
                new_id("ACT"), LadderLevel.ROLL_BACK, "roll_back", target, args,
                IdempotencyClass.NON_IDEMPOTENT, Reversibility.PARTIALLY_REVERSIBLE,
                (row["service_id"],), idempotency_key=new_id("IDEM"),
            )
            actions.append(action)
        # Preview the complete ordered domain ladder. Unsupported steps remain advisory.
        ladder = build_recovery_plan(id, Attribution(
            object_kind=claim["object_kind"], object_name=claim["object_name"],
            field=claim["field"], previous_value=claim["previous_value"],
            current_value=claim["current_value"], change_event=claim["change_event"],
            actor=str(claim.get("actor") or principal.actor_id),
            evidence_ids=tuple(claim.get("evidence_ids") or []),
        ), None, plan_id=plan_id, created_at=datetime.now(UTC))
        global_control = repo.get_on(conn, "global_agent_control", singleton_id=1)
        preflight = []
        for action, rev in zip(actions, revisions, strict=True):
            verdict = SafetyChain().evaluate(SafetyContext(
                action=action, incident=domain_incident(row), target_revision=revision_from(rev),
                controller_state=ControllerState(self_heal_enabled=rev["self_heal_enabled"],
                                                 via_git_pr_saga="gitops" in action.args),
                autonomy_level=AutonomyLevel(row["autonomy_level"]), approval=None,
                clock_now=datetime.now(UTC), plan_id=plan_id,
                kill_switch_active=bool(row["kill_switch_active"]
                                        or global_control["kill_switch_active"]),
            ))
            preflight.append({"action_id": action.action_id, "allowed": verdict.allowed,
                              "decisions": encoded(asdict(verdict))["decisions"]})
        ladder_preview = [{"action": a.action, "target": a.target,
                           "executable": a.action == "roll_back"} for a in ladder.actions]
        digests = [compute_args_digest(action) for action in actions]
        plan_digest = (hashlib.sha256("".join(digests).encode()).hexdigest()
                       if progressive else digests[0])
        repo.insert_on(conn, "remediation_plans", {
            "id": plan_id, "incident_id": id, "ladder_level": "roll_back",
            "approval_state": "PENDING", "safety_verdict": {
                "requires_approval": True, "progressive": progressive,
                "preflight": preflight, "ladder_preview": ladder_preview,
            },
            "plan_digest": plan_digest,
        })
        saved = []
        for index, (action, digest) in enumerate(zip(actions, digests, strict=True), 1):
            inserted, _ = repo.insert_action_on(conn, {
                "id": action.action_id, "plan_id": plan_id, "incident_id": id,
                "ladder_level": action.ladder_level.value, "action": action.action,
                "target": action.target, "args": action.args, "args_digest": digest,
                "idempotency_key": action.idempotency_key,
                "idempotency_class": action.idempotency_class.value,
                "reversibility": action.reversibility.value,
                "blast_radius": list(action.blast_radius_services), "requires_approval": True,
                "action_number": index,
            })
            saved.append(inserted)
        if row["status"] == "ATTRIBUTED":
            planning = transition(conn, repo, row, "PLANNING")
            event_on(conn, id, HistoryEventType.STAGE_TRANSITIONED, principal,
                     "Planning started", row, planning)
            row = planning
        after = transition(conn, repo, row, "AWAITING_APPROVAL")
        event_on(conn, id, HistoryEventType.PLAN_PROPOSED, principal,
                 "Scoped rollback proposed; no execution", row, after)
        return {"plan_id": plan_id, "incident_id": id, "status": "PENDING",
                "actions": saved, "safety_gate_results": preflight, "requires_approval": True}


class ApprovalInput(Command):
    plan_id: str
    action_id: str
    args_digest: str
    decision: Literal["approved", "rejected", "escalated"]
    rationale: str = Field(min_length=1, max_length=1000)


@router.post("/incidents/{id}/approvals")
def approve(id: str, payload: ApprovalInput, principal: CurrentPrincipal,
            app: State) -> dict[str, Any]:
    principal.require("approve")
    require_actor(principal, payload.actor)
    repo = app.repositories()
    with repo.db.transaction() as conn:
        row = locked(conn, repo, id)
        if row["status"] != "AWAITING_APPROVAL":
            raise InvalidStateTransitionError("Approval not pending", "Reload incident")
        if row["updated_at"] + timedelta(minutes=15) <= datetime.now(UTC):
            raise InvalidStateTransitionError("Approval window expired", "Escalation required")
        action = repo.get_on(conn, "remediation_actions", id=payload.action_id,
                             incident_id=id, plan_id=payload.plan_id)
        if action["execution_state"] != "PROPOSED":
            raise InvalidStateTransitionError("Action not pending", "Select next proposed step")
        if action["args"].get("progressive_step") is not None:
            if not load_b15_flags().checkpoints:
                raise InvalidStateTransitionError("Progressive extension disabled", "Hold plan")
            validate_partition_plan(conn, repo, row, action)
        if action["args_digest"] != payload.args_digest:
            raise InvalidInputError("Approval digest mismatch", "Review current exact action")
        repo.insert_on(conn, "approvals", {
            "id": new_id("APR"), "plan_id": payload.plan_id, "action_id": payload.action_id,
            "args_digest": payload.args_digest, "target_version": action["args"]["revision_id"],
            "decision": payload.decision, "approver_actor": principal.actor_id,
            "approver_role": principal.role.value, "rationale": payload.rationale,
            "expires_at": datetime.now(UTC) + timedelta(minutes=15),
        })
        table = repo.table("remediation_plans")
        conn.execute(update(table).where(table.c.id == payload.plan_id)
                     .values(approval_state=payload.decision.upper()))
        status = {"approved": "AWAITING_APPROVAL", "rejected": "NEEDS_REVIEW",
                  "escalated": "ESCALATED"}[payload.decision]
        after = transition(conn, repo, row, status)
        event_id = event_on(conn, id, HistoryEventType.APPROVAL_DECIDED, principal,
                            "Human approval decision", row,
                            {**after, "notification_action_id": payload.action_id})
        return {"plan_id": payload.plan_id, "approval_state": payload.decision,
                "incident_status": status, "event_id": event_id}


class ExecuteInput(Command):
    plan_id: str
    action_id: str
    action: str
    target: str
    idempotency_key: str


@router.post("/incidents/{id}/actions")
def execute(id: str, payload: ExecuteInput, principal: CurrentPrincipal,
            app: State) -> dict[str, Any]:
    principal.require("execute")
    require_actor(principal, payload.actor)
    repo = app.repositories()
    with repo.db.transaction() as conn:
        row = locked(conn, repo, id)
        action = repo.get_on(conn, "remediation_actions", id=payload.action_id,
                             incident_id=id, plan_id=payload.plan_id)
        for key in ("action", "target", "idempotency_key"):
            if action[key] != getattr(payload, key):
                raise InvalidInputError("Action mismatch", "Use exact approved action")
        job_id = "JOB-" + action["id"]
        result = {"action_id": action["id"], "idempotency_key": action["idempotency_key"],
                  "outbox_job_id": job_id}
        if action["execution_state"] != "PROPOSED":
            event_on(conn, id, HistoryEventType.ACTION_REPLAYED, principal,
                     "Existing action returned without duplicate dispatch", {}, result)
            return {**result, "status": action["execution_state"], "replayed": True,
                    "original_outcome": action["outcome_payload"]}
        if row["status"] != "AWAITING_APPROVAL":
            raise InvalidStateTransitionError("Execution not pending", "Reload incident")
        if action["args"].get("progressive_step") is not None:
            if not load_b15_flags().checkpoints:
                raise InvalidStateTransitionError("Progressive extension disabled", "Hold plan")
            validate_partition_plan(conn, repo, row, action)
        check_action(conn, repo, row, action)
        if "gitops" in action["args"] and load_b15_flags().checkpoints:
            raise InvalidInputError(
                "GitOps checkpoint integration not available", "Disable fixture checkpoints",
            )
        job_payload = {"incident_id": id, "action_id": action["id"]}
        if load_b15_flags().checkpoints and "gitops" not in action["args"]:
            run = repo.get_on(conn, "fixture_runs", run_id=row["run_id"])
            if run["adapter_mode"] != "fixture":
                raise InvalidInputError("Checkpoint mode is fixture only", "Use isolated replay")
            try:
                identifier = create_checkpoint_on(conn, action_from(action))
            except ValueError as exc:
                raise InvalidInputError(
                    "Checkpoint unavailable", "Check encryption and scope",
                ) from exc
            job_payload["checkpoint_id"] = identifier
            event_on(conn, id, HistoryEventType.CHECKPOINT_CREATED, principal,
                     "Encrypted scoped checkpoint committed with dispatch intent", {},
                     {"checkpoint_id": identifier, "action_id": action["id"]})
        after = transition(conn, repo, row, "EXECUTING")
        event_id = event_on(conn, id, HistoryEventType.STAGE_TRANSITIONED, principal,
                            "Action queued for independent worker", row, after)
        table = repo.table("remediation_actions")
        conn.execute(update(table).where(table.c.id == action["id"])
                     .values(execution_state="QUEUED"))
        Outbox.enqueue_on(conn, job_id, action["idempotency_key"], "execute_action", event_id,
                          job_payload)
        return {**result, "status": "QUEUED", "replayed": False}
