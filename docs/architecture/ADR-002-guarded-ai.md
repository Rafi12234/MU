# ADR-002 — bounded advisory reasoning with external guardrails

**Status:** Accepted.

**Context:** Telemetry and change messages are untrusted. A provider can return fabricated evidence, malformed JSON, unauthorized tool requests, or become unavailable.

**Decision:** Use a transport-injected Gemini adapter, sanitized context, deterministic input/output and tool policy, bounded queries and tokens, repetition detection and degraded rules fallback. Persist selected query and reasoning records. Model output is advisory and cannot establish independent corroboration or authorize a write. Credentials remain backend-only.

**Alternatives:** Unbounded agent with arbitrary tools, or hardcoded scenario-to-cause rules. Rejected: unsafe authority or non-generalizable fixture answers.

**Consequences:** More refusals and human review, less tool autonomy. Current route composes pre-collected evidence; the general bounded tool interface is not proof of fully dynamic live tool orchestration. Detection of sensitive content is not a guarantee against every possible disclosure. Full official Q/R fault playback and complete rejection history are still gaps. Federated ranking is not enabled.

**Evidence:** [B08](../implementation/B08.md), [bounded reasoning](../../app/adapters/reasoning/bounded.py), [Gemini](../../app/adapters/reasoning/gemini.py), [T02](../implementation/T02.md).
