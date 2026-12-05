"""Authenticated read projections and audited SLO/incident edits."""
from __future__ import annotations

import uuid
from dataclasses import asdict
from datetime import UTC, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.encoders import jsonable_encoder
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, text
from sqlalchemy.engine import Connection

from app.adapters.notifications.inapp import record_inapp
from app.adapters.notifications.queue import record_on as record_telegram_on
from app.adapters.storage.audit_store import AuditStore
from app.adapters.storage.privacy_sanitizer import Denied, sanitize_for_purpose
from app.adapters.storage.repositories import Repositories
from app.api.auth import CurrentPrincipal, Principal
from app.api.dependencies import AppState, state
from app.core.domain.enums import (
    AutonomyLevel,
    BudgetingStrategy,
    DecisionState,
    HistoryEventType,
    IncidentStatus,
    Severity,
)
from app.core.domain.errors import InvalidInputError, NotFoundError
from app.core.domain.models import ExclusionRule, Incident, RequestObservation, SLOConfig
from app.core.domain.state_machine import IncidentStateMachine, TransitionContext
from app.core.events.types import DomainEvent
from app.core.policies.burn_ladder import (
    DEFAULT_BURN_TIERS,
    export_openslo_yaml,
    export_prometheus_rules_yaml,
)
from app.core.stages.observe import evaluate_from_requests

router = APIRouter()
State = Annotated[AppState, Depends(state)]


def encoded(value: Any) -> Any:
    return jsonable_encoder(value, custom_encoder={Decimal: str})


def incident_dto(row: dict[str, Any]) -> dict[str, Any]:
    known = (row["blast_radius"] or {}).get("budget_basis") != "unknown"
    return {
        **row, "service": row["service_id"], "blast_radius": row["blast_radius"] or None,
        "error_budget_consumed": str(row["error_budget_consumed"]) if known else None,
        "error_budget_remaining": str(row["error_budget_remaining"]) if known else None,
    }


def query_dto(row: dict[str, Any]) -> dict[str, Any]:
    scope = row["scope"] if isinstance(row["scope"], dict) else {}
    return {
        "backend": row["backend"], "query_text": row["query_text"],
        "interval_start": scope.get("interval_start"), "interval_end": scope.get("interval_end"),
        "clickable_url": scope.get("clickable_url", ""), "result_ids": row["result_ids"],
        "error": row["gap_reason"], "duration_ms": scope.get("duration_ms"),
    }


def event_on(
    conn: Connection, entity_id: str, event_type: HistoryEventType, principal: Principal,
    reason: str, before: dict[str, Any], after: dict[str, Any],
) -> str:
    stream_seq = int(conn.execute(text("""
        SELECT coalesce(max(stream_seq),0) FROM domain_events WHERE stream_id=:id
    """), {"id": entity_id}).scalar_one())
    event_id = f"EVT-{uuid.uuid4().hex}"
    event = DomainEvent(
        event_id=event_id, stream_id=entity_id, sequence=stream_seq+1, entity_id=entity_id,
        event_type=event_type, stage="operator", actor=principal.actor_id, role=principal.role,
        timestamp=datetime.now(UTC), note=reason, before_value=encoded(before),
        after_value=encoded(after),
    )
    AuditStore.append_on(conn, (event,), stream_seq)
    record_inapp(conn, event_id, event_type)
    record_telegram_on(conn, event_id, event_type, entity_id, after)
    return event_id


@router.get("/services")
def services(principal: CurrentPrincipal, app: State) -> list[dict[str, Any]]:
    principal.require("read")
    repo = app.repositories()
    with repo.db.engine.connect() as conn:
        rows = repo.list_on(conn, "services")
        deps = repo.list_on(conn, "service_dependencies", {"run_scope": "default"})
        return [
            {**row, "dependencies": sorted({
                d["callee_service_id"] for d in deps if d["caller_service_id"] == row["id"]
            })}
            for row in rows
        ]


