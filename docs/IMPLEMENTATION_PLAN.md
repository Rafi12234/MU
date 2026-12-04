# Lane implementation plan
Status: planning baseline for Rafi12234/MU, not inherited completion claims. Dependency gates refer to the team's existing chunk identifiers. No code is marked complete in this repository merely because it exists elsewhere.

| Lane | Core ownership | Extensions |
|---|---|---|
| A | S01, B01 SLO, B03 severity, B04 recovery policy/state machine, B02 PostgreSQL, B10 command execution/verification, T02, R01 | B15 E01 twin/Q-011 bounded numeric fallback and E02 checkpoints |
| B | S02 fixtures, B05 privacy/guardrails, T01 spec tests, B08 Gemini bounded agent, B11 corrections/reviews, B14 composition/replay/control, R02 | B16 E03 RL and E04 FL; T04 extension integration; B05/B08 Q-011 validation follow-up |
| C | S00 bootstrap, B07 telemetry, B06 API/HAProxy, B09 change sources/Git Saga, B12 self-monitoring, T03 chaos/failover | B17 E05 blockchain/privacy; B18 optional Telegram last |
| D | F01a/F01b foundation/theme, incident/overview, plans/control, verification, learning and health screens; integration/demo | Extension panels and test evidence |

## Delivery order and dependencies
1. Establish repo, CI, contracts, fixture loader, shared domain types and H01 schema review. H01 must be explicitly approved before persistence chunks proceed. Obtain official fixtures and organizer clarifications.
2. Parallelize deterministic calculations (A), fixture/guardrails/Gemini (B), Collector/live adapters and Git sandbox (C), frontend shell/mock contract (D). Use typed ports and mock boundaries in development, not fabricated demo results.
3. Complete B02, B06 API, B08 agent, B09 Git, B10 core commands/verification, B11 learning and B12 self-observability; integrate in B14. Keep dependency gates from original plan: B06 needs B01/B02/B03; B08 needs S01/B05; B09 needs B04/B07; B11 needs B02/B08; B14 needs B08/B10/B11/B12. Run all R1–R17/A–R tests before relying on extensions.
4. B15 depends on B10/B14 and the core regression gate; includes E01/Q-011 (default off, B04/B05/B08 follow-ups, numeric modeled knobs only, PASS requires human approval even L3, RISK/INCONCLUSIVE escalates) and E02; B16 on B11/B15; B17 on B02/B05/B14, with model registration additionally requiring an approved frozen B16 artifact. T04 extension proofs follow relevant implementations and core tests. B18 only after core regression and five extensions tested or explicitly disabled/documented; omit if time is short.
5. Finish documentation, migration tests, real adapter switching, chaos/failover, security tests and demo evidence; freeze code/model artifact versions. Record missing features truthfully.

## Handoffs
C to A/B: normalized metrics/logs/traces and four change sources with exact identities, UTC timestamps, scopes, evidence IDs and gaps. A to B: eligible SLI, error budget, paired burn, severity, affected set and policy constraints. B to A: validated attribution and plan proposal, exact target/args/versions, evidence and missing facts. A to C: authorized command, dry-run/approval binding, checkpoint/scope, idempotency and compensation policy; C returns PR/CI/sync/operation refs and observed telemetry. A returns separate cause/symptom verification and budget consumption. B receives validated corrections and verified outcomes; C receives sanitized audit events asynchronously. D consumes typed API projections and issues authenticated human commands, never talks directly to Gemini or chain.

## Work rules
Use isolated local Git/fixture sandbox and synthetic records; no real production changes. Do not use force pushes or broad reverts for remediation. Each contributor owns a chunk, writes unit/contract/integration tests, runs lint/type checks, commits changes with chunk ID, opens review PR and records actual tests. Preserve independent adapter boundaries. Do not mark complete without acceptance evidence. See [Master Plan](MASTER_PLAN.md) sections 8–11 for detailed timeline and test matrix; [Acceptance](ACCEPTANCE.md) for gate checks.

## Imported task-board reference and local claim policy (revision 4)

The following is the source task board's chunk schedule, reconciled with our local [39-step pipeline](IMPLEMENTATION_PIPELINE.md). Source `[x]` means reported complete in the other repository, not verified here. Local status remains unverified until code, CI and review are checked in the target repository. Do not use source status as authority to run a migration, claim implementation complete or bypass H01. Source relative estimates are rough planning estimates, not a current time forecast.

