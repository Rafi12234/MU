"""Independent fixture worker: recheck safety and reconcile durable simulated effects."""
from __future__ import annotations

import os
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy import text, update
from sqlalchemy.engine import Connection

from app.adapters.git_remediation.config import GitOpsConfig
from app.adapters.git_remediation.github_saga import GitHubSaga, clients
from app.adapters.git_remediation.simulated import SimulatedCluster
from app.adapters.storage.checkpoint_store import (
    mark_applied_on,
    mark_held_on,
    validate_checkpoint_on,
)
from app.adapters.storage.outbox import Outbox
from app.adapters.storage.postgres import Database
from app.adapters.storage.progressive import validate_partition_plan
from app.adapters.storage.repositories import Repositories
from app.adapters.telemetry.self_trace import stage
from app.api.auth import Principal
from app.api.routes.commands import action_from, check_action, locked, transition
from app.api.routes.read import event_on
from app.core.domain.enums import HistoryEventType, Role
from app.core.domain.errors import DomainError
from app.extension_flags import load_b15_flags


class Worker:
    def __init__(self, db: Database, simulator: SimulatedCluster | None, owner: str,
                 gitops: GitHubSaga | None = None) -> None:
        self.db = db
        self.repo = Repositories(db)
        self.simulator = simulator
        self.owner = owner
        self.gitops = gitops

    def run_once(self) -> bool:
        Outbox(self.db).heartbeat(self.owner)
        # Restrict this worker to execution jobs; other outbox types have distinct consumers.
        with self.db.transaction() as conn:
            job = conn.execute(text("""
                SELECT * FROM outbox_jobs WHERE job_type='execute_action' AND (
                  (state='PENDING' AND available_at<=now()) OR
                  (state='LEASED' AND lease_expires_at<=now())
                ) ORDER BY available_at,id FOR UPDATE SKIP LOCKED LIMIT 1
            """)).mappings().one_or_none()
            if job is None:
                return False
            incident = locked(conn, self.repo, job["payload"]["incident_id"])
            action = self.repo.get_on(conn, "remediation_actions",
                                      id=job["payload"]["action_id"], incident_id=incident["id"])
            if "gitops" in action["args"]:
                return self.gitops_once(conn, dict(job), incident, action)
            domain = action_from(action)
            principal = Principal("fixture-worker", Role.SRE)
            table = self.repo.table("remediation_actions")
            checkpoint = job["payload"].get("checkpoint_id")
            outcome = None
            try:
                if self.simulator is None:
                    raise ValueError("Fixture simulator not configured")
                # Reconcile a previously committed effect before considering another execution.
                outcome = self.simulator.reconcile(domain)
                if checkpoint is not None:
                    validate_checkpoint_on(conn, domain, checkpoint, reconciled=outcome is not None)
                if outcome is None:
                    if checkpoint is not None and not load_b15_flags().checkpoints:
                        raise ValueError("Checkpoint extension disabled after queueing")
                    if incident["status"] != "EXECUTING" or action["execution_state"] != "QUEUED":
                        raise ValueError("Execution no longer pending")
                    check_action(conn, self.repo, incident, action)
                    run = self.repo.get_on(conn, "fixture_runs", run_id=incident["run_id"])
                    if run["adapter_mode"] != "fixture":
                        raise ValueError("Live remediation disabled")
                    self.simulator.dry_run(domain)
                    if domain.args.get("progressive_step") is not None:
                        if checkpoint is None:
                            raise ValueError("Progressive action requires checkpoint")
                        previous = validate_partition_plan(conn, self.repo, incident, action)
                        outcome = self.simulator.execute_progressive(
                            domain, tuple(action_from(prior) for prior in previous),
                        )
                    else:
                        outcome = self.simulator.execute(domain)
                if checkpoint is not None:
                    self.simulator.verify_effect(domain)
                    mark_applied_on(conn, domain, checkpoint, outcome)
                    event_on(conn, incident["id"], HistoryEventType.STEP_APPLIED, principal,
                             "Scoped fixture receipt reconciled; verification pending", {},
                             {"checkpoint_id": checkpoint})
                conn.execute(update(table).where(table.c.id == action["id"]).values(
                    execution_state="EXECUTED", outcome_payload=outcome, dry_run_verdict="PASS",
                ))
                after = transition(conn, self.repo, incident, "VERIFYING")
                event_on(conn, incident["id"], HistoryEventType.ACTION_EXECUTED, principal,
                         "Simulated effect recorded; actual recovery unverified", incident,
                         {**after, "notification_action_id": action["id"]})
                state, error = "DONE", None
            except (DomainError, ValueError):
                if checkpoint is not None:
                    mark_held_on(conn, checkpoint, reason="Safety or reconciliation refusal")
                    event_on(conn, incident["id"], HistoryEventType.EXPANSION_HELD, principal,
                             "No further checkpointed effect authorized", {},
                             {"checkpoint_id": checkpoint})
                known_effect = checkpoint is not None and outcome is not None
                conn.execute(update(table).where(table.c.id == action["id"]).values(
                    execution_state="EXECUTED" if known_effect else "REFUSED",
                    outcome_payload=outcome if known_effect else {
                        "mode": "simulated", "reason": "Safety refusal",
                    },
                ))
                after = transition(conn, self.repo, incident, "ESCALATED")
                event_on(conn, incident["id"], HistoryEventType.ACTION_EXECUTED if known_effect
                         else HistoryEventType.ACTION_REFUSED, principal,
                         "Recorded effect requires human reconciliation" if known_effect
                         else "Worker refused unsupported or unsafe effect", incident,
                         {**after, "notification_action_id": action["id"]})
                state, error = "FAILED", "safety_refusal"
            conn.execute(text("""
                UPDATE outbox_jobs SET state=:state, lease_owner=NULL, lease_expires_at=NULL,
                    completed_at=CASE WHEN :state='DONE' THEN now() ELSE NULL END,
                    attempts=attempts+1, lease_token=lease_token+1,last_error=:error
                WHERE id=:id
            """), {"state": state, "error": error, "id": job["id"]})
            return True


    def gitops_once(
        self, conn: Connection, job: dict[str, Any], incident: dict[str, Any],
        action: dict[str, Any],
    ) -> bool:
        principal = Principal("gitops-worker", Role.SRE)
        domain = action_from(action)
        table = self.repo.table("remediation_actions")
        previous = action["outcome_payload"] or {}
        outcome: dict[str, Any] = dict(previous)
        try:
            if self.gitops is None or job["payload"].get("checkpoint_id") is not None:
                raise ValueError("Scoped GitOps worker unavailable")
            if incident["status"] != "EXECUTING" or action["execution_state"] != "QUEUED":
                raise ValueError("Execution not pending")
            # Safety is checked before every new external mutation. If approval is
            # revoked or expired, do not continue a previously started external Saga.
            check_action(conn, self.repo, incident, action)
            if job["attempts"] >= 60:
                raise ValueError("GitOps poll budget exhausted")
            result = self.gitops.advance(domain, mutate=True)
            outcome = {**outcome, **result.evidence, "saga_state": result.state}
            if result.state != previous.get("saga_state"):
                event_on(conn, incident["id"], HistoryEventType.GITOPS_STEP_RECORDED, principal,
                         "GitOps step observed; independent recovery verification required",
                         {}, {"action_id": action["id"], **outcome})
            if result.state == "CI_REJECTED":
                raise ValueError("Exact CI failed; proposal PR closed")
            if result.state == "SYNCED":
                outcome["synced_observed_at"] = datetime.now(UTC).isoformat()
                conn.execute(update(table).where(table.c.id == action["id"]).values(
                    execution_state="EXECUTED", outcome_payload=outcome, dry_run_verdict="PASS",
                    external_op_ref=str(outcome["pull_request"]),
                ))
                after = transition(conn, self.repo, incident, "VERIFYING")
                event_on(conn, incident["id"], HistoryEventType.ACTION_EXECUTED, principal,
                         "Protected PR merged and controller synced; symptoms unverified",
                         incident, {**after, "notification_action_id": action["id"]})
                state, error = "DONE", None
            else:
                conn.execute(update(table).where(table.c.id == action["id"]).values(
                    outcome_payload=outcome,
                ))
                state, error = "PENDING", None
        except (DomainError, ValueError, KeyError, TypeError, IndexError,
                AttributeError, httpx.HTTPError):
            # A remote timeout might have occurred after an accepted external write.
            # Never retry an uncertain merge or automatically compensate to a bad state.
            outcome.update({"mode": "github_demo", "saga_state": (
                                "CI_REJECTED" if outcome.get("pr_closed") is True
                                else "HUMAN_RECONCILIATION_REQUIRED"),
                            "cause_removed": None, "symptom_resolved": None})
            conn.execute(update(table).where(table.c.id == action["id"]).values(
                execution_state="FAILED", outcome_payload=outcome,
            ))
            after = transition(conn, self.repo, incident, "ESCALATED")
            event_on(conn, incident["id"], HistoryEventType.INCIDENT_ESCALATED, principal,
                     "GitOps held or uncertain; inspect exact PR and controller before new action",
                     incident, {**after, "notification_action_id": action["id"]})
            state, error = "FAILED", "gitops_reconciliation_required"
        conn.execute(text("""
            UPDATE outbox_jobs SET state=:state,lease_owner=NULL,lease_expires_at=NULL,
                available_at=now()+interval '15 seconds',
                completed_at=CASE WHEN :state='DONE' THEN now() ELSE NULL END,
                attempts=attempts+1,lease_token=lease_token+1,last_error=:error
            WHERE id=:id
        """), {"state": state, "error": error, "id": job["id"]})
        return True


def main() -> None:
    db = Database.from_env()
    path = os.getenv("SIMULATED_CLUSTER_PATH")
    simulator = SimulatedCluster(Path(path)) if path else None
    github = argo = None
    gitops = None
    try:
        try:
            config = GitOpsConfig.load()
            if config is not None:
                github, argo = clients(config, os.environ["GITOPS_TOKEN_FILE"],
                                       os.environ["GITOPS_ARGO_TOKEN_FILE"])
                gitops = GitHubSaga(config, github, argo)
        except (ValueError, OSError, KeyError):
            print("Optional GitOps configuration unavailable; fixture worker remains enabled")
        worker = Worker(db, simulator, f"worker-{uuid.uuid4().hex}", gitops)
        while True:
            with stage("worker.tick"):
                worked = worker.run_once()
            if not worked:
                time.sleep(2)
    finally:
        if github is not None:
            github.close()
        if argo is not None:
            argo.close()
        db.close()


if __name__ == "__main__":
    main()