RULES = (
    ("exclude_canary", "exclude_canary_rollout", "Canary rollout", "is_canary"),
    ("exclude_mesh_rejected", "exclude_local_rate_limiter", "Local rate limiter", "mesh_rejected"),
    ("exclude_retries", "exclude_retried_attempts", "Internal retry attempts", "is_retry_attempt"),
)


def slo_dto(
    conn: Connection, repo: Repositories, row: dict[str, Any], run_id: str | None = None,
) -> dict[str, Any]:
    rules = tuple(ExclusionRule(
        id=rid, description=description, field=field, operator="eq", value=True,
        enabled=bool(row["exclusions"].get(key, True)),
    ) for key, rid, description, field in RULES)
    config = SLOConfig(
        id=row["id"], service=row["service"], objective=Decimal(row["objective"]),
        window_days=row["window_days"], budgeting_strategy=BudgetingStrategy(row["strategy"]),
        burn_tiers=DEFAULT_BURN_TIERS, exclusions=rules,
        latency_target_ms=row["latency_target_ms"],
        low_traffic_min_requests=row["low_traffic_min_requests"],
        version=row["config_version"],
    )
    run = conn.execute(text("""
        SELECT r.run_id,r.window_start,r.window_end FROM fixture_runs r
        WHERE (CAST(:run_id AS text) IS NULL OR r.run_id=:run_id)
          AND EXISTS(SELECT 1 FROM request_observations o
                     WHERE o.run_id=r.run_id AND o.service=:service)
        ORDER BY r.created_at DESC,r.run_id DESC LIMIT 1
    """), {"service": config.service, "run_id": run_id}).mappings().one_or_none()
    result: dict[str, Any] | None = None
    if run is not None:
        table = repo.table("request_observations")
        rows = conn.execute(select(table).where(
            table.c.run_id == run["run_id"], table.c.service == config.service,
        ).order_by(table.c.timestamp, table.c.id).limit(100001)).mappings().all()
        if len(rows) > 100000:
            raise InvalidInputError("Observation window too large", "Use bounded evaluation")
        observations = [
            RequestObservation(
                observation_id=o["id"], run_id=o["run_id"],
                request_id=o["request_identity"] or o["raw_req_id"], timestamp=o["timestamp"],
                route=o["route"], service=o["service"], status_code=0, outcome=o["outcome"],
                attempt_number=o["attempt_number"], is_canary=o["is_canary"],
                mesh_rejected=o["mesh_rejected"], is_retry_attempt=o["attempt_number"] > 1,
                latency_ms=float(o["latency_ms"]), merchant_id=o["merchant_id"],
            ) for o in rows
        ]
        result_scope = len({o.request_id for o in observations})
        output = evaluate_from_requests(
            observations, config, now=run["window_end"],
            rolling_window_requests=max(1, result_scope),
        )
        if output.slo_result:
            result = encoded(asdict(output.slo_result))
            result.update({
                "run_id": run["run_id"], "raw_error_rate": encoded(output.raw_error_rate),
                "eligible_error_rate": encoded(output.eligible_error_rate),
                "budget_basis": "observed_run_only_not_full_rolling_window",
                "observed_request_count": result_scope,
                "overlap_matrix": output.exclusions.overlap_matrix if output.exclusions else {},
                "canary_error_rate": encoded(
                    output.exclusions.canary_error_rate if output.exclusions else None
                ),
                "shed_rate": encoded(output.exclusions.shed_rate if output.exclusions else None),
                "assumptions": ["HTTP status unavailable in baseline; stored outcome used"],
            })
    return {
        **row, "objective": str(config.objective), "page_burn_rate": str(row["page_burn_rate"]),
        "exclusions": [asdict(rule) for rule in rules],
        "page_windows": [5, 60], "current_evaluation": result,
    }


@router.get("/slo")
def get_slo(principal: CurrentPrincipal, app: State) -> list[dict[str, Any]]:
    principal.require("read")
    repo = app.repositories()
    with repo.db.engine.connect() as conn:
        return [slo_dto(conn, repo, row) for row in repo.list_on(conn, "slo_configs")]


