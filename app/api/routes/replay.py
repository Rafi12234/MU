"""Authenticated replay and bounded evidence analysis; no implicit execution."""
from __future__ import annotations

import asyncio
import os
import uuid
from dataclasses import asdict
from decimal import Decimal
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import select, text, update

from app.adapters.fixtures.adapters import FixtureLogQuery, FixtureMetricsQuery, FixtureTraceQuery
from app.adapters.fixtures.ingest import SCENARIOS, load_pinned, persist
from app.adapters.reasoning.bounded import BoundedReasoning, RulesReasoning
from app.adapters.reasoning.context import diff_value, observed_context, safe_item
from app.adapters.reasoning.gemini import GeminiTransport
from app.adapters.reasoning.learning import FeedbackReasoning, LearningStore
from app.adapters.storage.repositories import Repositories
from app.adapters.telemetry.loki_adapter import LokiLogAdapter
from app.adapters.telemetry.otel_replayer import OTelReplayer
from app.adapters.telemetry.prometheus_adapter import PrometheusMetricsAdapter
from app.adapters.telemetry.tempo_adapter import TempoTraceAdapter
from app.api.auth import CurrentPrincipal
from app.api.routes.commands import Command, locked, new_id, require_actor, transition
from app.api.routes.read import RULES, State, encoded, event_on
from app.core.domain.enums import AutonomyLevel, BudgetingStrategy, HistoryEventType
from app.core.domain.errors import InvalidStateTransitionError
from app.core.domain.models import ExclusionRule, ServiceNode, SLOConfig
from app.core.policies.burn_ladder import DEFAULT_BURN_TIERS
from app.core.ports.reasoning import ReasoningPort
from app.core.stages.advanced_evidence import diagnostics
from app.core.stages.correlate_blast import compute_blast_radius
from app.core.stages.observe import evaluate_from_requests

router = APIRouter()


class ReplayInput(Command):
    scenario: str = Field(min_length=1, max_length=64, pattern="^(?:[A-P]|variant-[a-z0-9-]+)$")
    run_id: str = Field(min_length=1, max_length=80, pattern="^[A-Za-z0-9_-]+$")
    telemetry: Literal["fixture", "live"] = "fixture"


@router.get("/scenarios")
def scenarios(principal: CurrentPrincipal) -> dict[str, Any]:
    principal.require("read")
    return {"scenarios": sorted(SCENARIOS), "quarantined": ["Q", "R"]}


@router.get("/runs")
def runs(principal: CurrentPrincipal, app: State) -> list[dict[str, Any]]:
    principal.require("read")
    return app.repositories().list("fixture_runs")


