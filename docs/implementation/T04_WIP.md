# T04 / Phase 35 — extension regression (partial acceptance)

This branch tests the implemented, default-off foundations only. G5 and full X01–X07
remain open; no feature is enabled for release and no acceptance checkbox is silently changed.

- X01/X02: existing SimPy and exact fixture checkpoint tests, progressive safety and holds.
  Q-011 active non-change execution and safe compensating Git PR not established.
- X03/X04: actual offline Q updates and three subprocess SGD/FedAvg tests. Authenticated
  Flower networking, OS-enforced private mounts and human promotion remain unverified.
- X05: use B17 workflow's actual output for contract smoke; the T04 bridge uses a memory
  transport, not a real chain receipt. No live approval/model anchoring claim.
- X06: optional isolated PostgreSQL fixture test bridges successful two-step recovery,
  actual stored verification and human closure to an offline Q update, then durable audit
  batching and readback using an explicitly labeled memory anchor. No automatic live training
  or activation. Does not substitute for a full real-chain integrated scenario.
- X07: default config flags off, malformed flag refusal, independent DLP denial. Full
  repository CI remains required; mandatory R1–R17/A–R acceptance not claimed.

Connected recovery view reports configured flags, persisted model metadata and incident
audit batch metadata, clearly distinguishes pending from stored verified status. No ciphertext,
nonce, signing key, raw training data or approval action is exposed. No fabricated model or
receipt if DB has none. UI unit test checks pending evidence and configured-only flags.

Run T04 workflow plus existing B15/B16/B17 and full CI. Record actual results after execution.

Only format-validated model digests, batch IDs and transaction hashes are projected, in addition to bounded schema-constrained metadata. The status view is not a chain verifier.