@router.get("/slo/{service}/export")
def export_slo(
    service: str, principal: CurrentPrincipal, app: State,
    format: Literal["openslo", "prometheus"] = "openslo",
) -> PlainTextResponse:
    principal.require("read")
    repo = app.repositories()
    with repo.db.engine.connect() as conn:
        row = repo.get_on(conn, "slo_configs", service=service)
    config = SLOConfig(
        row["id"], service, Decimal(row["objective"]), row["window_days"],
        BudgetingStrategy(row["strategy"]), DEFAULT_BURN_TIERS,
        tuple(ExclusionRule(rid, label, field, "eq", True,
                            bool(row["exclusions"].get(key, True)))
              for key, rid, label, field in RULES),
        row["latency_target_ms"], row["low_traffic_min_requests"], row["config_version"],
    )
    result = (export_openslo_yaml(config) if format == "openslo"
              else export_prometheus_rules_yaml(config))
    return PlainTextResponse(
        result, media_type="application/yaml",
        headers={"Content-Disposition": f'attachment; filename="{format}.yaml"'},
    )


class SloEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    objective: Decimal | None = Field(None, gt=0, lt=1, decimal_places=6)
    window_days: int | None = Field(None, ge=1, le=365)
    latency_target_ms: int | None = Field(None, ge=1, le=60000)
    low_traffic_min_requests: int | None = Field(None, ge=0, le=100000)
    strategy: BudgetingStrategy | None = None
    exclusions: dict[str, bool] | None = None
    config_version: int | None = Field(None, ge=1)


@router.put("/slo/{service}")
def put_slo(
    service: str, payload: SloEdit, principal: CurrentPrincipal, app: State,
) -> dict[str, Any]:
    principal.require("slo:write")
    repo = app.repositories()
    with repo.db.transaction() as conn:
        row = repo.get_on(conn, "slo_configs", service=service)
        changes = payload.model_dump(exclude_none=True, exclude={"config_version"})
        if "exclusions" in changes and not set(changes["exclusions"]) <= {r[0] for r in RULES}:
            raise InvalidInputError("Unknown exclusion rule", "Use documented boolean rule keys")
        if not changes:
            raise InvalidInputError("Empty SLO edit", "Provide at least one configuration value")
        updated = repo.update_slo_on(
            conn, service, payload.config_version or row["config_version"],
            {**changes, "updated_at": datetime.now(UTC)}, principal.actor_id,
        )
        event_on(conn, row["id"], HistoryEventType.INDICATOR_COMPUTED, principal,
                 "SLO configuration changed", row, updated)
        return slo_dto(conn, repo, updated)


@router.get("/incidents")
def incidents(
    principal: CurrentPrincipal, app: State, severity: Severity | None = None,
    status: IncidentStatus | None = None, service: str | None = None,
) -> list[dict[str, Any]]:
    principal.require("read")
    repo = app.repositories()
    with repo.db.engine.connect() as conn:
        if service is not None:
            repo.get_on(conn, "services", id=service)
        filters = {key: val for key, val in {
            "severity": severity, "status": status, "service_id": service,
        }.items() if val is not None}
        return [incident_dto(row) for row in repo.list_on(conn, "incidents", filters)]


@router.get("/incidents/{id}")
def incident(id: str, principal: CurrentPrincipal, app: State) -> dict[str, Any]:
    principal.require("read")
    repo = app.repositories()
    with repo.db.engine.connect() as conn:
        row = repo.get_on(conn, "incidents", id=id)
        plans = repo.list_on(conn, "remediation_plans", {"incident_id": id})
        approvals = [a for p in plans for a in repo.list_on(
            conn, "approvals", {"plan_id": p["id"]}
        )]
        configs = repo.list_on(conn, "slo_configs", {"service": row["service_id"]})
        return {
            "incident": incident_dto(row), "attribution": row["attributed_cause"],
            "actions": repo.list_on(conn, "remediation_actions", {"incident_id": id}),
            "indicator": (
                slo_dto(conn, repo, configs[0], row["run_id"])["current_evaluation"]
                if configs and row["run_id"] else None
            ),
            "blast_radius": row["blast_radius"] or None,
            "evidence_links": repo.list_on(conn, "incident_observations", {"incident_id": id}),
            "query_records": [query_dto(q) for q in repo.list_on(
                conn, "query_records", {"incident_id": id}
            )],
            "plans": plans, "approvals": approvals,
            "verifications": repo.list_on(conn, "verifications", {"incident_id": id}),
            "trajectory": repo.list_on(conn, "agent_trajectories", {"incident_id": id}),
            "history": AuditStore(repo.db).history(id),
        }


class IncidentEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: str = Field(min_length=1, max_length=1000)
    actor: str
    severity: Severity | None = None
    severity_reason: str | None = Field(None, max_length=1000)
    status: Literal["NEEDS_REVIEW", "ATTRIBUTING", "PLANNING"] | None = None
    version: int | None = Field(None, ge=1)


@router.patch("/incidents/{id}")
def patch_incident(
    id: str, payload: IncidentEdit, principal: CurrentPrincipal, app: State,
) -> dict[str, Any]:
    principal.require("incident:patch")
    if payload.actor != principal.actor_id:
        raise InvalidInputError("Actor mismatch", "Actor must match authenticated session")
    repo = app.repositories()
    with repo.db.transaction() as conn:
        row = repo.get_on(conn, "incidents", id=id)
        changes: dict[str, Any] = {}
        event_type = HistoryEventType.SEVERITY_CHANGED
        if payload.severity:
            changes.update(severity=payload.severity, severity_reason=payload.severity_reason
                           or payload.reason)
        if payload.status:
            domain = Incident(
                id=id, service=row["service_id"], summary=row["summary"],
                severity=Severity(row["severity"]), severity_reason=row["severity_reason"],
                status=IncidentStatus(row["status"]),
                decision_state=DecisionState(row["decision_state"]),
                autonomy_level=AutonomyLevel(row["autonomy_level"]),
                error_budget_consumed=row["error_budget_consumed"],
                error_budget_remaining=row["error_budget_remaining"], version=row["version"],
                created_at=row["created_at"], updated_at=row["updated_at"],
            )
            transition = IncidentStateMachine.transition(
                domain, IncidentStatus(payload.status),
                TransitionContext(actor=principal.actor_id, reason=payload.reason),
            )
            changes["status"] = transition.new_status.value
            event_type = transition.event_type
        if not changes:
            raise InvalidInputError("Empty incident edit", "Provide severity or status")
        updated = repo.update_incident_on(
            conn, id, payload.version or row["version"],
            {**changes, "updated_at": datetime.now(UTC)},
        )
        event_on(conn, id, event_type, principal, payload.reason, row, updated)
        return incident_dto(updated)


@router.get("/history/{entity_id}")
def history(entity_id: str, principal: CurrentPrincipal, app: State) -> list[dict[str, Any]]:
    principal.require("read")
    rows = AuditStore(app.database()).history(entity_id)
    if not rows and entity_id != "GLOBAL-CONTROL":
        raise NotFoundError("No history found", "Check exact entity identifier")
    return rows


@router.get("/events")
def events(
    principal: CurrentPrincipal, app: State, after: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=1000)] = 100,
) -> list[dict[str, Any]]:
    principal.require("read")
    return AuditStore(app.database()).events_after(after, limit)


