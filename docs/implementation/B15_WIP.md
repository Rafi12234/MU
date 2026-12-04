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

## Advisory persistence follow-up

Foundation workflow #3 and full CI #85 passed at 508f6e4. The internal PostgreSQL adapter now computes and records an exact proposed fixture connection-limit rollback in the existing twin_runs table. It binds incident/plan/action/revision and proposal digest, stores simulated metrics and input assumptions, and leaves action and approval state untouched. It is deliberately not exposed as an API or worker gate. Trusted observed snapshot derivation, full checkpoint persistence and Q-011 remain pending. A dedicated isolated PostgreSQL integration test is added; its result is not yet verified. No migration or hosted DB access.

## Scoped checkpoint execution follow-up

CI #88 and B15 #6 passed for the report persistence baseline. This follow-up adds strict default-off YAML flags, encrypted before-image and pending step in the same approved enqueue transaction, worker scope/digest/key/expiry checks before new fixture effect, receipt reconciliation after a crash, and a verified/held step from later stored observations. The original integration test is parametrized with flags off and on. Actual CI results for this follow-up remain pending. This is still a single scoped rollback, not partitioned rollout or compensation. No real infrastructure revision or successful Q-011 is claimed. G5 remains open.

## Q-011 advisory candidate adapter

A single bounded provider call uses only typed server-supplied scope/evidence/knob constraints, strict output and DLP, budget and simulation checks. Missing supported command adapter or independent evidence escalates before egress; ordinary recovery bypasses synthesis. PASS requests exact human approval, not execution; RISK/INCONCLUSIVE stop. The current core cannot construct a valid non-change attribution or execute a numeric non-rollback command; this adapter is not wired to active incident composition. Fake-transport tests only, no hosted Gemini claim.

## Evidence display

Authenticated, bounded per-incident extension evidence projection and connected recovery panel. The projection excludes ciphertext, nonce, key ID and raw config values from checkpoint steps; report data is privacy-filtered. Displays simulated baseline/candidate, risk and assumptions, and recorded step state without implying authorization or real recovery. No activation controls. Integration test checks authenticated step visibility with flags off/on and no encrypted material. Full UI tests remain T04 scope.
