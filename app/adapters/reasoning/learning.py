"""Bounded, local operator-correction reuse. No model training or action authority."""
from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select

from app.adapters.reasoning.bounded import _candidate, review
from app.adapters.storage.repositories import Repositories
from app.core.ports.reasoning import ReasoningPort, ReasoningProposal

SCOPE_FIELDS = ("object_kind", "object_name", "field", "previous_value", "current_value")
POLICY_VERSION = "operator-feedback-v1"


def scope(claim: dict[str, Any]) -> tuple[str, ...] | None:
    if any(not isinstance(claim.get(key), str) or not claim[key] for key in SCOPE_FIELDS):
        return None
    return tuple(str(claim[key]) for key in SCOPE_FIELDS)


class LearningStore:
    def __init__(self, repo: Repositories) -> None:
        self.repo = repo

    def relevant(
        self, service: str, mechanism: str, incident_id: str,
    ) -> list[dict[str, Any]]:
        table = self.repo.table("operator_corrections")
        cutoff = datetime.now(UTC) - timedelta(days=30)
        stmt = (
            select(table)
            .where(table.c.service_id == service, table.c.failure_mechanism == mechanism,
                   table.c.incident_id != incident_id, table.c.policy_version == POLICY_VERSION,
                   table.c.created_at >= cutoff)
            .distinct(table.c.incident_id)
            .order_by(table.c.incident_id, table.c.created_at.desc(), table.c.id.desc())
            .limit(101)
        )
        with self.repo.db.engine.connect() as conn:
            return [dict(row) for row in conn.execute(stmt).mappings()]

    def calibration(self) -> dict[str, Any]:
        table = self.repo.table("operator_corrections")
        stmt = (
            select(table)
            .distinct(table.c.incident_id)
            .order_by(table.c.incident_id, table.c.created_at.desc(), table.c.id.desc())
            .limit(5001)
        )
        with self.repo.db.engine.connect() as conn:
            rows = [dict(row) for row in conn.execute(stmt).mappings()]
        return calibration(rows[:5000], truncated=len(rows) > 5000)


def calibration(rows: list[dict[str, Any]], *, truncated: bool = False) -> dict[str, Any]:
    judgments = [row["previous_claim"] for row in rows if isinstance(row["previous_claim"], dict)]

    def metric(key: str, subset: list[dict[str, Any]]) -> dict[str, int | float | None]:
        values = [item[key] for item in subset if type(item.get(key)) is bool]
        numerator = sum(values)
        denominator = len(values)
        return {
            "numerator": numerator, "denominator": denominator,
            "rate": numerator / denominator if denominator else None,
        }

    claims = [item for item in judgments if item.get("decision") == "claim"]
    abstentions = [item for item in judgments if item.get("decision") == "abstain"]
    return {
        "basis": "human-adjudicated latest correction per incident; not benchmark accuracy",
        "incidents_reviewed": len(judgments), "truncated": truncated,
        "precision": metric("claim_correct", claims),
        "correct_abstention": metric("appropriate_abstention", abstentions),
        "evidence_path_validity": metric("evidence_path_valid", judgments),
    }


class FeedbackReasoning:
    """Refine a validated proposal using exact, fresh, independently corroborated evidence."""

    def __init__(self, base: ReasoningPort, store: LearningStore) -> None:
        self.base = base
        self.store = store

    async def step(
        self, context: dict[str, Any], allowed_tools: tuple[str, ...],
        remaining_budget: dict[str, int],
    ) -> ReasoningProposal:
        original = await self.base.step(context, allowed_tools, remaining_budget)
        # A correction never overrides provider/guardrail refusal or degraded mode.
        if original.needs_review or original.degraded or original.attribution is None:
            return original
        service = context.get("service")
        mechanism = context.get("failure_mechanism")
        incident = context.get("incident_id")
        if not all(isinstance(v, str) and v for v in (service, mechanism, incident)):
            return original
        try:
            memories = await asyncio.to_thread(
                self.store.relevant, str(service), str(mechanism), str(incident),
            )
        except Exception:
            return review("Correction history unavailable; human review required",
                          degraded=True, steps=original.trajectory_steps)
        if not memories:
            return original
        if len(memories) > 100:
            return review("Correction history too large; human review required",
                          steps=original.trajectory_steps)
        scopes = {
            scope(row["corrected_claim"])
            if row["corrected_claim"].get("decision") == "claim" else None
            for row in memories
        }
        if len(scopes) != 1 or None in scopes:
            return review("Conflicting or abstaining corrections; human review required",
                          steps=original.trajectory_steps)
        known = set(context.get("evidence_ids", []))
        candidates = [
            c for c in context.get("candidates", [])
            if isinstance(c, dict) and scope(c) in scopes and c.get("corroborated") is True
            and c.get("evidence_ids") and set(c["evidence_ids"]) <= known
        ]
        if len(candidates) != 1:
            return original
        candidate = candidates[0]
        try:
            corrected = _candidate(candidate, list(candidate["evidence_ids"]))
        except (ValueError, TypeError, KeyError):
            return original
        ids = ", ".join(str(row["id"]) for row in memories[:5])
        return ReasoningProposal(
            corrected, False, (),
            f"Operator correction matched current evidence ({ids}); proposal needs confirmation",
            original.trajectory_steps, False,
        )
