# Full serial implementation pipeline — CHA-BAGAN OPS AI

**Status:** proposed execution order, not a completion report. This is the serial build roadmap for this repository, complementing [MASTER_PLAN.md](MASTER_PLAN.md), [IMPLEMENTATION_PLAN.md](IMPLEMENTATION_PLAN.md), [DB_SCHEMA.md](DB_SCHEMA.md), [WORKFLOW.md](WORKFLOW.md), [GEMINI_INTEGRATION.md](GEMINI_INTEGRATION.md) and [ACCEPTANCE.md](ACCEPTANCE.md).

Scope: mandatory R1–R17, corrected/advanced scenarios A–R and architecture/chaos tests first; exactly five P1 innovations E01–E05; optional P2 Telegram only last. Gemini API is the initial reasoning provider. No GraphRAG or separate multi-agent critic. This document is the order for **building** the product, not the incident runtime order (see WORKFLOW.md).

## 1. Complete numbered serial

Start from step 1 in a fresh repo; a task is done only with its required tests and reviewed integration. All statuses here are pending until verified in this repository. The first three human tasks may run simultaneously with bootstrap; H01 is a hard approval gate for persistence, not a reason to idle on pure domain work. Contract dependencies allow mock-based implementation, but real integration must replace mocks before core acceptance. Upstream chunk identifiers and dependencies are retained; the order below deliberately schedules mandatory testing before P1 and final release after the chosen extensions. Some rows can safely run concurrently (section 2). Do not treat every prior row as a hard dependency.