def detect(repo: Repositories, bundle: Any, principal: Any) -> list[str]:
    ids: list[str] = []
    with repo.db.transaction() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:run))"),
                     {"run": bundle.run_id})
        existing = repo.list_on(conn, "incidents", {"run_id": bundle.run_id})
        if existing:
            return [row["id"] for row in existing]
        services = repo.list_on(conn, "services")
        deps = repo.list_on(conn, "service_dependencies", {"run_scope": "default"})
        topology = {s["id"]: ServiceNode(
            s["id"], s["name"], s["owning_team"], s["on_edge_path"],
            tuple(d["callee_service_id"] for d in deps if d["caller_service_id"] == s["id"]),
        ) for s in services}
        control = repo.get_on(conn, "global_agent_control", singleton_id=1)
        for row in repo.list_on(conn, "slo_configs"):
            svc = row["service"]
            scoped = [o for o in bundle.requests if o.service == svc]
            if not scoped or svc not in topology:
                continue
            config = SLOConfig(
                row["id"], svc, Decimal(row["objective"]), row["window_days"],
                BudgetingStrategy(row["strategy"]), DEFAULT_BURN_TIERS,
                tuple(ExclusionRule(rid, label, field, "eq", True,
                                    bool(row["exclusions"].get(key, True)))
                      for key, rid, label, field in RULES),
                row["latency_target_ms"], row["low_traffic_min_requests"], row["config_version"],
            )
            output = evaluate_from_requests(
                scoped, config, now=bundle.window_end,
                on_edge_path=topology[svc].on_edge_path,
                rolling_window_requests=max(1, len({o.request_id for o in scoped})),
            )
            slo = output.slo_result
            if slo is None or slo.sli_value >= config.objective:
                continue
            blast = compute_blast_radius(svc, topology, slo, scoped)
            inc_id = new_id("INC")
            record = repo.insert_on(conn, "incidents", {
                "id": inc_id, "run_id": bundle.run_id, "service_id": svc,
                "summary": "Observed fixture SLI below objective; attribution unconfirmed",
                "severity": blast.severity.value, "severity_reason": blast.severity_reason,
                "autonomy_level": control["default_autonomy_level"],
                "blast_radius": encoded(asdict(blast)),
                "error_budget_consumed": slo.error_budget_consumed,
                "error_budget_remaining": slo.error_budget_remaining,
            })
            event_on(conn, inc_id, HistoryEventType.INCIDENT_DETECTED, principal,
                     "Fixture SLI breach (observed run budget only)", {}, record)
            after = transition(conn, repo, record, "ATTRIBUTING")
            event_on(conn, inc_id, HistoryEventType.STAGE_TRANSITIONED, principal,
                     "Evidence review started", record, after)
            for kind, table_name in (("log", "log_lines"), ("span", "trace_spans"),
                                     ("metric", "metric_series"), ("revision", "config_revisions")):
                table = repo.table(table_name)
                query = select(table.c.id).where(table.c.run_id == bundle.run_id)
                if kind in {"log", "span"}:
                    query = query.where(table.c.service.in_(blast.affected_services))
                evidence: Any
                for evidence in conn.execute(query.limit(500)).scalars():
                    repo.insert_on(conn, "incident_observations", {
                        "incident_id": inc_id, "observation_kind": kind,
                        "observation_id": evidence,
                    })
            for obs in [o for o in scoped if o.outcome == "error"][:100]:
                repo.insert_on(conn, "incident_observations", {
                    "incident_id": inc_id, "observation_kind": "request",
                    "observation_id": obs.observation_id,
                })
            ids.append(inc_id)
    return ids


@router.post("/replay")
async def replay(payload: ReplayInput, principal: CurrentPrincipal, app: State) -> dict[str, Any]:
    principal.require("plan:write")
    require_actor(principal, payload.actor)
    bundle, raw = await asyncio.to_thread(load_pinned, payload.scenario, payload.run_id)
    repo = await asyncio.to_thread(app.repositories)
    created = await asyncio.to_thread(persist, repo, payload.scenario, bundle, raw)
    incidents = await asyncio.to_thread(detect, repo, bundle, principal)
    metric_evidence = (await asyncio.to_thread(diagnostics, bundle.metrics, bundle.window_end)
                       if not bundle.requests else None)
    # Remote replay is explicitly opt-in and never repeated after uncertain dispatch.
    remote: dict[str, Any] | None = None
    if payload.telemetry == "live" and created and any(
        m.labels.get("mu_sample_type") for m in bundle.metrics
    ):
        remote = {"degraded": True, "limitation": "Advanced cumulative OTLP export not enabled"}
    elif payload.telemetry == "live" and created:
        # Keep original timestamps and report gaps; no inferred success.
        replayer = OTelReplayer(os.getenv("OTEL_HTTP_ENDPOINT") or "http://collector:4318")
        result = await replayer.replay_batch(bundle.run_id, sequence=1, metrics=bundle.metrics)
        remote = encoded(asdict(result))
        remote["limitation"] = "Fixture metrics exported; raw logs/traces retained locally"
    return {"run_id": bundle.run_id, "created": created, "incident_ids": incidents,
            "telemetry_replay": remote, "mode": "fixture", "metric_evidence": metric_evidence,
            "unknown_ids": bundle.unknown_identifiers,
            "evaluation_gap": (None if bundle.requests else
                               "Eligible edge SLI unproven; see observed metric diagnostics"),
            "observation_counts": {"requests": len(bundle.requests),
                                   "metric_samples": sum(len(m.samples) for m in bundle.metrics),
                                   "logs": len(bundle.logs), "spans": len(bundle.traces),
                                   "revisions": len(bundle.revisions)}}


