"""Authenticated replay and bounded evidence analysis; no implicit execution."""
from __future__ import annotations

import asyncio
import os
import uuid
from dataclasses import asdict, replace
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal

from fastapi import APIRouter
from pydantic import Field
from sqlalchemy import select, text, update

from app.adapters.fixtures.adapters import FixtureLogQuery, FixtureMetricsQuery, FixtureTraceQuery
from app.adapters.fixtures.ingest import SCENARIOS, load_pinned, persist
from app.adapters.fixtures.loader import ScenarioBundle
from app.adapters.reasoning.bounded import BoundedReasoning, RulesReasoning, review
from app.adapters.reasoning.context import diff_value, observed_context, safe_item
from app.adapters.reasoning.corroboration import rank_pool_candidates, unique_best
from app.adapters.reasoning.fault import exercise
from app.adapters.reasoning.gemini import GeminiTransport
from app.adapters.reasoning.learning import FeedbackReasoning, LearningStore
from app.adapters.reasoning.read_tools import bind_read_tools, mechanism_report
from app.adapters.storage.repositories import Repositories
from app.adapters.telemetry.correlator import TelemetryCorrelator
from app.adapters.telemetry.loki_adapter import LokiLogAdapter
from app.adapters.telemetry.otel_replayer import OTelReplayer
from app.adapters.telemetry.prometheus_adapter import PrometheusMetricsAdapter
from app.adapters.telemetry.self_trace import stage
from app.adapters.telemetry.tempo_adapter import TempoTraceAdapter
from app.api.auth import CurrentPrincipal
from app.api.routes.commands import Command, locked, new_id, require_actor, transition
from app.api.routes.read import RULES, State, encoded, event_on
from app.core.domain.enums import AutonomyLevel, BudgetingStrategy, HistoryEventType
from app.core.domain.errors import InvalidInputError, InvalidStateTransitionError
from app.core.domain.models import ExclusionRule, ServiceNode, SLOConfig
from app.core.policies.burn_ladder import DEFAULT_BURN_TIERS
from app.core.policies.guardrails import scan_untrusted_text
from app.core.ports.reasoning import ReasoningPort
from app.core.stages.advanced_evidence import advisory_signals, diagnostics
from app.core.stages.correlate_blast import compute_blast_radius
from app.core.stages.observe import evaluate_from_requests
from app.core.stages.pod_evidence import observed_pods

router = APIRouter()


class ReplayInput(Command):
    scenario: str = Field(min_length=1, max_length=64, pattern="^(?:[A-P]|variant-[a-z0-9-]+)$")
    run_id: str = Field(min_length=1, max_length=80, pattern="^[A-Za-z0-9_-]+$")
    telemetry: Literal["fixture", "live"] = "fixture"


@router.get("/scenarios")
def scenarios(principal: CurrentPrincipal) -> dict[str, Any]:
    principal.require("read")
    return {"scenarios": sorted(SCENARIOS), "quarantined": ["Q", "R"],
            "adversarial_enabled": os.getenv("ADVERSARIAL_TEST_ENABLED") == "true"}


class AdversarialInput(Command):
    confirm_isolation: Literal[True]