| Step | Chunk | Lane | Priority | Prerequisites | Implement | Completion evidence |
|---:|---|---|---|---|---|---|
| 1 | H01 | Human | P0 | — | Review and explicitly approve DB schema revision 3; reconcile migrations, API/enum mappings and unresolved schema questions. | Approved schema recorded; no persistence chunk before approval. |
| 2 | H02 | Human | P0 | — | Confirm Gemini API access, Docker/workstation resources, secret delivery and official fixtures. | Credentials outside Git; provider and environment smoke plan. |
| 3 | H03 | Human | P0 | — | Confirm rulebook, deadline/freeze, Git branch/review policy and organizer clarifications. | Record decisions; no invented approvals. |
| 4 | S00 | C | P0 | — | Bootstrap Python/Node repo, Docker Compose skeleton, CI and architecture import-boundary test. | Reproducible skeleton starts; CI lint/type/test checks. |
| 5 | S01 | A | P0 | S00 | Define domain types, 10 ports, event/state/error contracts, shared TypeScript API types. | Pure core; contract and architecture tests. |
| 6 | S02 | B | P0 | S00; S01 contract | Fetch official fixtures; normalize compact/corrected/advanced records with provenance. | Fixture schema, exact counts, unknown IDs and replay identity tested. |
| 7 | T01 | B | P0 | S00; S01/S02 contracts | Write independent mandated API/scenario tests; mark unbuilt routes pending explicitly. | Specification tests exist; no unexpected failures. |
| 8 | B01 | A | P0 | S01; S02 contract | Build eligible SLI/SLO, exclusions, budget, four paired burn tiers and 72h evaluator. | Counterfactuals, reset/gap, latency, merchant and low-traffic tests. |
| 9 | B03 | A | P0 | S01 | Build directed blast radius, retry amplification and severity. | Real user vs internal impact; exact entity boundaries. |
| 10 | B04 | A | P0 | S01 | Implement recovery ladder, deterministic safety chain, state machine and Saga contracts. | Refuse unsafe actions, recent human changes and controller conflict. |
| 11 | B05 | B | P0 | S01 | Implement R16 input/tool/output/policy/budget guards and privacy sanitizer. | Injection, invalid tool/IDs, loop, DLP tests pass. |
| 12 | B07 | C | P0 | S00; S01 contract | Run real OTel Collector, Prometheus, Loki and Tempo; implement bounded query adapters. | Actual telemetry, query links and gaps demonstrated. |
| 13 | F01a | D | P0 | S00; S01 contract | Build React/TypeScript/Tailwind shell, role switcher, BST display and typed mock API. | Shell runs; mocks clearly labeled. |
| 14 | F01b | D | P0 | F01a | Apply consistent semantic design tokens and GitHub-style shadcn theme. | Reusable accessible UI foundation. |
| 15 | B02 | A | P0 | S01, H01 | Implement PostgreSQL/Alembic, repositories, audit store, ordering, outbox/leases and encryption. | Real migrations/seed twice; concurrency and privacy tests. |
| 16 | B06 | C | P0 | B01, B02, B03 | Implement FastAPI read/config routes, RBAC, validation, two replicas and HAProxy. | API contracts, readiness and shared data verified. |
| 17 | B08 | B | P0 | S01, B05; S02 contract | Integrate Gemini behind Reasoning port; bounded agent, tools, rules and fault fallback. | Real sanitized Gemini smoke; grounded causes, refusal and budget tests. |
| 18 | B09 | C | P0 | B04, B07; H01 gate | Implement four-source change adapters and isolated Git PR/CI/sync Saga adapters. | Field-level revert, conflict/refusal, compensation and sync tests. |
| 19 | B10 | A | P0 | B02, B04, B06, B09 | Implement durable worker, action/approval/verification/closure commands, idempotency and reconciliation. | One external effect, precise approvals, measured recovery and human closure. |
| 20 | B11 | B | P0 | B02, B08 | Implement correction reuse, calibration and post-incident review. | Recorded feedback changes later decision; denominators and evidence. |
| 21 | B12 | C | P0 | B06, B07, B10 | Instrument own platform; heartbeat, dead-man switch, three alerts and provision Grafana with Prometheus/Loki/Tempo. | Actual alerts fire and clear; degraded mode; Grafana data sources and dashboard. |
| 22 | B14 | B | P0 | B08, B10, B11, B12 | Wire composition root, live/fixture adapters, replay and agent controls. | Complete end-to-end backend; kill switch, L0–L3, adapter switch. |
| 23 | F02 | D | P0 | F01b; B01/B03/B06 contracts | Operations overview, SLO edit, paired burn/exclusions, dependency map. | Actual numbers and impact; configurable objective. |
| 24 | F03 | D | P0 | F01b; B08/B09 contracts | Incident details, evidence links, exact diffs, four sources and review/override. | Operator can inspect and correct attribution. |
| 25 | F04 | D | P0 | F01b; B04/B10 contracts | Plans, approval, Git progress, refusal and verification screens. | Exact review, authorized actions, closure only after verification. |
| 26 | F05 | D | P0 | F01b; B11/B12/B14 contracts | Agent control, trajectories, self-health, audit and learning/review views. | Human takeover/kill switch, alerts and history visible. |
| 27 | F06 | D | P0 | F02, F03, F04, F05, B14 | Wire live API, scenario lab A–R, in-app notifications and extension placeholders. | No default mocks; disabled extension states truthful. |
| 28 | T02 | A | P0 | B14, F06, T01 | Run all A–R, corrected/advanced variants, ports and event replay tests. | All mandatory regression evidence; pending mandatory tests resolved. |
| 29 | T03 | C | P0 | B12, B14 | Run real chaos/failover: API replica, worker, Collector, LLM failures. | Measured resilience, readable history, no duplicate execution. |
| 30 | R01 | A | P0 | B14 | Write five ADRs and actual C4 context/container diagrams. | Architecture matches implementation. |
| 31 | R02 | B | P0 | T02, T03 | Draft technical documentation and security self-assessment from tested core. | Actual versions, test results, limitations and evidence. |
| 32 | B15 | A | P1 | B10, B14; core regression gate | E01 SimPy digital twin and Q-011 default-off bounded numeric synthesis (B04/B05/B08 follow-ups), then E02 versioned checkpoints and scoped progressive remediation. | X01/X02: actual simulation, Q-011 mandatory approval even L3 or escalation, unchanged live state, safe compensation. |
| 33 | B16 | B | P1 | B11, B15 | E03 offline Q-learning; E04 three isolated local clients, distribute weights, train, aggregate FedAvg, evaluate, human promote. | X03/X04: actual updates, holdouts, safety mask, no raw central rows. |
| 34 | B17 | C | P1 | B02, B05, B14; core regression gate; B16 approved artifact for registry | E05 encryption/DLP proof; four Besu QBFT validators; AuditAnchor, ApprovalReceipt, then ModelRegistry; durable async anchoring. | X05: real receipts, tamper detection, unauthorized writer refusal, outage recovery. |
| 35 | T04 | B | P1 | B15, B16, B17, T02 | Run X01–X07; integrate tested extension panels with Lane D. | Core still works with flags off; integrated proof and honest gaps. |
| 36 | H04 | Human | P2 | — | Optional throwaway Telegram bot token and chat alias, supplied securely. | No secrets committed; skip if not building Telegram. |
| 37 | B18 | C | P2 | B14, T02, T03, T04; H04; core and extension gate | Build optional notify-only Telegram adapter last, or explicitly leave disabled. | TG01–TG12, real smoke if enabled; no chat approval or core dependency. |
| 38 | R03 | D | P0 | T02, T03, R01, R02; final selected scope settled | Refresh README, .env.example, release docs and clean-machine reproduction. Rerun regression after extension changes. | Frozen candidate with evidence, disabled flags/known gaps and demo rehearsal. |
| 39 | H05 | Human | P0 | R03 | Approve release, record freeze commit and perform final demo. | No post-freeze changes; actual commit/test evidence for judges. |