class AnalyzeInput(Command):
    telemetry: Literal["fixture", "live"] = "fixture"


@router.post("/incidents/{id}/analyze")
async def analyze(id: str, payload: AnalyzeInput, principal: CurrentPrincipal,
                  app: State) -> dict[str, Any]:
    principal.require("attribution:write")
    require_actor(principal, payload.actor)
    repo = await asyncio.to_thread(app.repositories)
    with repo.db.engine.connect() as conn:
        row = repo.get_on(conn, "incidents", id=id)
        if row["status"] != "ATTRIBUTING":
            raise InvalidStateTransitionError("Attribution not pending", "Require ATTRIBUTING")
        run = repo.get_on(conn, "fixture_runs", run_id=row["run_id"])
        links = repo.list_on(conn, "incident_observations", {"incident_id": id}, limit=5000)
        revisions = repo.list_on(conn, "config_revisions", {"run_id": row["run_id"]})
        observed = observed_context(conn, repo, row, links)
    svc, start, end = row["service_id"], run["window_start"], run["window_end"]
    if payload.telemetry == "live":
        batches = await asyncio.gather(
            PrometheusMetricsAdapter(os.getenv("PROMETHEUS_URL") or "http://metrics:9090")
            .query(svc, start, end, incident_id=id),
            LokiLogAdapter(os.getenv("LOKI_URL") or "http://logs:3100")
            .query(svc, start, end, incident_id=id),
            TempoTraceAdapter(os.getenv("TEMPO_URL") or "http://traces:3200")
            .query(svc, start, end, incident_id=id),
        )
    else:
        bundle, _ = await asyncio.to_thread(load_pinned, run["scenario_code"], run["run_id"])
        batches = await asyncio.gather(
            FixtureMetricsQuery(bundle).query(svc, start, end, incident_id=id),
            FixtureLogQuery(bundle).query(svc, start, end, incident_id=id),
            FixtureTraceQuery(bundle).query(svc, start, end, incident_id=id),
        )
    known = [item["id"] for item in observed["observations"]]
    linked_revisions = {link["observation_id"] for link in links
                        if link["observation_kind"] == "revision"}
    candidates = [{
        "candidate_id": rev["id"], "object_kind": rev["object_kind"],
        "object_name": rev["object_name"], "field": rev["field"],
        "previous_value": rev["previous_value"], "current_value": rev["current_value"],
        "change_event": rev["id"], "actor": rev["author"] or "unknown",
        "observed_diff": [diff_value(rev["previous_value"]), diff_value(rev["current_value"])],
        "effective_time": str(rev["effective_at"] or rev["committed_at"]),
        "source_type": rev["source_type"],
        "corroborated": False, "evidence_ids": [],
    } for rev in revisions[:6] if rev["id"] in linked_revisions]
    candidates = [c for c in candidates if safe_item({
        k: v for k, v in c.items() if k not in {"actor", "previous_value", "current_value"}
    })]
    known.extend(c["candidate_id"] for c in candidates)
    context = {
        "incident_id": id, "service": svc, "summary": row["summary"],
        "evidence_ids": known, "candidates": candidates,
        "metrics": {**observed, "requested_query_mode": payload.telemetry,
                    "series_count": sum(len(b.metrics) for b in batches),
                    "log_count": sum(len(b.logs) for b in batches),
                    "span_count": sum(len(b.traces) for b in batches)},
    }
    # Without mechanism-specific causal corroboration, the model must abstain.
    transport = None
    base: ReasoningPort = RulesReasoning()
    try:
        if os.getenv("REASONING_ADAPTER", "gemini") == "gemini":
            try:
                transport = GeminiTransport()
                base = BoundedReasoning(transport)
            except ValueError:
                pass
        proposal = await FeedbackReasoning(base, LearningStore(repo)).step(context, (), {})
    finally:
        if transport is not None:
            await transport.close()
    provider = ("gemini" if transport is not None and proposal.trajectory_steps
                and not proposal.degraded else "unavailable_or_rules")
    gaps = [encoded(asdict(g)) for b in batches for g in b.gaps]
    with repo.db.transaction() as conn:
        current = locked(conn, repo, id)
        if current["version"] != row["version"]:
            raise InvalidStateTransitionError("Incident changed", "Refresh and retry analysis")
        for batch in batches:
            for q in batch.queries:
                repo.insert_on(conn, "query_records", {
                    "id": new_id("QUERY"), "incident_id": id, "backend": q.backend,
                    "query_text": q.query_text, "result_ids": list(q.result_ids),
                    "result_count": len(q.result_ids), "gap_reason": q.error,
                    "scope": {"interval_start": q.interval_start.isoformat(),
                              "interval_end": q.interval_end.isoformat(),
                              "clickable_url": q.clickable_url, "duration_ms": q.duration_ms},
                })
        agent_run = uuid.uuid4().hex
        for step in proposal.trajectory_steps:
            repo.insert_on(conn, "agent_trajectories", {
                "incident_id": id, "step_number": step.step_index,
                "input_digest": step.input_digest, "reasoning_summary": step.reasoning_summary,
                "tool_name": step.tool_name, "tool_args": step.tool_args,
                "tool_result": {"summary": step.tool_result_summary},
                "guardrail_decisions": list(step.guard_decisions),
                "duration_ms": round(step.duration_ms), "token_count": step.tokens_used,
                "model_version": step.model_version, "agent_run_id": agent_run,
            })
        after = transition(conn, repo, current, "NEEDS_REVIEW", decision_state="UNCONFIRMED")
        event_on(conn, id, HistoryEventType.CAUSE_DECLINED, principal,
                 "Causal corroboration pending; human review", current,
                 {**after, "notification_provider": provider})
    return {"incident_id": id, "proposal": encoded(asdict(proposal)), "gaps": gaps,
            "status": "NEEDS_REVIEW", "telemetry": payload.telemetry, "provider": provider,
            "federated_model": "not_promoted"}


