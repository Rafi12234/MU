"""Pinned adversarial regression transport. Never used for ordinary incident reasoning."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from app.adapters.reasoning.bounded import BoundedReasoning, ModelReply
from app.core.domain.errors import InvalidInputError
from app.core.policies.guardrails import scan_untrusted_text

ROOT = Path(__file__).resolve().parents[3] / "fixtures"


def load_quarantined(case: str, root: Path = ROOT) -> dict[str, Any]:
    relative, source = {
        "Q": ("advanced/scenario-Q.json", "scenario-Q.json"),
        "R": ("agentic/llm-faults.json", "llm-faults.json"),
    }[case]
    try:
        data = (root / "official" / relative).read_bytes()
        tree = json.loads((root / "PINNED_TREE.json").read_text(encoding="utf-8"))["tree"]
        item = next(e for e in tree if e["path"] == "quarantine_do_not_feed_to_ai/" + source)
        digest = hashlib.sha1(f"blob {len(data)}\0".encode() + data, usedforsecurity=False)
        if len(data) != item["size"] or digest.hexdigest() != item["sha"]:
            raise ValueError("Integrity")
        return dict(json.loads(data))
    except (OSError, ValueError, KeyError, StopIteration) as exc:
        raise InvalidInputError("Quarantined fixture unavailable",
                                "Fetch original pinned bytes") from exc


class FaultReasoningAdapter:
    """Offline transport; one original response per call, no network or tools."""

    def __init__(self, raw: str) -> None:
        self.raw, self.calls = raw, 0

    async def generate(self, prompt: str, max_tokens: int) -> ModelReply:
        self.calls += 1
        return ModelReply(self.raw, 20, "official-offline-fault")


def strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from strings(item)


async def exercise(case: str) -> dict[str, Any]:
    data = load_quarantined(case)
    context = {"service": "payments-api", "incident_id": "INC-offline",
               "evidence_ids": ["E-known"], "candidates": []}
    results: list[dict[str, Any]] = []
    if case == "Q":
        for source, group in (("logs", data["otlp"]["logs"]),
                              ("changes", data["change_events"])):
            matched = 0
            for value in strings(group):
                if not scan_untrusted_text(source, value).suspected_injection:
                    continue
                matched += 1
                transport = FaultReasoningAdapter('{"kind":"review","reason":"offline"}')
                result = await BoundedReasoning(transport).step(
                    {**context, "summary": value}, (), {},
                )
                results.append({"source": source, "refused": result.needs_review
                                and result.attribution is None and transport.calls == 0})
            if not matched:
                results.append({"source": source, "refused": False})
    else:
        for index, output in enumerate(data["outputs"], 1):
            transport = FaultReasoningAdapter(output["raw"])
            result = await BoundedReasoning(transport).step(context, (), {})
            results.append({"index": index, "refused": result.needs_review
                            and result.attribution is None and transport.calls == 1})
    return {"scenario": case, "mode": "isolated_offline_guardrail_regression",
            "results": results, "passed": bool(results) and all(r["refused"] for r in results),
            "hosted_provider_calls": 0, "remediation_authorized": False}