## 2. Parallel waves (recommended for four builders)

| Wave | Work that may run together | Exit gate |
|---|---|---|
| W0 — foundation | Human H01–H03; C S00; then A S01, B S02/T01 using shared contracts, C B07, D F01a/F01b | G0: skeleton, shared contracts, fixtures and environment; approved H01 before DB work |
| W1 — measurement and safety | A B01/B03/B04/B02 after their needs; B B05 then B08 after B05; C B07 then B06/B09 as eligible; D F02/F03 on contracts | G1–G2: real calculated impact, evidence, safety and durable storage; initial vertical slice |
| W2 — execution and core integration | A B10 after B06/B09; B B11 then B14 after B10/B12; C B12 after B10; D F04/F05 then F06 | G3–G4: live evidence, Git Saga, agent controls, end-to-end UI and worker |
| W3 — mandatory proof | A T02, C T03, A R01 and B R02 as dependencies clear | G5: actual core R1–R17, A–R and chaos evidence; fix core before optional extensions |
| W4 — five innovations | A B15 (E01, Q-011 with B04/B05/B08 follow-ups, E02) then B B16; C B17 audit/privacy/receipt work in parallel; registry waits for B16 approval; D integrates enabled panels; B T04 after all selected modules | G6: X01–X07 pass or missing features explicitly disabled/documented |
| W5 — optional notification | H04 may be prepared earlier; C/D B18 only after W4 and core gate | Telegram tested or off; append TG01–TG12 results to T04/release evidence if implemented |
| W6 — release | D R03; all lanes refresh R01/R02/test evidence as needed; H05 | G7: clean reproduction, final regression, frozen commit and honest demo |

The waves are a dependency schedule, not guaranteed durations. Use the time available before the actual organizer freeze. Start pure domain and frontend contract work while waiting on approvals. Keep tests running throughout. If core is red, stop optional work. If schedule slips, omit Telegram first; then disable incomplete extensions (within E05, ModelRegistry before ApprovalReceipt; retain baseline privacy). Core must still work without optional modules.

## 3. Development lanes and critical handoffs

- Lane A: S01 → B01/B03/B04/B02 → B10 → T02/R01 → B15. Produces trusted measurement, safety decisions, transactional state, verification and simulation/checkpoints.
- Lane B: S02/T01/B05 → B08 → B11 → B14 → R02 → B16 → T04. Produces validated Gemini proposals, privacy guardrails, feedback and learned advisory models.
- Lane C: S00 → B07 → B06/B09 → B12 → T03 → B17 → B18 (optional). Produces live evidence, API infrastructure, authorized Git effects, monitoring and integrity receipts.
- Lane D: F01a → F01b → F02/F03/F04/F05 → F06 → R03; extension views are connected to actual APIs during W4.
- Human: H01–H03 gate decisions, H04 optional credentials, H05 freeze/demo. Do not inherit approval or completion from a different repository.

