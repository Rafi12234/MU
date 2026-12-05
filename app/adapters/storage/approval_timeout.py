"""Independent bounded expiration of pending approvals; never grants execution."""
from __future__ import annotations

from sqlalchemy import text

from app.adapters.storage.postgres import Database
from app.adapters.storage.repositories import Repositories
from app.api.auth import Principal
from app.api.routes.commands import transition
from app.api.routes.read import event_on
from app.core.domain.enums import HistoryEventType, Role


def expire_pending(db: Database) -> int:
    repo = Repositories(db)
    count = 0
    with db.transaction() as conn:
        # The incident row is the same serialization boundary used by approve/execute.
        rows = conn.execute(text("""
            SELECT i.* FROM incidents i
            WHERE i.status='AWAITING_APPROVAL'
              AND i.updated_at<=now()-interval '15 minutes'
              AND EXISTS(SELECT 1 FROM remediation_actions a
                         WHERE a.incident_id=i.id AND a.execution_state='PROPOSED')
            ORDER BY i.updated_at,i.id FOR UPDATE OF i SKIP LOCKED LIMIT 50
        """)).mappings().all()
        for raw in rows:
            row = dict(raw)
            after = transition(conn, repo, row, "ESCALATED")
            conn.execute(text("""
                UPDATE remediation_plans SET approval_state='ESCALATED'
                WHERE incident_id=:id AND approval_state IN ('PENDING','APPROVED')
            """), {"id": row["id"]})
            event_on(conn, row["id"], HistoryEventType.INCIDENT_ESCALATED,
                     Principal("approval-timeout-observer", Role.SRE),
                     "Approval window expired; no execution authorized", row, after)
            count += 1
    return count
