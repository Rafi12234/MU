"""Independent leased Telegram outbox consumer. No incident state mutations."""
from __future__ import annotations

import hashlib
import html
import logging
import time
import uuid
from typing import Any

import httpx
from sqlalchemy import text

from app.adapters.notifications.audit import delivery_event_on
from app.adapters.notifications.message import SILENT, TITLES
from app.adapters.notifications.telegram import (
    Delivery,
    TelegramNotifier,
    chat_for_alias,
    token_from_env,
)
from app.adapters.storage.postgres import Database
from app.adapters.storage.privacy_sanitizer import Denied, sanitize_for_purpose
from app.core.domain.enums import Role
from app.extension_flags import telegram_enabled

MAX_ATTEMPTS = 5


class Worker:
    def __init__(self, db: Database, notifier: TelegramNotifier, owner: str) -> None:
        self.db, self.notifier, self.owner = db, notifier, owner

    def claim(self) -> dict[str, Any] | None:
        with self.db.transaction() as conn:
            conn.execute(text("SELECT pg_advisory_xact_lock(6181801)"))
            row = conn.execute(text("""
                SELECT j.*, n.payload_digest,n.recipient_alias,n.kind AS notification_kind,
                    (j.available_at<=now() AND
                     (j.state='PENDING' OR j.lease_expires_at<=now())) AS ready
                FROM outbox_jobs j JOIN notifications n ON n.id=j.id
                JOIN domain_events e ON e.id=j.event_id
                WHERE j.job_type='send_notification' AND n.channel='telegram'
                AND j.state IN ('PENDING','LEASED')
                ORDER BY e.audit_seq,j.id LIMIT 1 FOR UPDATE OF j,n
            """)).mappings().one_or_none()
            if row is None or not row["ready"]:
                return None
            if row["attempts"] >= MAX_ATTEMPTS:
                conn.execute(text("""
                    UPDATE outbox_jobs SET state='FAILED',lease_owner=NULL,lease_expires_at=NULL,
                    last_error='retry_budget_exhausted' WHERE id=:id
                """), {"id": row["id"]})
                conn.execute(text("""
                    UPDATE notifications SET state='FAILED',last_error='retry_budget_exhausted'
                    WHERE id=:id
                """), {"id": row["id"]})
                delivery_event_on(conn, row["id"], row["event_id"], row["notification_kind"],
                                  row["recipient_alias"], row["payload_digest"],
                                  "FAILED", row["attempts"], "retry_budget_exhausted")
                return None
            conn.execute(text("""
                UPDATE outbox_jobs SET state='LEASED',lease_owner=:owner,
                  lease_expires_at=now()+interval '60 seconds',lease_token=lease_token+1,
                  attempts=attempts+1 WHERE id=:id
            """), {"id": row["id"], "owner": self.owner})
            return {**row, "lease_token": row["lease_token"]+1, "attempts": row["attempts"]+1}

    def deliver(self, job: dict[str, Any]) -> Delivery:
        try:
            payload = job["payload"]
            message = payload["message"]
            if (payload["notification_id"] != job["id"]
                    or payload["recipient_alias"] != job["recipient_alias"]
                    or payload["kind"] != job["notification_kind"]
                    or payload["kind"] not in TITLES
                    or hashlib.sha256(message.encode()).hexdigest() != job["payload_digest"]):
                return Delivery("BLOCKED", "payload_binding_mismatch")
            plain = html.unescape(message)
            clean = sanitize_for_purpose({"summary": plain}, Role.SRE,
                                         "chat_notification", "operator_alert")
            if isinstance(clean, Denied) or clean.data != {"summary": plain}:
                return Delivery("BLOCKED", "privacy_denied")
            if html.escape(plain, quote=True) != message:
                return Delivery("BLOCKED", "invalid_encoding")
            chat = chat_for_alias(job["recipient_alias"])
            if not chat:
                return Delivery("BLOCKED", "recipient_unconfigured")
            return self.notifier.send(chat, message, silent=payload["kind"] in SILENT)
        except (KeyError, ValueError, TypeError, AttributeError):
            return Delivery("BLOCKED", "invalid_payload")

    def finish(self, job: dict[str, Any], result: Delivery) -> None:
        pending = result.state == "RETRY" and job["attempts"] < MAX_ATTEMPTS
        state = "PENDING" if pending else ("DONE" if result.state == "SENT" else "FAILED")
        notification = "PENDING" if pending else (
            result.state if result.state in {"SENT", "BLOCKED"} else "FAILED"
        )
        with self.db.transaction() as conn:
            updated: str | None = conn.execute(text("""
                UPDATE outbox_jobs SET state=:state,lease_owner=NULL,lease_expires_at=NULL,
                    last_error=:error,available_at=now()+:delay*interval '1 second',
                    completed_at=CASE WHEN :state='DONE' THEN now() ELSE NULL END
                WHERE id=:id AND state='LEASED' AND lease_owner=:owner AND lease_token=:lease
                  AND lease_expires_at>now() RETURNING id
            """), {"state": state, "error": result.error, "delay": max(1, result.retry_after),
                   "id": job["id"], "owner": self.owner, "lease": job["lease_token"]}
            ).scalar_one_or_none()
            if updated is not None:
                conn.execute(text("""
                    UPDATE notifications SET state=:state,attempts=:attempts,last_error=:error
                    WHERE id=:id
                """), {"state": notification, "attempts": job["attempts"],
                       "error": result.error, "id": job["id"]})
                delivery_event_on(conn, job["id"], job["event_id"], job["notification_kind"],
                                  job["recipient_alias"], job["payload_digest"],
                                  notification, job["attempts"], result.error)

    def run_once(self) -> bool:
        if not telegram_enabled():
            return False
        job = self.claim()
        if job is None:
            return False
        result = self.deliver(job)
        self.finish(job, result)
        return True


def main() -> None:
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(logging.CRITICAL)
    if not telegram_enabled():
        print("Telegram disabled")
        return
    db = Database.from_env()
    try:
        with httpx.Client(trust_env=False, follow_redirects=False) as client:
            notifier = TelegramNotifier(token_from_env(), client)
            worker = Worker(db, notifier, "telegram-" + uuid.uuid4().hex)
            while telegram_enabled():
                try:
                    worker.run_once()
                except Exception:
                    print("Telegram worker unavailable; retrying")
                    time.sleep(10)
                time.sleep(1.1)
    except (ValueError, OSError):
        print("Telegram credential missing or invalid; no external delivery")
    finally:
        db.close()


if __name__ == "__main__":
    main()