| ID | Lane | Priority | Source hard needs | Source contract | Source estimate | Reported source status | Local status |
|---|---|---|---|---|---|---|---|
| H01 | HUMAN | P0 | none | none | By T-17.5h | [x] @aditya | Unverified |
| H02 | HUMAN | P0 | none | none | By T-16.5h | [ ] @human | Unverified |
| H03 | HUMAN | P0 | none | none | By T-14h | [ ] @human | Unverified |
| H04 | HUMAN | P2 | none | none | By T-6h | [ ] @human | Unverified |
| H05 | HUMAN | P0 | R03 | none | By T-1h | [ ] @human | Unverified |
| S00 | Lane C | P0 | none | none | 45m | [x] @rohan | Unverified |
| S01 | Lane A | P0 | S00 | none | 60m | [x] @rohan | Unverified |
| S02 | Lane B | P0 | S00 | S01 | 60m | [x] @rohan | Unverified |
| B01 | Lane A | P0 | S01 | S02 | 90m | [x] @rohan | Unverified |
| B02 | Lane A | P0 | S01, H01 | none | 90m | [ ] | Unverified |
| B03 | Lane A | P0 | S01 | none | 60m | [x] @rohan | Unverified |
| B04 | Lane A | P0 | S01 | none | 90m | [x] @rohan | Unverified |
| B05 | Lane B | P0 | S01 | none | 75m | [x] @rohan | Unverified |
| B06 | Lane C | P0 | B01, B02, B03 | none | 90m | [ ] | Unverified |
| B07 | Lane C | P0 | S00 | S01 | 90m | [x] @rohan | Unverified |
| B08 | Lane B | P0 | S01, B05 | S02 | 90m | [ ] | Unverified |
| B09 | Lane C | P0 | B04, B07 | none | 90m | [ ] | Unverified |
| B10 | Lane A | P0 | B02, B04, B06, B09 | none | 90m | [ ] | Unverified |
| B11 | Lane B | P0 | B02, B08 | none | 60m | [ ] | Unverified |
| B12 | Lane C | P0 | B06, B07, B10 | none | 75m | [ ] | Unverified |
| B14 | Lane B | P0 | B08, B10, B11, B12 | none | 60m | [ ] | Unverified |
| B15 | Lane A | P1 | B10, B14; local core regression gate | none | 90m | [ ] | Unverified |
| B16 | Lane B | P1 | B11, B15 | none | 90m | [ ] | Unverified |
| B17 | Lane C | P1 | B02, B05, B14 | none | 90m | [ ] | Unverified |
| B18 | Lane C | P2 | B14, T02, T03; local T04 extension gate/H04 if enabled | none | 75m | [ ] | Unverified |
| F01a | Lane D | P0 | S00 | S01 | 75m | [x] @rohan | Unverified |
| F01b | Lane D | P0 | F01a | none | 30m | [ ] | Unverified |
| F02 | Lane D | P0 | F01b | B01, B03, B06 | 90m | [ ] | Unverified |
| F03 | Lane D | P0 | F01b | B08, B09 | 75m | [ ] | Unverified |
| F04 | Lane D | P0 | F01b | B04, B10 | 75m | [ ] | Unverified |
| F05 | Lane D | P0 | F01b | B11, B12, B14 | 75m | [ ] | Unverified |
| F06 | Lane D | P0 | F02, F03, F04, F05, B14 | none | 90m | [ ] | Unverified |
| T01 | Lane B | P0 | S00 | S01, S02 | 75m | [x] @rohan | Unverified |
| T02 | Lane A | P0 | B14, F06, T01 | none | 90m | [ ] | Unverified |
| T03 | Lane C | P0 | B12, B14 | none | 75m | [ ] | Unverified |
| T04 | Lane B | P1 | B15, B16, B17, T02 | none | 60m | [ ] | Unverified |
| R01 | Lane A | P0 | B14 | none | 60m | [ ] | Unverified |
| R02 | Lane B | P0 | T02, T03 | none | 60m | [ ] | Unverified |
| R03 | Lane D | P0 | T02, T03, R01, R02 | none | 60m | [ ] | Unverified |

Claim rules: verify hard prerequisites before claiming, use frozen contract mocks only for independent work, record actual owner and WIP, review and test before merge, never mark an open PR complete. Source dev/main branch policy is a team reference; confirm branch protection for this repository. H01 must be explicitly recorded for the exact local revision. Source deadline/targets are documented in pipeline section 7. T04 tests core-compatible extensions first and appends Telegram tests only if B18 is implemented. No new chunk for Q-011. Keep R03/H05 available when optional modules are disabled.

### Revision 4 deviation log

| Date (UTC+6) | Scope | Change |
|---|---|---|
| 2026-12-04 | Source Q-011 / B15 | Adopt default-off numeric tuning fallback under E01; B04 skip unsupported rollback and force approval for `ai_synthesized`, B05 permit read-only simulation only with E01 enabled, B08 Gemini structured bounded proposal; no P0 or relational schema change. |
