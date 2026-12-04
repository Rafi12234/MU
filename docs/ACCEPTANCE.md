# Acceptance, safety and demo checks
All checkboxes are pending in this documentation-only repository.

## Mandatory core
- [ ] R1/R8: eligible edge SLI excludes canary, mesh-local rejection and duplicate retry attempts as specified; display exclusions/counterfactuals, 30-day budget, four paired burns, data gaps, reset, latency, merchant and low-traffic variants. Change objective without reingestion.
- [ ] R2/R9/R10: actual metric/log/trace links and four change sources, exact object/field/old/new/event or explicit proven non-mesh cause, alternatives, insufficient-evidence abstention, identity invariance.
- [ ] R3/R4: separate internal vs user impact, retry amplification, severity, ordered least-invasive plan, named safety guard and ownership/recency conflict.
- [ ] R5/R11: exact approval/dry-run/idempotency, scoped Git PR, CI, merge, sync and reconciliation, conflict-safe compensation; repeat command has one effect; never blindly reset commits.
- [ ] R6/R12: real observed cause removal and symptom recovery, sufficient coverage and hold, failed fix remains open/escalates, human closure and error-budget record.
- [ ] R7/R13/R17: real Collector + Prometheus/Loki/Tempo, actual backend queries, own health, dead-man switch, three firing/clearing alerts, two API replicas behind HAProxy, durable independent worker; kill API/worker/Collector/LLM and show degraded behavior/history.
- [ ] R14/R15/R16: correction reuse and calibration, bounded Gemini agent with fallback, L0–L3 and human controls, injection/malformed/unknown IDs/policy/loop rejection, kill switch within one step.
- [ ] Full corrected/advanced A–R scenarios and mandatory architecture/API/chaos tests; no case-ID hard-coding. See exact scenario matrix in Master Plan sections 9 and 11.

## Extension gates
- [ ] X01 E01: compute baseline/candidate simulation, show assumptions, seeds, PASS/RISK/INCONCLUSIVE and unchanged real state; changed candidate invalidates prior simulation. PASS is not proof of cause.
- [ ] X02 E02: scoped checkpoint, progress, hold, partial failure, safe compensation or human escalation; reject concurrent version changes and duplicate execution.
- [ ] X03 E03: actual Q-table update from verified reward, changed eligible ranking and held-out assessment; safety mask prevents unauthorized action.
- [ ] X04 E04: three local clients receive common classifier, train separately, return weights/counts, validate schema/round/norm/duplicates, verify sample-weighted FedAvg independently, compare holdout metrics, failed quorum produces no model, no raw local rows in coordinator.
- [ ] X05 E05: four-node private Besu QBFT with actual receipts; authorized writer only, duplicate and zero digest rejected, audit/approval/closure/model-promotion integrity, altered record/model mismatch, encryption and DLP tests, chain outage then one reconciled anchor, core continues.
- [ ] X06 integrated scenario: evidence -> twin -> safety/approval -> checkpoint -> Git or permitted recovery -> measured verification -> learning -> async anchor; no sensitive leakage.
- [ ] X07 disable all five extensions and Telegram; mandatory core still passes and privacy stays enabled.
- [ ] Telegram, if built last: TG01–TG12 fake API tests and actual smoke; notify-only, no approvals over chat, sanitized content, bounded retries and outage isolation.

## Database and release
- [ ] Authorized H01 review and explicit approval of DB_SCHEMA.md; run real PostgreSQL migrations, seed twice, check FK/check/index rules, run overlapping fixture replays, audit sequence concurrency, stale write and worker crash reconciliation, encryption/authorization and extension migration isolation.
- [ ] Record actual version/commit, command, environment, result, log/receipt links, known limitations and unresolved organizer questions; no fabricated metrics.
- [ ] Demo: customer error vs raw dashboard, exact ledger configuration evidence, simulation, approval and PR, verified recovery, correction/learning, tamper proof if implemented; include refusal, missing evidence and failover examples. Human controls and history remain available. Show disabled modules honestly.
