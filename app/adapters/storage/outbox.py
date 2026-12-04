"""Durable outbox with lease fencing; dispatch must reconcile uncertain external effects."""
from __future__ import annotations

import json
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection

from app.adapters.storage.postgres import Database


class Outbox:
    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def enqueue_on(
        conn: Connection, job_id: str, dispatch_key: str, job_type: str,
        event_id: str, payload: dict[str, Any],
    ) -> dict[str, Any]:
        row = conn.execute(text("""
            INSERT INTO outbox_jobs(id,dispatch_key,job_type,event_id,payload)
            VALUES (:id,:key,:type,:event,CAST(:payload AS jsonb))
            ON CONFLICT(dispatch_key) DO NOTHING RETURNING *
        """), {"id": job_id, "key": dispatch_key, "type": job_type, "event": event_id,
               "payload": json.dumps(payload, allow_nan=False)}).mappings().one_or_none()
        if row is None:
            row = conn.execute(text("SELECT * FROM outbox_jobs WHERE dispatch_key=:key"),
                               {"key": dispatch_key}).mappings().one()
            if (
                row["event_id"] != event_id or row["job_type"] != job_type
                or row["payload"] != payload
            ):
                raise ValueError("Conflicting outbox dispatch key")
        return dict(row)

    def claim(self, owner: str, lease_seconds: int = 30) -> dict[str, Any] | None:
        if not owner or not 1 <= lease_seconds <= 300:
            raise ValueError("Invalid lease")
        with self.db.transaction() as conn:
            row = conn.execute(text("""
                WITH candidate AS (
                    SELECT id FROM outbox_jobs
                    WHERE (state='PENDING' AND available_at<=now())
                       OR (state='LEASED' AND lease_expires_at<=now())
                    ORDER BY available_at,id FOR UPDATE SKIP LOCKED LIMIT 1
                )
                UPDATE outbox_jobs j SET state='LEASED',lease_owner=:owner,
                    lease_expires_at=now()+:seconds*interval '1 second',
                    lease_token=lease_token+1,attempts=attempts+1
                FROM candidate c WHERE j.id=c.id RETURNING j.*
            """), {"owner": owner, "seconds": lease_seconds}).mappings().one_or_none()
            return dict(row) if row is not None else None

    def complete(self, job_id: str, owner: str, token: int) -> bool:
        with self.db.transaction() as conn:
            return conn.execute(text("""
                UPDATE outbox_jobs SET state='DONE',completed_at=now(),
                    lease_owner=NULL,lease_expires_at=NULL
                WHERE id=:id AND state='LEASED' AND lease_owner=:owner
                    AND lease_token=:token AND lease_expires_at>now() RETURNING id
            """), {"id": job_id, "owner": owner, "token": token}).scalar_one_or_none() is not None

    def fail(self, job_id: str, owner: str, token: int, *, retry: bool) -> bool:
        with self.db.transaction() as conn:
            return conn.execute(text("""
                UPDATE outbox_jobs SET state=CASE WHEN :retry AND attempts<3
                    THEN 'PENDING' ELSE 'FAILED' END,
                    available_at=now()+interval '5 seconds',last_error='dispatch_failed',
                    lease_owner=NULL,lease_expires_at=NULL
                WHERE id=:id AND state='LEASED' AND lease_owner=:owner
                    AND lease_token=:token AND lease_expires_at>now() RETURNING id
            """), {"id": job_id, "owner": owner, "token": token,
                   "retry": retry}).scalar_one_or_none() is not None

    def heartbeat(self, owner: str) -> None:
        with self.db.transaction() as conn:
            conn.execute(text("""
                INSERT INTO worker_heartbeats(worker_id,last_seen_at,queue_depth,oldest_job_age_sec)
                SELECT :owner,now(),count(*),
                    coalesce(greatest(0,extract(epoch from now()-min(available_at)))::int,0)
                FROM outbox_jobs WHERE state IN ('PENDING','LEASED')
                  AND job_type <> 'send_notification'
                ON CONFLICT(worker_id) DO UPDATE SET last_seen_at=excluded.last_seen_at,
                    queue_depth=excluded.queue_depth,oldest_job_age_sec=excluded.oldest_job_age_sec
            """), {"owner": owner})
