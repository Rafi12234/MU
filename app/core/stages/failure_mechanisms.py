"""Reporter-aware failure signatures; never infer edge eligibility from proxy counters."""
from __future__ import annotations

from dataclasses import dataclass

FLAGS = {
    "UO": "upstream_overflow", "UH": "no_healthy_upstream",
    "UT": "upstream_timeout", "UC": "upstream_connection_termination",
    "URX": "retry_limit", "RL": "local_rate_limit",
}


@dataclass(frozen=True, slots=True)
class FailureSignature:
    mechanism: str
    reporter: str
    origin: str
    edge_eligibility: str = "unknown"


def classify_failure(code: int, flags: str, reporter: str) -> FailureSignature | None:
    if not (500 <= code <= 599 or code == 429):
        return None
    if reporter not in {"source", "destination"}:
        return FailureSignature("unknown", "unknown", "unknown")
    tokens = {token.strip() for token in flags.split(",")} - {"", "-"}
    if len(tokens) > 1 or any(token not in FLAGS for token in tokens):
        return FailureSignature("ambiguous_flags", reporter, "unknown")
    if not tokens:
        return FailureSignature("reported_application_failure", reporter, "unconfirmed")
    return FailureSignature(FLAGS[next(iter(tokens))], reporter, "reporting_proxy")
