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


## Consolidated fixture integration follow-up

The connected simulation endpoint derives an immutable snapshot from stored first-attempt
requests and the exact proposed connection-limit revision. Unknown queue, capacity and
service-time assumptions force INCONCLUSIVE; the report cannot authorize a write. To install
the locked optional dependencies in Docker, set B15_INSTALL_EXTENSIONS=true and rebuild.
The feature flags themselves remain false.

Progressive planning accepts only explicit separately observed non-Git fixture partitions
with linked revisions and route errors, distinct targets/routes and a common recorded group.
The isolated fixture file must contain the exact revision of each seeded scope. Each new
step needs its own approval, encrypted checkpoint, current version and earlier verified hold.
A single atomic file lock checks earlier scopes and the new version before effect. Final
closure requires all scoped and service-wide recovery evidence. Known incident-state rollback
compensation is not assumed safe: failed recovery escalates and preserves history rather than
restoring a known broken value. This is not a production partition adapter or compensating
Git PR. Current pinned fixture ingestion does not establish such partition metadata; the
integration tests seed it explicitly in an isolated database. Trusted Q-011 non-change
composition and numeric mutation remain disabled/unavailable. G5 and full X01/X02 acceptance
remain open pending actual evidence. No CI result is claimed for this change before it runs.

Pre-push offline smoke on exact staged snapshot and simulator sources (structural domain/persistence doubles): successful expansion, duplicate replay and concurrent version refusal passed. Focused pytest: 3 passed, 1 skipped (SimPy not installed locally); full PostgreSQL and locked dependency checks are delegated to CI.
