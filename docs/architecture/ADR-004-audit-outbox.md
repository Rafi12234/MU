# ADR-004 — transactional state, ordered events and durable outbox

**Status:** Accepted.

**Context:** Two API replicas and an independent worker share state. Concurrent operator actions, failures between effects and acknowledgements, and duplicate dispatch require consistency.

**Decision:** Use PostgreSQL transactions, ordered domain events, optimistic version checks and row/advisory locks as appropriate. Persist dispatch intent and audit with state changes. Selected events generate in-app notifications transactionally. Worker locks a queued action and reconciles an atomic simulator receipt after interruption. Audit export reads a repeatable snapshot, allowlists fields, marks truncation, and respects role policy.

**Alternatives:** In-memory state, independent event publication after commit, or retrying every failed operation blindly. Rejected because they lose history or duplicate effects.

**Consequences:** Shared DB is a dependency; long transactions can hold locks. Projections are stored tables, not a claim that every view can be rebuilt from events. File receipt reconciliation is not proof of universal exactly-once remote execution. Blockchain anchoring is inactive.

**Evidence:** [storage design](../B02_POSTGRES.md), [outbox](../../app/adapters/storage/outbox.py), [worker](../../app/worker/runner.py), [audit report](../../app/api/routes/operations.py), [T03](../implementation/T03.md).