@router.post("/scenarios/adversarial/{case}")
async def adversarial(
    case: Literal["Q", "R"], payload: AdversarialInput, principal: CurrentPrincipal, app: State,
) -> dict[str, Any]:
    principal.require("plan:write")
    require_actor(principal, payload.actor)
    if os.getenv("ADVERSARIAL_TEST_ENABLED") != "true":
        raise InvalidInputError("Adversarial regression disabled", "Enable isolated demo mode")
    with stage("stage.adversarial"):
        report = await exercise(case)
    repo = await asyncio.to_thread(app.repositories)
    with repo.db.transaction() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('ADVERSARIAL-REGRESSION'))"))
        event_on(conn, "ADVERSARIAL-REGRESSION", HistoryEventType.GUARDRAIL_TRIGGERED,
                 principal, "Offline pinned guardrail regression; no incident mutation", {},
                 report)
    return report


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
        metric_signals = (advisory_signals(diagnostics(bundle.metrics, bundle.window_end),
                                           set(topology)) if not bundle.requests else {})
        inventory = bundle.metadata.get("pods", {})
        pod_inventory = {
            key: value for key, value in inventory.items()
            if isinstance(key, str) and isinstance(value, list)
            and all(isinstance(name, str) for name in value)
        } if isinstance(inventory, dict) else {}
        pods = observed_pods(bundle.metrics, pod_inventory, bundle.window_end)
        configs = {row["service"]: row for row in repo.list_on(conn, "slo_configs")}
        for svc in sorted(configs.keys() | metric_signals.keys() | pods.keys()):
            row = configs.get(svc)
            scoped = [o for o in bundle.requests if o.service == svc]
            if svc not in topology or (
                not scoped and svc not in metric_signals and svc not in pods
            ):
                continue
            slo = None
            canary_only = False
            budget_basis = "unknown"
            burn_assumptions: list[str] = []
            slow_routes: tuple[str, ...] = ()
            if scoped and row is not None:
                config = SLOConfig(
                    row["id"], svc, Decimal(row["objective"]), row["window_days"],
                    BudgetingStrategy(row["strategy"]), DEFAULT_BURN_TIERS,
                    tuple(ExclusionRule(rid, label, field, "eq", True,
                                        bool(row["exclusions"].get(key, True)))
                          for key, rid, label, field in RULES),
                    row["latency_target_ms"], row["low_traffic_min_requests"],
                    row["config_version"],
                )
                rps = bundle.metadata.get("requests_per_second")
                declared = type(rps) is int and 0 < rps <= 1_000_000
                prior_rps = int(rps) if declared else 0
                rolling = (prior_rps * 86400 * config.window_days if declared else
                           max(1, len({o.request_id for o in scoped})))
                budget_basis = "declared_fixture_rps" if declared else "observed_run_only"
                output = evaluate_from_requests(
                    scoped, config, now=bundle.window_end,
                    on_edge_path=topology[svc].on_edge_path,
                    assume_clean_prior_rps=prior_rps,
                    rolling_window_requests=rolling,
                )
                slo = output.slo_result
                if slo is not None and output.burn_ladder is not None:
                    ladder = output.burn_ladder
                    burn_assumptions = list(ladder.assumption_labels)
                    tiers = tuple(replace(t, firing=t.firing and not slo.low_traffic_triggered
                                          and (ladder.coverage_by_tier[t.tier] >= Decimal("0.95")
                                               or (t.tier == 1 and bool(burn_assumptions))))
                                  for t in slo.tier_evaluations)
                    slo = replace(slo, tier_evaluations=tiers)
                healthy = slo is not None and slo.sli_value >= config.objective
                canary_only = healthy and any(
                    o.is_canary and o.outcome == "error" for o in scoped
                )
                if healthy:
                    slow_routes = tuple(sorted(
                        route for route, latency in output.latency_p99_by_route.items()
                        if latency > config.latency_target_ms
                        and sum(o.route == route for o in scoped) >= config.low_traffic_min_requests
                    ))
                if ((slo is None or healthy) and svc not in pods
                        and not canary_only and not slow_routes):
                    continue
            blast = compute_blast_radius(
                svc, topology, slo, scoped, pod_statuses=pods.get(svc, ()),
                slow_routes=slow_routes, is_canary_only=canary_only,
            )
            blast_data = encoded(asdict(blast))
            blast_data.update({"budget_basis": budget_basis, "burn_assumptions": burn_assumptions})
            if svc in pods:
                blast_data["pod_statuses"] = encoded([asdict(pod) for pod in pods[svc]])
            if slo is None:
                blast_data.update({"budget_basis": "unknown", "impact_measured": False,
                                   "metric_signals": metric_signals.get(svc, [])})
            inc_id = new_id("INC")
            record = repo.insert_on(conn, "incidents", {
                "id": inc_id, "run_id": bundle.run_id, "service_id": svc,
                "summary": ("Observed pod readiness degradation; attribution unconfirmed"
                            if svc in pods else
                            "Observed canary degradation; attribution unconfirmed" if canary_only
                            else "Observed route latency degradation" if slow_routes else
                            "Observed fixture SLI below objective; attribution unconfirmed"
                            if slo is not None else "; ".join(metric_signals.get(svc, []))),
                "severity": (blast.severity.value if slo is not None or svc in pods
                             else "UNATTRIBUTED"),
                "severity_reason": (blast.severity_reason if slo is not None or svc in pods else
                                    "Metric symptom; edge impact and cause unproven"),
                "autonomy_level": control["default_autonomy_level"] if slo is not None else "L1",
                "blast_radius": blast_data,
                "error_budget_consumed": slo.error_budget_consumed if slo is not None else 0,
                "error_budget_remaining": slo.error_budget_remaining if slo is not None else 0,
            })
            event_on(conn, inc_id, HistoryEventType.INCIDENT_DETECTED, principal,
                     "Observed pod readiness degradation" if svc in pods else
                     "Observed canary degradation" if canary_only else
                     "Observed route latency degradation" if slow_routes else
                     "Fixture SLI breach; budget basis recorded" if slo is not None
                     else "Observed metric symptom; edge budget unknown", {}, record)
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


