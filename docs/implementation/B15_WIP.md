# B15 / Phase 32 — isolated offline foundation (work in progress)

**Not completed, not enabled, not approved for integration.** Based on merged R02. The mandatory G5 acceptance gate remains open per T02 and R02. This branch develops only offline, unconnected components and must not be merged as a completed phase until all required evidence exists.

## Implemented in this branch

- Immutable bounded queue snapshot, exact candidate/revision/scope digest, explicit default-off simulation; SimPy caller pool, finite pending queue, downstream capacity, deadline and bounded retry. Matched arrivals and per-request random seeds compare synthetic baseline and candidate. Report includes predicted errors, p95/p99, queue depth, utilization, retry amplification, assumptions, comparison thresholds and digests; it never authorizes a write.
- Pure checkpoint eligibility decisions require a reconciled effect, unchanged revision, observed healthy hold and fresh scope approval. Refuse direct compensation for Git-managed targets, stale revisions, uncertain effects or an active kill switch.
- Local focused test run (Python 3.13.5): 2 passed, 1 skipped (SimPy unavailable); syntax compilation passed. The dedicated B15 workflow installs locked extensions and asserts SimPy is importable before running tests. Its actual result must be checked; no simulated success claimed.

## Outstanding before X01/X02 or merge

- Close mandatory core gate (official Q/R, causal/metric-only/required recovery acceptance). Wire trusted versioned observed snapshots, exact authorized supported command schemas, read-only tool and persistent reports; implement Q-011 eligibility, bounded Gemini synthesis, report/approval binding and escalation; no generated write tools.
- Durable transactional checkpoint and step persistence, scoped worker dispatch with real partition support, per-step approval and revalidation, compensation through existing Saga, crash/reconciliation and actual verification. Pure policy functions are not a durable workflow or authorization.
- UI comparison and progressive history, integration and disabled-flag regression tests. No schema change, hosted database operation, live write, feature flag change or production claim in this branch. All later phases remain blocked.