class ControlInput(Command):
    version: int = Field(ge=1)
    default_autonomy_level: AutonomyLevel
    kill_switch_active: bool
    reason: str = Field(min_length=1, max_length=500)


@router.get("/agent/control")
def control(principal: CurrentPrincipal, app: State) -> dict[str, Any]:
    principal.require("read")
    with app.database().engine.connect() as conn:
        return app.repositories().get_on(conn, "global_agent_control", singleton_id=1)


@router.put("/agent/control")
def change_control(
    payload: ControlInput, principal: CurrentPrincipal, app: State,
) -> dict[str, Any]:
    principal.require("agent:control")
    require_actor(principal, payload.actor)
    repo = app.repositories()
    with repo.db.transaction() as conn:
        table = repo.table("global_agent_control")
        before = dict(conn.execute(select(table).with_for_update()).mappings().one())
        if before["version"] != payload.version:
            raise InvalidStateTransitionError("Stale control version", "Reload controls")
        level = "L0" if payload.kill_switch_active else payload.default_autonomy_level.value
        after = dict(conn.execute(update(table).where(table.c.singleton_id == 1).values(
            version=payload.version+1, default_autonomy_level=level,
            kill_switch_active=payload.kill_switch_active,
            changed_by=principal.actor_id, reason=payload.reason, updated_at=text("now()"),
        ).returning(*table.c)).mappings().one())
        event_on(conn, "GLOBAL-CONTROL", HistoryEventType.KILL_SWITCH_ACTIVATED
                 if payload.kill_switch_active else HistoryEventType.AGENT_RESUMED,
                 principal, payload.reason, before, after)
        return after
