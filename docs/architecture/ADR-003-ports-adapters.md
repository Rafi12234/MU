# ADR-003 — domain ports and explicit adapter modes

**Status:** Accepted.

**Context:** The same incident workflow needs repeatable fixture evaluation, real telemetry interfaces, optional hosted reasoning, and controlled local recovery.

**Decision:** Keep domain models and ports for evidence queries, changes, reasoning, storage and remediation distinct from concrete adapters. Compose them at the API and worker boundary. Store run-scoped evidence and explicit gaps. Default UI to connected API mode; mock mode remains explicit. Keep optional innovation panels disabled until backed by real APIs.

**Alternatives:** Monolithic route handlers coupled to vendors, or independent mock UI paths as the default. Rejected because they obscure what actually runs and make integration difficult to test.

**Consequences:** Additional interfaces and composition code. Some orchestration is still implemented in routes; these are not a claim of perfect dependency isolation. The advanced metric-only evaluation gap is exposed instead of silently reporting health.

**Evidence:** [domain ports](../../app/core/ports/), [replay composition](../../app/api/routes/replay.py), [F06](../implementation/F06.md), [T02](../implementation/T02.md).
