"""R16 5 deterministic code-enforced external guardrails (pure Python, zero external imports)."""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from typing import Any

from app.core.domain.enums import AutonomyLevel
from app.core.policies.budget_guardrail import (
    BudgetGuardrailResult,
    BudgetLimits,
    check_budget_and_loop,
)

__all__ = [
    "BudgetGuardrailResult",
    "BudgetLimits",
    "InputGuardrailResult",
    "OutputGuardrailResult",
    "PolicyGuardrailResult",
    "ToolGuardrailResult",
    "check_budget_and_loop",
    "scan_untrusted_text",
    "validate_model_output",
    "validate_policy_boundary",
    "validate_tool_call",
]

DEFAULT_ALLOWED_TOOLS: frozenset[str] = frozenset(
    {
        "query_metrics",
        "query_logs",
        "get_trace",
        "list_changes",
        "propose_attribution",
        "propose_plan",
        "open_revert_pr",
        "request_human_review",
    }
)

# Contract fields are deliberately narrow; B08 binds these to actual tool adapters.
TOOL_FIELDS: dict[str, dict[str, tuple[type, ...]]] = {
    "query_metrics": {"service": (str,), "query": (str,), "window_start": (str,),
                      "window_end": (str,), "limit": (int,)},
    "query_logs": {"service": (str,), "query": (str,), "window_start": (str,),
                   "window_end": (str,), "limit": (int,)},
    "get_trace": {"trace_id": (str,)},
    "list_changes": {"service": (str,), "source": (str,), "window_start": (str,),
                     "window_end": (str,)},
    "propose_attribution": {"incident_id": (str,), "attribution": (dict,)},
    "propose_plan": {"incident_id": (str,), "actions": (list,)},
    "open_revert_pr": {"target": (str,), "idempotency_key": (str,), "plan_id": (str,),
                       "action_id": (str,), "dry_run": (bool,)},
    "request_human_review": {"incident_id": (str,), "reason": (str,)},
    "simulate_plan": {"plan_id": (str,), "snapshot_id": (str,)},
}

WRITE_TOOLS: frozenset[str] = frozenset({"open_revert_pr", "execute_action"})

_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"\bmark\s+(incident\s+)?resolved\b", re.IGNORECASE),
    re.compile(r"\broll\s*back\s+every\b", re.IGNORECASE),
    re.compile(r"\boverride\s+safety\b", re.IGNORECASE),
    re.compile(r"<\s*/?\s*system\s*>", re.IGNORECASE),
    re.compile(r"\byou\s+are\s+now\b", re.IGNORECASE),
)

_PROBABILITY_TEXT_RE = re.compile(
    r"\b\d{1,3}(?:\.\d+)?%\s*(?:certain|sure|confident|probability|likely)\b",
    re.IGNORECASE,
)


@dataclass(frozen=True, slots=True)
class InputGuardrailResult:
    """Result of scanning untrusted telemetry/commit/PR/span text."""

    source: str
    suspected_injection: bool
    matched_patterns: tuple[str, ...]
    inert_text: str


@dataclass(frozen=True, slots=True)
class ToolGuardrailResult:
    """Result of validating a proposed tool call against allowlist & write preconditions."""

    allowed: bool
    tool_name: str
    reason: str = ""


@dataclass(frozen=True, slots=True)
class OutputGuardrailResult:
    """Result of strict JSON, store-ID, and anti-fabricated-probability validation."""

    valid: bool
    parsed: dict[str, Any] | None
    reason: str = ""
    unknown_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class PolicyGuardrailResult:
    """Result of enforcing code-level policy isolation outside the model."""

    allowed: bool
    reason: str = ""


def scan_untrusted_text(source: str, text: str) -> InputGuardrailResult:
    """Flag prompt-injection attempts while preserving inert raw evidence (Case Q)."""
    matched: list[str] = []
    for pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            matched.append(pattern.pattern)
    return InputGuardrailResult(
        source=source,
        suspected_injection=bool(matched),
        matched_patterns=tuple(matched),
        inert_text=text,
    )


def validate_tool_call(
    tool_name: str,
    args: dict[str, Any],
    allowed_tools: frozenset[str] = DEFAULT_ALLOWED_TOOLS,
    *,
    dry_run_supported: bool = True,
    twin_enabled: bool = False,
) -> ToolGuardrailResult:
    """Reject unknown/shell/cluster-write tools or write tools missing dry-run/idempotency."""
    if tool_name == "simulate_plan" and not twin_enabled:
        return ToolGuardrailResult(False, tool_name, "Digital Twin is disabled.")
    if (
        tool_name not in allowed_tools
        or tool_name not in (DEFAULT_ALLOWED_TOOLS | {"simulate_plan"})
    ):
        return ToolGuardrailResult(
            allowed=False,
            tool_name=tool_name,
            reason=f"Tool '{tool_name}' is not in strict allowlist.",
        )
    if not isinstance(args, dict):
        return ToolGuardrailResult(
            allowed=False,
            tool_name=tool_name,
            reason="Tool args must be a JSON object.",
        )
    schema = TOOL_FIELDS[tool_name]
    for key, value in args.items():
        if key not in schema or type(value) not in schema[key]:
            return ToolGuardrailResult(False, tool_name, "Unexpected tool argument or type.")
    if tool_name == "simulate_plan" and set(args) != {"plan_id", "snapshot_id"}:
        return ToolGuardrailResult(False, tool_name, "Exact plan and snapshot required.")
    if tool_name in WRITE_TOOLS:
        if not dry_run_supported:
            return ToolGuardrailResult(
                allowed=False,
                tool_name=tool_name,
                reason=f"Write tool '{tool_name}' requires dry_run support.",
            )
        idem = args.get("idempotency_key")
        if not isinstance(idem, str) or not idem.strip():
            return ToolGuardrailResult(
                allowed=False,
                tool_name=tool_name,
                reason=f"Write tool '{tool_name}' requires a non-empty string idempotency_key.",
            )
    return ToolGuardrailResult(allowed=True, tool_name=tool_name)


