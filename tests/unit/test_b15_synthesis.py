import json
from dataclasses import replace

import pytest
from app.adapters.reasoning.bounded import ModelReply
from app.adapters.reasoning.synthesis import TrustedScope, synthesize_once
from app.extension_flags import B15Flags
from extensions.twin.simulator import Snapshot


class FakeTransport:
    def __init__(self, value: int = 25) -> None:
        self.calls = 0
        self.value = value

    async def generate(self, prompt: str, max_tokens: int) -> ModelReply:
        self.calls += 1
        return ModelReply(json.dumps({
            "target": "ledger/route", "revision": "rev", "knob": "connections",
            "value": self.value, "evidence_ids": ["obs"],
        }), 100, "fake")


def scope() -> TrustedScope:
    snap = Snapshot("snap", "rev", "ledger/route", 40, 2, 4, 30, 0.2, 1.0,
                    horizon_seconds=20, seeds=(11, 23))
    return TrustedScope("inc", snap, ("obs",), True, False, False, "",
                        "connections", 1, 50, True)


FLAGS = B15Flags(True, True, False)
BUDGET = {"steps": 1, "tool_calls": 1, "tokens": 8000, "seconds": 25}


@pytest.mark.asyncio
async def test_synthesis_gate_denies_before_provider() -> None:
    provider = FakeTransport()
    s = scope()
    for item, flags, decision in (
        (s, B15Flags(), "BYPASS"),
        (replace(s, predefined_action_available=True), FLAGS, "BYPASS"),
        (replace(s, change_event="rev"), FLAGS, "BYPASS"),
        (replace(s, independently_corroborated=False), FLAGS, "ESCALATE"),
        (replace(s, command_adapter_supported=False), FLAGS, "ESCALATE"),
    ):
        result = await synthesize_once(item, provider, flags, remaining_budget=BUDGET)
        assert result.decision == decision
    assert provider.calls == 0
    invalid = FakeTransport(100)
    result = await synthesize_once(s, invalid, FLAGS, remaining_budget=BUDGET)
    assert result.decision == "ESCALATE" and invalid.calls == 1


@pytest.mark.asyncio
async def test_synthesis_pass_requires_approval_and_risk_does_not_retry() -> None:
    pytest.importorskip("simpy")
    s = scope()
    provider = FakeTransport()
    result = await synthesize_once(s, provider, FLAGS, remaining_budget=BUDGET)
    # Default simulation thresholds determine the result, never the model.
    assert result.report is not None and result.candidate is not None
    assert result.decision == (
        "AWAITING_APPROVAL" if result.report.verdict == "PASS" else "ESCALATE"
    )
    assert provider.calls == 1 and s.snapshot.connections == 2
    assumed = replace(s, snapshot=replace(s.snapshot, assumptions=("unknown input",)))
    result = await synthesize_once(assumed, provider, FLAGS, remaining_budget=BUDGET)
    assert result.report is not None and result.report.verdict == "INCONCLUSIVE"
    assert result.decision == "ESCALATE" and provider.calls == 2
