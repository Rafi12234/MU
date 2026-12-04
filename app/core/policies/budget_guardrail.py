"""Budget and loop-prevention guardrail (R15, R16)."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from app.core.domain.models import TrajectoryStep


@dataclass(frozen=True, slots=True)
class BudgetLimits:
    """Explicit R15/R16 execution bounds for the bounded agent loop."""

    max_steps: int = 12
    max_tool_calls: int = 20
    max_tokens: int = 8_000
    max_wall_clock_seconds: float = 120.0
    max_actions_per_hour_per_incident: int = 3
    loop_repeat_threshold: int = 3


@dataclass(frozen=True, slots=True)
class BudgetGuardrailResult:
    """Result of checking step, tool-call, token, time, and loop-detection budgets."""

    allowed: bool
    escalate: bool = False
    reason: str | None = None


def check_budget_and_loop(
    trajectory: Sequence[TrajectoryStep],
    proposed_digest: str,
    limits: BudgetLimits = BudgetLimits(),
    *,
    hour_action_count: int = 0,
    elapsed_seconds: float = 0.0,
) -> BudgetGuardrailResult:
    """Enforce step/call/token/time/hourly-action budgets and canonical-digest loop stop."""
    if len(trajectory) >= limits.max_steps:
        return BudgetGuardrailResult(
            allowed=False,
            escalate=True,
            reason=f"Step budget exceeded ({len(trajectory)} >= {limits.max_steps}).",
        )
    tool_calls = sum(1 for step in trajectory if step.tool_name)
    if tool_calls >= limits.max_tool_calls:
        return BudgetGuardrailResult(
            allowed=False,
            escalate=True,
            reason=f"Tool-call budget exceeded ({tool_calls} >= {limits.max_tool_calls}).",
        )
    total_tokens = sum(step.tokens_used for step in trajectory)
    if total_tokens >= limits.max_tokens:
        return BudgetGuardrailResult(
            allowed=False,
            escalate=True,
            reason=f"Token budget exceeded ({total_tokens} >= {limits.max_tokens}).",
        )
    if elapsed_seconds >= limits.max_wall_clock_seconds:
        return BudgetGuardrailResult(
            allowed=False,
            escalate=True,
            reason=(
                f"Wall-clock budget exceeded ({elapsed_seconds:.1f}s > "
                f"{limits.max_wall_clock_seconds:.1f}s)."
            ),
        )
    if hour_action_count >= limits.max_actions_per_hour_per_incident:
        return BudgetGuardrailResult(
            allowed=False,
            escalate=True,
            reason=(
                f"Hourly action cap exceeded ({hour_action_count} >= "
                f"{limits.max_actions_per_hour_per_incident})."
            ),
        )

    repeats = sum(1 for step in trajectory if step.input_digest == proposed_digest)
    if repeats >= limits.loop_repeat_threshold:
        return BudgetGuardrailResult(
            allowed=False,
            escalate=True,
            reason=(
                f"Loop detected: canonical digest {proposed_digest[:12]} repeated "
                f"{repeats} times (threshold={limits.loop_repeat_threshold}); escalating."
            ),
        )
    return BudgetGuardrailResult(allowed=True, escalate=False)
