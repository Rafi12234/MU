"""Independent observer: database health metrics and audited Prometheus alert transitions."""
from __future__ import annotations

import os
import uuid
from typing import Any

import httpx
from fastapi import FastAPI
from fastapi.responses import PlainTextResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.adapters.storage.approval_timeout import expire_pending
from app.adapters.storage.postgres import Database
from app.api.auth import Principal
from app.api.routes.read import event_on
from app.core.domain.enums import HistoryEventType, Role

ALERTS = ("MuApiBurn", "MuWorkerStall", "MuSelfHealConflict", "MuObserverMissing")


def snapshot(db: Database) -> dict[str, int]:
    with db.engine.connect() as conn:
        row = conn.execute(text("""
            SELECT
              EXISTS(SELECT 1 FROM worker_heartbeats
                     WHERE last_seen_at>now()-interval '30 seconds')::int AS worker_alive,
              (SELECT count(*) FROM outbox_jobs WHERE state IN ('PENDING','LEASED')
                 AND job_type <> 'send_notification') AS queue_depth,
              (SELECT coalesce(greatest(0,extract(epoch from now()-min(available_at)))::int,0)
                 FROM outbox_jobs WHERE state IN ('PENDING','LEASED')
                 AND job_type <> 'send_notification') AS queue_age,
              (SELECT count(*) FROM remediation_actions a
                 JOIN incidents i ON i.id=a.incident_id
                 JOIN config_revisions r ON r.id=a.args->>'revision_id'
                 WHERE a.execution_state IN ('QUEUED','REFUSED')
                   AND r.self_heal_enabled AND i.status NOT IN ('RESOLVED','ESCALATED')
              ) AS self_heal_conflicts
        """)).mappings().one()
    return {k: int(v) for k, v in row.items()}


def reconcile_alerts(db: Database, states: dict[str, bool]) -> None:
    """Only authoritative Prometheus observations change alert state; unknown never clears."""
    with db.transaction() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(270124)"))
        for name, firing in states.items():
            if name not in ALERTS:
                continue
            row = conn.execute(text("""
                SELECT id FROM self_alerts WHERE alert_name=:name AND state='FIRING'
                ORDER BY fired_at DESC LIMIT 1
            """), {"name": name}).mappings().one_or_none()
            if firing and row is None:
                id_ = "SELF-" + uuid.uuid4().hex
                conn.execute(text("""
                    INSERT INTO self_alerts(id,alert_name,state,condition_detail,fired_at)
                    VALUES (:id,:name,'FIRING',:detail,now())
                """), {"id": id_, "name": name, "detail": "Prometheus rule firing"})
            elif not firing and row is not None:
                id_ = row["id"]
                conn.execute(text("""
                    UPDATE self_alerts SET state='CLEARED',cleared_at=now() WHERE id=:id
                """), {"id": id_})
            else:
                continue
            event_on(conn, id_, HistoryEventType.GUARDRAIL_TRIGGERED,
                     Principal("self-observer", Role.SRE), name, {},
                     {"alert_name": name, "state": "FIRING" if firing else "CLEARED"})


def rules_states(payload: dict[str, Any]) -> dict[str, bool]:
    if payload.get("status") != "success":
        return {}
    states: dict[str, bool] = {}
    for group in payload.get("data", {}).get("groups", []):
        for rule in group.get("rules", []):
            name = rule.get("name")
            if name in ALERTS and rule.get("health") == "ok":
                if rule.get("state") == "firing":
                    states[name] = True
                elif rule.get("state") == "inactive":
                    states[name] = False
    return states


def create_observer(db: Database | None = None) -> FastAPI:
    observer = FastAPI(title="Independent health observer", docs_url=None, redoc_url=None)

    @observer.get("/metrics")
    def metrics() -> PlainTextResponse:
        values = {"db_up": 0}
        try:
            database = db or Database.from_env()
        except ValueError:
            return PlainTextResponse("mu_db_up 0\n")
        try:
            expire_pending(database)
            values.update(snapshot(database))
            values["db_up"] = 1
            try:
                url = os.getenv("PROMETHEUS_URL", "http://metrics:9090")
                result = httpx.get(url + "/api/v1/rules", timeout=2).raise_for_status().json()
                reconcile_alerts(database, rules_states(result))
                values["prometheus_up"] = 1
            except (httpx.HTTPError, ValueError, SQLAlchemyError):
                values["prometheus_up"] = 0
        except SQLAlchemyError:
            pass
        finally:
            if db is None:
                database.close()
        return PlainTextResponse("".join(f"mu_{k} {v}\n" for k, v in values.items()))

    return observer


app = create_observer()
