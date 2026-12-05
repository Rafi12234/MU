# Phase 42 — requirements closure (in progress)

Base: merged Phase 41. This branch is not a release candidate yet.

## Changes
- Pinned ordinary fixture live replay attempts logs and traces as well as supported metrics.
  Advanced counters use cumulative sums with reset boundaries; histogram buckets are grouped
  at aligned observed timestamps and malformed groups report an evidence gap.
  Q/R remain isolated from live replay.
- Replaced skipped RBAC placeholder with HTTP tests against every mandated mutation.
- Added stateful PostgreSQL contract assertions for approval-required, verification-required,
  invalid-state conflicts and action replay after RESOLVED.

- Pinned Scenario E pod readiness and restart observations drive a SEV-2 incident
  even without an availability objective breach. Unknown/ambiguous identities and
  stale observations do not create pod claims.
- Shared local SQLite replay volume records intent before dispatch, fences leases and
  persists acknowledgements. Independent worker drains pending records after restart.
  OTLP at-least-once delivery after an uncertain response is explicitly not exactly-once.
- Allowlisted self spans and completion logs for API stages, provider calls, read tools
  and the worker are queued independently without request bodies, prompts or raw IDs.

- Source-overflow pool ranking binds exact change identity and independent counter,
  log and trace evidence to the incident before confirming a uniquely ranked candidate.
  Superseded, ambiguous and unsupported revisions remain unconfirmed.

- Compact fixture detection now uses declared RPS for the 30-day budget and labeled
  prior-hour assumption, suppresses undercovered paging, and detects isolated canary
  and route-latency symptoms independently of availability breaches.

- Live GitOps verification is explicitly opt-in: configure separate read-only GitHub and
  Argo token files in secrets/gitops-verify, GITOPS_VERIFY_ENABLED=true and a dedicated
  HTTPS GITOPS_VERIFY_PROMETHEUS_URL. The independent exporter must expose scoped
  mu_demo_edge_eligible_total, mu_demo_edge_failed_total, mu_demo_edge_attempts_total
  and mu_demo_edge_p99_ms; these are unique eligible edge requests, not mesh proxy sums.
  POST verification with verification_run_id=live requires a fresh post-sync hold,
  exact controller readback, no retry amplification and SLO/latency success.
  No live target has been exercised in CI.

- The blockchain Compose profile now includes a default-off independent audit-anchor
  scheduler. It requires explicit chain ID, RPC, trusted ABI, deployed contract and
  signing-key file; it resumes committed pending batches and stops on mismatch.
  No external chain deployment or transaction is claimed.

## Remaining work
Full closure still requires independent causal corroboration, complete eligible edge
burn-rate evaluation, scenario-specific storm detection, additional safety-gated
actuators, independent live GitOps recovery verification,
complete self-instrumentation acceptance, full A–R acceptance, and the remaining extended
feature acceptance recorded in PHASE41.md. No live external effect or release freeze is claimed.
