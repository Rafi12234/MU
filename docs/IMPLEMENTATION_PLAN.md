# Lane implementation plan
Status: planning baseline for Rafi12234/MU, not inherited completion claims. Dependency gates refer to the team's existing chunk identifiers. No code is marked complete in this repository merely because it exists elsewhere.

| Lane | Core ownership | Extensions |
|---|---|---|
| A | S01, B01 SLO, B03 severity, B04 recovery policy/state machine, B02 PostgreSQL, B10 command execution/verification, T02, R01 | B15 E01 twin and E02 checkpoints |
| B | S02 fixtures, B05 privacy/guardrails, T01 spec tests, B08 Gemini bounded agent, B11 corrections/reviews, B14 composition/replay/control, R02 | B16 E03 RL and E04 FL; T04 extension integration |
| C | S00 bootstrap, B07 telemetry, B06 API/HAProxy, B09 change sources/Git Saga, B12 self-monitoring, T03 chaos/failover | B17 E05 blockchain/privacy; B18 optional Telegram last |
| D | F01a/F01b foundation/theme, incident/overview, plans/control, verification, learning and health screens; integration/demo | Extension panels and test evidence |

## Delivery order and dependencies
1. Establish repo, CI, contracts, fixture loader, shared domain types and H01 schema review. H01 must be explicitly approved before persistence chunks proceed. Obtain official fixtures and organizer clarifications.
2. Parallelize deterministic calculations (A), fixture/guardrails/Gemini (B), Collector/live adapters and Git sandbox (C), frontend shell/mock contract (D). Use typed ports and mock boundaries in development, not fabricated demo results.
3. Complete B02, B06 API, B08 agent, B09 Git, B10 core commands/verification, B11 learning and B12 self-observability; integrate in B14. Keep dependency gates from original plan: B06 needs B01/B02/B03; B08 needs S01/B05; B09 needs B04/B07; B11 needs B02/B08; B14 needs B08/B10/B11/B12. Run all R1–R17/A–R tests before relying on extensions.
4. B15 depends on B10/B14; B16 on B11/B15; B17 on B02/B05/B14, with model registration additionally requiring an approved frozen B16 artifact. T04 extension proofs follow relevant implementations and core tests. B18 only after core regression and five extensions tested or explicitly disabled/documented; omit if time is short.
5. Finish documentation, migration tests, real adapter switching, chaos/failover, security tests and demo evidence; freeze code/model artifact versions. Record missing features truthfully.

## Handoffs
C to A/B: normalized metrics/logs/traces and four change sources with exact identities, UTC timestamps, scopes, evidence IDs and gaps. A to B: eligible SLI, error budget, paired burn, severity, affected set and policy constraints. B to A: validated attribution and plan proposal, exact target/args/versions, evidence and missing facts. A to C: authorized command, dry-run/approval binding, checkpoint/scope, idempotency and compensation policy; C returns PR/CI/sync/operation refs and observed telemetry. A returns separate cause/symptom verification and budget consumption. B receives validated corrections and verified outcomes; C receives sanitized audit events asynchronously. D consumes typed API projections and issues authenticated human commands, never talks directly to Gemini or chain.

## Work rules
Use isolated local Git/fixture sandbox and synthetic records; no real production changes. Do not use force pushes or broad reverts for remediation. Each contributor owns a chunk, writes unit/contract/integration tests, runs lint/type checks, commits changes with chunk ID, opens review PR and records actual tests. Preserve independent adapter boundaries. Do not mark complete without acceptance evidence. See [Master Plan](MASTER_PLAN.md) sections 8–11 for detailed timeline and test matrix; [Acceptance](ACCEPTANCE.md) for gate checks.