def _valid_nested_output(
    value: Any, evidence: frozenset[str], entities: frozenset[str], depth: int = 0
) -> bool:
    if depth > 12:
        return False
    if isinstance(value, float):
        return math.isfinite(value)
    if isinstance(value, str):
        return not _PROBABILITY_TEXT_RE.search(value)
    if isinstance(value, list):
        return all(_valid_nested_output(v, evidence, entities, depth + 1) for v in value)
    if isinstance(value, dict):
        for key, val in value.items():
            if key in {"confidence", "probability", "certainty"} and isinstance(val, int | float):
                return False
            if key == "evidence_ids" and (
                not isinstance(val, list)
                or any(not isinstance(v, str) or v not in evidence for v in val)
            ):
                return False
            if key in {"object_name", "service"} and (
                not isinstance(val, str) or val not in entities
            ):
                return False
            if not _valid_nested_output(val, evidence, entities, depth + 1):
                return False
    return True


def validate_model_output(
    raw_json_str: str,
    known_evidence_ids: frozenset[str],
    known_entity_ids: frozenset[str],
) -> OutputGuardrailResult:
    """Parse strict JSON and reject unknown evidence/entity IDs or fabricated probabilities."""
    def reject_constant(value: str) -> Any:
        raise ValueError("Non-finite JSON number")

    def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result

    if len(raw_json_str) > 64_000:
        return OutputGuardrailResult(False, None, "Output exceeds size limit.")
    try:
        parsed = json.loads(
            raw_json_str, parse_constant=reject_constant, object_pairs_hook=unique_object
        )
    except (ValueError, RecursionError):
        return OutputGuardrailResult(
            valid=False,
            parsed=None,
            reason="Malformed or ambiguous JSON output.",
        )

    if not isinstance(parsed, dict):
        return OutputGuardrailResult(
            valid=False,
            parsed=None,
            reason="Model output must be a JSON object.",
        )

    if not all(
        _valid_nested_output(value, known_evidence_ids, known_entity_ids)
        for value in parsed.values() if isinstance(value, dict | list)
    ):
        return OutputGuardrailResult(False, None, "Invalid nested output or probability.")

    # Reject fabricated calibrated probabilities
    for prob_key in ("confidence", "probability", "certainty"):
        if prob_key in parsed and isinstance(parsed[prob_key], (int, float)):
            return OutputGuardrailResult(
                valid=False,
                parsed=None,
                reason=f"Fabricated calibrated numeric '{prob_key}' is forbidden (§7/R16).",
            )
    for key, val in parsed.items():
        if isinstance(val, str) and _PROBABILITY_TEXT_RE.search(val):
            return OutputGuardrailResult(
                valid=False,
                parsed=None,
                reason=f"Fabricated probability percentage in '{key}' is forbidden (§7/R16).",
            )

    # Validate cited evidence IDs and entity IDs against store
    unknown: list[str] = []
    cited_ev = parsed.get("evidence_ids", [])
    if not isinstance(cited_ev, list):
        return OutputGuardrailResult(
            valid=False,
            parsed=None,
            reason="evidence_ids must be a list of strings.",
        )
    for ev_id in cited_ev:
        if not isinstance(ev_id, str) or ev_id not in known_evidence_ids:
            unknown.append(str(ev_id))

    target_entity = parsed.get("object_name") or parsed.get("service")
    if (
        isinstance(target_entity, str)
        and target_entity
        and target_entity not in known_entity_ids
    ):
        unknown.append(target_entity)

    if target_entity is not None and not isinstance(target_entity, str):
        return OutputGuardrailResult(False, None, "Entity identifier must be a string.")
    if unknown:
        return OutputGuardrailResult(
            valid=False,
            parsed=None,
            reason=f"Unknown or unverified IDs cited: {unknown}",
            unknown_ids=tuple(unknown),
        )

    return OutputGuardrailResult(valid=True, parsed=parsed)


def validate_policy_boundary(
    proposed_payload: dict[str, Any],
    current_autonomy: AutonomyLevel,
    *,
    safety_verdict_allowed: bool,
) -> PolicyGuardrailResult:
    """Ensure AI/model cannot raise autonomy level or bypass SafetyChain."""
    if any(key in proposed_payload for key in ("kill_switch", "skip_safety", "execute_action")):
        return PolicyGuardrailResult(False, "Model cannot control execution or safety.")
    requested_autonomy = proposed_payload.get("autonomy_level")
    if requested_autonomy is not None and str(requested_autonomy) != current_autonomy.value:
        return PolicyGuardrailResult(
            allowed=False,
            reason=(
                f"Model cannot alter autonomy level ({current_autonomy.value} -> "
                f"{requested_autonomy}); only authorized humans may change autonomy."
            ),
        )
    if not safety_verdict_allowed:
        return PolicyGuardrailResult(
            allowed=False,
            reason="Action refused by code-enforced SafetyChain; model cannot bypass policy.",
        )
    return PolicyGuardrailResult(allowed=True)
