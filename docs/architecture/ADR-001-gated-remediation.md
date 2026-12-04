# ADR-001 — exact approval before bounded remediation

**Status:** Accepted for implemented fixture core.

**Context:** A model hypothesis or temporal correlation does not authorize a configuration change. Retried dispatch or changed configuration can create unintended effects.

**Decision:** Keep attribution, planning, approval, dispatch, verification and closure separate. Bind the exact action arguments to a digest and version; enforce role, expiry, autonomy, kill switch, controller ownership and other safety policies before queueing and again in the worker. Reconcile a durable idempotency receipt before applying another effect. Closure needs independent later observations, not an execution receipt alone.

**Alternatives:** Direct model tool execution, arbitrary shell access, or treating a successful command as verified recovery. Rejected because none supplies trusted authorization and independent verification.

**Consequences:** Recovery can be slower or refuse execution when evidence or authorization is missing. The wired target is the isolated file simulator; a local Git sandbox adapter exists but is not a live cluster integration. Do not claim production rollback or full Git saga execution.

**Evidence:** [B10](../implementation/B10.md), [commands](../../app/api/routes/commands.py), [worker](../../app/worker/runner.py), [recovery integration test](../../tests/integration/test_recovery_worker.py).
