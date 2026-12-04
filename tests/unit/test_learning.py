"""Feedback cannot bypass current evidence, refusal, or adjudication denominators."""
from __future__ import annotations

from typing import Any

import pytest
from app.adapters.reasoning.bounded import _candidate, review
from app.adapters.reasoning.learning import FeedbackReasoning, calibration
from app.core.ports.reasoning import ReasoningProposal


def test_calibration_explicit_denominators() -> None:
    rows = [
        {"previous_claim": {"decision": "claim", "claim_correct": True,
                            "evidence_path_valid": False}},
        {"previous_claim": {"decision": "claim", "claim_correct": False,
                            "evidence_path_valid": True}},
        {"previous_claim": {"decision": "abstain", "appropriate_abstention": True}},
    ]
    result = calibration(rows)
    assert result["precision"] == {"numerator": 1, "denominator": 2, "rate": 0.5}
    assert result["correct_abstention"]["rate"] == 1.0
    assert calibration([])["precision"]["rate"] is None


CANDIDATE = {
    "object_kind": "Deployment", "object_name": "payments-api", "field": "spec.replicas",
    "previous_value": "3", "current_value": "1", "change_event": "REV-NEW",
    "actor": "fixture-bot", "evidence_ids": ["OBS-NEW"], "corroborated": True,
}


class Base:
    async def step(self, *args: Any) -> ReasoningProposal:
        claim = _candidate({**CANDIDATE, "field": "spec.other"}, ["OBS-NEW"])
        return ReasoningProposal(claim, False, (), "baseline candidate", ())


class Store:
    def relevant(self, *args: Any) -> list[dict[str, Any]]:
        return [{"id": "COR-1", "corrected_claim": {
            **CANDIDATE, "decision": "claim", "change_event": "REV-OLD",
            "evidence_ids": ["OBS-OLD"],
        }}]


@pytest.mark.asyncio
async def test_correction_selects_fresh_evidence_only() -> None:
    from typing import cast

    from app.adapters.reasoning.learning import LearningStore

    reasoner = FeedbackReasoning(Base(), cast(LearningStore, Store()))
    context = {"service": "payments-api", "failure_mechanism": "replica-change",
               "incident_id": "INC-NEW", "evidence_ids": ["OBS-NEW"],
               "candidates": [CANDIDATE]}
    proposal = await reasoner.step(context, (), {})
    assert proposal.attribution is not None
    assert proposal.attribution.field == "spec.replicas"
    assert proposal.attribution.change_event == "REV-NEW"
    assert proposal.attribution.evidence_ids == ("OBS-NEW",)
    assert "COR-1" in proposal.narrative
    result = await reasoner.step({**context, "evidence_ids": []}, (), {})
    assert result.attribution is not None and result.attribution.field == "spec.other"


@pytest.mark.asyncio
async def test_guardrail_refusal_never_overridden() -> None:
    from typing import cast

    from app.adapters.reasoning.learning import LearningStore

    class Refusing:
        async def step(self, *args: Any) -> ReasoningProposal:
            return review("Privacy gate denied model egress")

    agent = FeedbackReasoning(Refusing(), cast(LearningStore, Store()))
    result = await agent.step({}, (), {})
    assert result.needs_review and result.attribution is None
