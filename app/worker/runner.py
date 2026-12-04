"""Independent fixture worker: recheck safety and reconcile durable simulated effects."""
from __future__ import annotations

import os
import time
import uuid
from pathlib import Path

from sqlalchemy import text, update

from app.adapters.git_remediation.simulated import SimulatedCluster
from app.adapters.storage.outbox import Outbox
from app.adapters.storage.postgres import Database
from app.adapters.storage.repositories import Repositories
from app.api.auth import Principal
from app.api.routes.commands import action_from, check_action, locked, transition
from app.api.routes.read import event_on
from app.core.domain.enums import HistoryEventType, Role
from app.core.domain.errors import DomainError


class Worker:
    def __init__(self, db: Database, simulator: SimulatedCluster | None, owner: str) -> None:
        self.db = db
        self.repo = Repositories(db)
        self.simulator = simulator
        self.owner = owner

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
            domain = action_from(action)
            principal = Principal("fixture-worker", Role.SRE)
            table = self.repo.table("remediation_actions")
            try:
                if self.simulator is None:
                    raise ValueError("Fixture simulator not configured")
                # Reconcile a previously committed effect before considering another execution.
                outcome = self.simulator.reconcile(domain)
                if outcome is None:
                    if incident["status"] != "EXECUTING" or action["execution_state"] != "QUEUED":
                        raise ValueError("Execution no longer pending")
                    check_action(conn, self.repo, incident, action)
                    run = self.repo.get_on(conn, "fixture_runs", run_id=incident["run_id"])
                    if run["adapter_mode"] != "fixture":
                        raise ValueError("Live remediation disabled")
                    self.simulator.dry_run(domain)
                    outcome = self.simulator.execute(domain)
                conn.execute(update(table).where(table.c.id == action["id"]).values(
                    execution_state="EXECUTED", outcome_payload=outcome, dry_run_verdict="PASS",
                ))
                after = transition(conn, self.repo, incident, "VERIFYING")
                event_on(conn, incident["id"], HistoryEventType.ACTION_EXECUTED, principal,
                         "Simulated effect recorded; actual recovery unverified", incident, after)
                state, error = "DONE", None
            except (DomainError, ValueError):
                conn.execute(update(table).where(table.c.id == action["id"]).values(
                    execution_state="REFUSED", outcome_payload={"mode": "simulated",
                                                               "reason": "Safety refusal"},
                ))
                after = transition(conn, self.repo, incident, "ESCALATED")
                event_on(conn, incident["id"], HistoryEventType.ACTION_REFUSED, principal,
                         "Worker refused unsupported or unsafe effect", incident, after)
                state, error = "FAILED", "safety_refusal"
            conn.execute(text("""
                UPDATE outbox_jobs SET state=:state, lease_owner=NULL, lease_expires_at=NULL,
                    completed_at=CASE WHEN :state='DONE' THEN now() ELSE NULL END,
                    attempts=attempts+1, lease_token=lease_token+1,last_error=:error
                WHERE id=:id
            """), {"state": state, "error": error, "id": job["id"]})
            return True


def main() -> None:
    db = Database.from_env()
    path = os.getenv("SIMULATED_CLUSTER_PATH")
    simulator = SimulatedCluster(Path(path)) if path else None
    worker = Worker(db, simulator, f"worker-{uuid.uuid4().hex}")
    try:
        while True:
            if not worker.run_once():
                time.sleep(2)
    finally:
        db.close()


if __name__ == "__main__":
    main()