@router.get("/observations")
def observations(
    principal: CurrentPrincipal, app: State, service: str | None = None,
    run_id: str | None = None, window_start: datetime | None = None,
    window_end: datetime | None = None,
    kind: Literal["request", "metric", "log", "span"] | None = None,
    limit: Annotated[int, Query(ge=1, le=5000)] = 500,
) -> dict[str, Any]:
    principal.require("read")
    if any(dt is not None and dt.tzinfo is None for dt in (window_start, window_end)):
        raise InvalidInputError("Invalid time window", "Use timezone-aware timestamps")
    if window_start and window_end and window_start >= window_end:
        raise InvalidInputError("Invalid time window", "End must be later than start")
    repo = app.repositories()
    result: dict[str, Any] = {
        "requests": [], "metrics": [], "logs": [], "spans": [], "query_records": [], "gaps": [],
    }
    with repo.db.engine.connect() as conn:
        if service:
            repo.get_on(conn, "services", id=service)
        if run_id:
            repo.get_on(conn, "fixture_runs", run_id=run_id)
        else:
            run_id = conn.execute(text("""
                SELECT run_id FROM fixture_runs ORDER BY created_at DESC,run_id DESC LIMIT 1
            """)).scalar_one_or_none()
        if run_id is None:
            result["gaps"].append({"gap_type": "NO_DATA", "backend": "fixture",
                                  "description": "No persisted run", "degraded": True})
            return result
        for k, key, table_name, time_col in (
            ("request", "requests", "request_observations", "timestamp"),
            ("metric", "metrics", "metric_series", "window_start"),
            ("log", "logs", "log_lines", "timestamp"),
            ("span", "spans", "trace_spans", "started_at"),
        ):
            if kind and kind != k:
                continue
            table = repo.table(table_name)
            columns = [c for c in table.c if not c.name.startswith("restricted_")]
            stmt = select(*columns).where(table.c.run_id == run_id)
            if service:
                if k == "metric":
                    stmt = stmt.where(table.c.labels["service"].astext == service)
                else:
                    stmt = stmt.where(table.c.service == service)
            if window_start:
                stmt = stmt.where(table.c[time_col] >= window_start)
            if window_end:
                stmt = stmt.where(table.c[time_col] < window_end)
            rows = [dict(r) for r in conn.execute(
                stmt.order_by(table.c[time_col], table.c.id).limit(limit)
            ).mappings()]
            if k == "log":
                for row in rows:
                    clean = sanitize_for_purpose(
                        {"summary": row["message"]}, principal.role, "internal_ui", "read log"
                    )
                    if isinstance(clean, Denied):
                        row["message"] = "[restricted]"
            result[key] = rows
        result["run_id"] = run_id
        if not any(result[k] for k in ("requests", "metrics", "logs", "spans")):
            result["gaps"].append({"gap_type": "NO_DATA", "backend": "fixture",
                                  "description": "No matching observations", "degraded": True})
    return result


@router.get("/incidents/{id}/evidence")
def linked_evidence(id: str, principal: CurrentPrincipal, app: State) -> list[dict[str, Any]]:
    principal.require("read")
    repo = app.repositories()
    result: list[dict[str, Any]] = []
    tables = {"request": "request_observations", "metric": "metric_series",
              "log": "log_lines", "span": "trace_spans", "revision": "config_revisions"}
    with repo.db.engine.connect() as conn:
        incident = repo.get_on(conn, "incidents", id=id)
        links = repo.list_on(conn, "incident_observations", {"incident_id": id}, limit=1000)
        for kind, name in tables.items():
            ids = [link["observation_id"] for link in links if link["observation_kind"] == kind]
            if not ids:
                continue
            table = repo.table(name)
            cols = [c for c in table.c if not c.name.startswith("restricted_")]
            rows = conn.execute(select(*cols).where(
                table.c.run_id == incident["run_id"], table.c.id.in_(ids),
            ).order_by(table.c.id)).mappings()
            for row in rows:
                data = encoded(dict(row))
                # Raw provenance and merchant/request identifiers are not required for display.
                for key in ("merchant_id", "raw_req_id", "request_identity", "request_id",
                            "author", "merger", "source_actor", "service_account", "provenance"):
                    data.pop(key, None)
                check = sanitize_for_purpose(data, principal.role, "internal_ui", "linked evidence")
                result.append({"kind": kind, "id": row["id"],
                               "data": {"restricted": True} if isinstance(check, Denied)
                               else check.data})
    return result