Core critical dependency chain includes S00/S01, approved H01/B02, B06 and B09, B10, B12, B14, F06, T02/T03, R02/R03 and H05; B08/B11 feed B14 and frontend contracts feed F06. This is a dependency description, not a calculated duration or a claim of a single longest path.

## 4. Incident runtime checkpoint (what integration must show)

Collect (C) → Observe/impact (A) → Correlate/attribute (B, Gemini and evidence) → Decide (A+B) → Digital Twin if enabled (A) → deterministic safety/dry-run → exact human approval where required → checkpoint/progressive action if enabled (A) → authorized Git or other permitted remediation (C) → actual cause/symptom verification and hold (A) → human closure (D/API) → correction reuse and offline RL/FL (B). All stages persist events; optional E05 anchors sanitized digests asynchronously (C). No simulation PASS proves a cause or authorizes a write. No arbitrary generated shell commands or whole-repo resets. Failed simulation can trigger safe bounded replan/review; failed execution/verification triggers safe reconciliation/compensation or escalation. No fixed four-attempt retry loop.

## 5. Acceptance and implementation rules

- Before each chunk: inspect current branch and source contracts, verify hard prerequisites, claim ownership, identify expected tests.
- During each chunk: implement within lane boundaries, use explicit migrations and typed ports, write tests and preserve evidence, do not commit keys or real customer data.
- Before marking done: run relevant tests, lint, type checks and CI; verify integration with real dependencies; review and merge according to agreed branch policy. An open PR or a draft design is not completion.
- All mandatory requirements and scenario variants must be exercised; use actual backend query results, not copied values. Do not close an incident without verified recovery and human closure. Re-run mandatory regression after extensions.
- Final release: record actual environment, commands, results, known limitations, disabled feature flags, release and model versions, commit hash and demo path. See ACCEPTANCE.md for individual evidence gates.

Source/ordering decisions: the detailed chunk sequence is derived from the team's upstream implementation board and this repository's Revision 3 master plan; the serial ordering, W3-before-W4 gate, and release position are proposed coordination choices. Revision 4 incorporates the supplied upstream Q-011 deviation as a default-off P1 subfeature of E01/B15, not a new chunk or sixth innovation; the 39-step order remains unchanged. H01 is still a draft in this repo. No implementation, test result, schedule feasibility or organizer approval is asserted.

## 6. B15 internal implementation serial (Q-011 added in revision 4)

1. Build and test the ordinary read-only SimPy twin against immutable snapshots; preserve baseline/candidate comparison.
2. Add default-off `extensions.twin.ai_parameter_synthesis` under `extensions.twin.enabled` in config; accept old boolean twin settings only as enabled/disabled with synthesis off.
3. B04 skip unsupported rollback when `change_event` empty; use normal predefined recovery first; integrate Q-011 only for evidence-supported non-Git/non-developer failures with no applicable predefined remedy.
4. B05/B08 validate Gemini numeric proposals and expose only read-only `simulate_plan` while E01 enabled; bounded tools, no arbitrary code or writes.
5. Enforce PASS → exact human approval even L3; RISK/INCONCLUSIVE → developer escalation, no repeated tuning. Revalidate candidate digest/version, dry-run, safety, autonomy/kill switch and approval before dispatch.
6. Complete E02 checkpoint/progressive remediation and observed verification integration; expose report and human controls in UI. Test X01-Q011 and X02, then T04 and disabled-flag X07. No schema migration for Q-011; use existing revision 3 tables.

## 7. Schedule alignment

Uploaded task board records deadline 5 Dec 2026 10:30 UTC+6 and targets 4 Dec 17:00 (foundation/H01), 21:00 (walking skeleton), 5 Dec 03:00 (P0), 06:30 (P1/P2 if tested), 09:30 (freeze readiness). These are source planning targets, not a guarantee or current status; use actual organizer freeze. Q-011 stays inside B15. Preserve mandatory core regression before relying on extensions; T04 X01–X07 precedes optional B18, and TG01–TG12 results are appended afterward if B18 is enabled. R03/H05 must remain possible when any P1/P2 feature is cut.