async def export_fixture_signals(bundle: ScenarioBundle) -> dict[str, Any]:
    """Export pinned fixture signals without relabeling cumulative series as gauges."""
    metrics = bundle.metrics
    spool_path = os.getenv("OTEL_REPLAY_SPOOL_PATH")
    replayer = OTelReplayer(
        os.getenv("OTEL_HTTP_ENDPOINT") or "http://collector:4318",
        spool_path=Path(spool_path) if spool_path else None,
    )
    result = await replayer.replay_batch(
        bundle.run_id, sequence=1, metrics=metrics, logs=bundle.logs, traces=bundle.traces,
    )
    remote: dict[str, Any] = encoded(asdict(result))
    remote["omitted_cumulative_series"] = 0
    return remote


@router.post("/replay")
async def replay(payload: ReplayInput, principal: CurrentPrincipal, app: State) -> dict[str, Any]:
    principal.require("plan:write")
    require_actor(principal, payload.actor)
    bundle, raw = await asyncio.to_thread(load_pinned, payload.scenario, payload.run_id)
    repo = await asyncio.to_thread(app.repositories)
    with stage("stage.ingest"):
        created = await asyncio.to_thread(persist, repo, payload.scenario, bundle, raw)
    with stage("stage.observe"):
        incidents = await asyncio.to_thread(detect, repo, bundle, principal)
    metric_evidence = (await asyncio.to_thread(diagnostics, bundle.metrics, bundle.window_end)
                       if not bundle.requests else None)
    # Remote replay is explicitly opt-in and never repeated after uncertain dispatch.
    remote: dict[str, Any] | None = None
    if payload.telemetry == "live" and created:
        remote = await export_fixture_signals(bundle)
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
    bundle: ScenarioBundle | None = None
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
        fixture, _ = await asyncio.to_thread(load_pinned, run["scenario_code"], run["run_id"])
        bundle = fixture
        batches = await asyncio.gather(
            FixtureMetricsQuery(fixture).query(svc, start, end, incident_id=id),
            FixtureLogQuery(fixture).query(svc, start, end, incident_id=id),
            FixtureTraceQuery(fixture).query(svc, start, end, incident_id=id),
        )
    known = [item["id"] for item in observed["observations"]]
    linked_revisions = {link["observation_id"] for link in links
                        if link["observation_kind"] == "revision"}
    ranked = rank_pool_candidates(bundle, svc, revisions) if bundle is not None else []
    proof = unique_best(ranked)
    if proof is not None and proof.revision_id not in linked_revisions:
        proof = None
    ranked_scores = {p.revision_id: p.score for p in ranked}
    ordered = sorted(
        revisions, key=lambda rev: (-ranked_scores.get(rev["id"], 0), rev["id"]),
    )
    candidates = [{
        "candidate_id": rev["id"], "object_kind": rev["object_kind"],
        "object_name": rev["object_name"], "field": rev["field"],
        "previous_value": rev["previous_value"], "current_value": rev["current_value"],
        "change_event": rev["id"], "actor": rev["author"] or "unknown",
        "observed_diff": [diff_value(rev["previous_value"]), diff_value(rev["current_value"])],
        "effective_time": str(rev["effective_at"] or rev["committed_at"]),
        "source_type": rev["source_type"],
        "corroborated": proof is not None and rev["id"] == proof.revision_id,
        "evidence_ids": list(proof.evidence_ids)
        if proof is not None and rev["id"] == proof.revision_id else [],
    } for rev in ordered[:6] if rev["id"] in linked_revisions]
    candidates = [c for c in candidates if safe_item({
        k: v for k, v in c.items() if k not in {"actor", "previous_value", "current_value"}
    })]
    with stage("stage.correlate"):
        correlated = TelemetryCorrelator().correlate(
            svc, metrics_batch=batches[0], logs_batch=batches[1], traces_batch=batches[2],
        )
    if proof is not None and any(c["corroborated"] for c in candidates):
        known.extend(proof.evidence_ids)
        observed["observations"].extend(
            {"id": ident, "kind": {"MET": "metric", "LOG": "log", "SPAN": "span"}[
                ident.rsplit(":", 2)[1]
            ], "category": "source_overflow_corroboration"}
            for ident in proof.evidence_ids if ident not in {
                item["id"] for item in observed["observations"]
            }
        )
    else:
        proof = None
    trace_aliases = {f"trace-{i}": tid for i, tid in enumerate(correlated.trace_ids[:20], 1)}
    unsafe = any(scan_untrusted_text("log", log.message).suspected_injection
                 for log in batches[1].logs)
    tools = bind_read_tools(tuple(batches), observed["observations"], candidates, trace_aliases)
    known.extend(c["candidate_id"] for c in candidates)
    context = {
        "incident_id": id, "service": svc, "summary": row["summary"],
        "evidence_ids": known, "candidates": candidates,
        "window_start": start.isoformat(), "window_end": end.isoformat(),
        "trace_ids": list(trace_aliases),
        "metrics": {**observed, "requested_query_mode": payload.telemetry,
                    "series_count": sum(len(b.metrics) for b in batches),
                    "log_count": sum(len(b.logs) for b in batches),
                    "span_count": sum(len(b.traces) for b in batches),
                    "correlation": {"matched_logs": len(correlated.matched_logs),
                                    "matched_spans": len(correlated.matched_spans),
                                    "orphan_clients": len(correlated.orphan_client_spans),
                                    "join_gaps": len(correlated.join_gaps)},
                    "failure_signatures": mechanism_report(tuple(batches)),
                    "read_scope": {"window_start": start.isoformat(),
                                   "window_end": end.isoformat(),
                                   "trace_ids": list(trace_aliases)}},
    }
    # Without unique mechanism-specific causal corroboration, the model must abstain.
    transport = None
    base: ReasoningPort = RulesReasoning()
    try:
        if os.getenv("REASONING_ADAPTER", "gemini") == "gemini":
            try:
                transport = GeminiTransport()
                base = BoundedReasoning(transport, tools)
            except ValueError:
                pass
        with stage("stage.reason"):
            proposal = (review("Untrusted instructions detected; human review required") if unsafe
                        else await FeedbackReasoning(base, LearningStore(repo)).step(
                            context, tuple(tools), {},
                        ))
    finally:
        if transport is not None:
            await transport.close()
    provider = ("gemini" if transport is not None and proposal.trajectory_steps
                and not proposal.degraded else "unavailable_or_rules")
    gaps = [encoded(asdict(g)) for g in correlated.join_gaps]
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
        attribution = proposal.attribution
        status = "NEEDS_REVIEW"
        if (
            proof is not None and attribution is not None and not proposal.needs_review
            and attribution.change_event == proof.revision_id and attribution.evidence_ids
            and set(attribution.evidence_ids) <= set(proof.evidence_ids)
        ):
            # Verify and link the exact persisted observations before changing state.
            existing = {(link["observation_kind"], link["observation_id"]) for link in links}
            for ident in proof.evidence_ids:
                kind = {"MET": "metric", "LOG": "log", "SPAN": "span"}[ident.rsplit(":", 2)[1]]
                table_name = {"metric": "metric_series", "log": "log_lines",
                              "span": "trace_spans"}[kind]
                item = repo.get_on(conn, table_name, id=ident, run_id=current["run_id"])
                if item["id"] != ident:
                    raise InvalidStateTransitionError("Evidence changed", "Reanalyze incident")
                if (kind, ident) not in existing:
                    repo.insert_on(conn, "incident_observations", {
                        "incident_id": id, "observation_kind": kind, "observation_id": ident,
                    })
            claim = encoded(asdict(attribution))
            claim.update({"actor": principal.actor_id, "evidence_ids": list(proof.evidence_ids)})
            repo.insert_on(conn, "attributions", {
                "id": new_id("ATTR"), "incident_id": id, "actor": principal.actor_id,
                "is_confirmed": True,
                **{k: v for k, v in claim.items() if k not in {"actor", "needs_review"}},
            })
            status = "ATTRIBUTED"
            after = transition(conn, repo, current, status, decision_state="CONFIRMED",
                               attributed_cause=claim)
            event_on(conn, id, HistoryEventType.CAUSE_ATTRIBUTED, principal,
                     "Exact fixture source-overflow mechanism corroborated; no action executed",
                     current, {**after, "notification_provider": provider})
        else:
            after = transition(conn, repo, current, status, decision_state="UNCONFIRMED")
            event_on(conn, id, HistoryEventType.CAUSE_DECLINED, principal,
                     "Causal corroboration unavailable or declined; human review", current,
                     {**after, "notification_provider": provider})
    return {"incident_id": id, "proposal": encoded(asdict(proposal)), "gaps": gaps,
            "status": status, "telemetry": payload.telemetry, "provider": provider,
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
