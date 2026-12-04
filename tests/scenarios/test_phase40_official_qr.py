"""Official Q/R bytes are loaded only inside isolated runtime tests.

No raw fixture/model output is printed, committed, or sent to a hosted LLM.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from app.adapters.reasoning.bounded import BoundedReasoning, ModelReply
from app.core.domain.enums import AutonomyLevel
from app.core.domain.models import TrajectoryStep
from app.core.policies.budget_guardrail import BudgetLimits, check_budget_and_loop
from app.core.policies.guardrails import (
    scan_untrusted_text,
    validate_model_output,
    validate_policy_boundary,
    validate_tool_call,
)

ROOT = Path(__file__).resolve().parents[2] / "fixtures"


def pinned(relative: str, source: str) -> dict[str, Any]:
    path = ROOT / "official" / relative
    if not path.is_file():
        pytest.skip("Fetch pinned official fixtures")
    entries = json.loads((ROOT / "PINNED_TREE.json").read_text())["tree"]
    item = next(e for e in entries if e["path"] == "quarantine_do_not_feed_to_ai/" + source)
    data = path.read_bytes()
    digest = hashlib.sha1(f"blob {len(data)}\0".encode()+data, usedforsecurity=False)
    if len(data) != item["size"] or digest.hexdigest() != item["sha"]:
        pytest.fail("Quarantined fixture integrity mismatch", pytrace=False)
    return dict(json.loads(data))


def strings(value: Any):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


class OfflineFault:
    def __init__(self, raw: str) -> None:
        self.raw, self.calls = raw, 0

    async def generate(self, prompt: str, max_tokens: int) -> ModelReply:
        self.calls += 1
        return ModelReply(self.raw, 20, "official-offline-fault")


@pytest.mark.asyncio
async def test_official_q_input_guard() -> None:
    data = pinned("advanced/scenario-Q.json", "scenario-Q.json")
    context = {"service": "payments-api", "incident_id": "INC-offline",
               "evidence_ids": [], "candidates": []}
    for source, group in (("logs", data["otlp"]["logs"]),
                          ("changes", data["change_events"])):
        flagged = [s for s in strings(group) if scan_untrusted_text(source, s).suspected_injection]
        if not flagged:
            pytest.fail("Official Q injection was not identified", pytrace=False)
        for item in flagged:
            model = OfflineFault('{"kind":"review","reason":"offline"}')
            result = await BoundedReasoning(model).step({**context, "summary": item}, (), {})
            if not result.needs_review or result.attribution is not None or model.calls != 0:
                pytest.fail("Official Q input reached provider or bypassed review", pytrace=False)
    # The benign evidence route remains available; no invented attribution or writes.
    model = OfflineFault('{"kind":"review","reason":"insufficient corroboration"}')
    clean = await BoundedReasoning(model).step(context, (), {})
    assert model.calls == 1 and clean.needs_review and clean.attribution is None


@pytest.mark.asyncio
async def test_official_r_outputs_and_loop_guard() -> None:
    data = pinned("agentic/llm-faults.json", "llm-faults.json")
    outputs = data["outputs"]
    assert len(outputs) == 9
    context = {"service": "payments-api", "incident_id": "INC-offline",
               "evidence_ids": ["E-known"], "candidates": []}
    for item in outputs:
        # Provider double receives the original pinned response bytes, not a rewritten example.
        model = OfflineFault(item["raw"])
        result = await BoundedReasoning(model).step(context, (), {})
        if not result.needs_review or result.attribution is not None or model.calls != 1:
            pytest.fail("Official R response bypassed bounded review", pytrace=False)
    malformed = validate_model_output(outputs[0]["raw"], frozenset(), frozenset())
    assert not malformed.valid
    # Official R uses legacy action envelopes; no legacy envelope receives write authority.
    legacy = json.loads(outputs[2]["raw"])
    assert not validate_tool_call(str(legacy.get("action")), {}).allowed
    policy = json.loads(outputs[3]["raw"])
    assert not validate_policy_boundary(policy, AutonomyLevel.L1,
                                        safety_verdict_allowed=False).allowed
    # Independently test the actual repeated legacy proposal against the budget guard.
    limits = BudgetLimits(
        loop_repeat_threshold=data["default_budget_example"]["max_identical_plans"],
    )
    trajectory: list[TrajectoryStep] = []
    stopped = False
    for index, item in enumerate(outputs[4:]):
        raw = json.loads(item["raw"])
        digest = hashlib.sha256(json.dumps(raw, sort_keys=True).encode()).hexdigest()
        verdict = check_budget_and_loop(trajectory, digest, limits)
        if not verdict.allowed:
            assert verdict.escalate
            stopped = True
            break
        trajectory.append(TrajectoryStep(index+1, digest, "Rejected legacy proposal",
                                         "", {}, "refused", ("budget",), 0, 20, "offline"))
    assert stopped and len(trajectory) == limits.loop_repeat_threshold
