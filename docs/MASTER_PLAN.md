# CHA-BAGAN OPS AI — Final Master Implementation Specification (5 Innovations)

**AI Builders Hackathon 2026 | Grand Finale | Agentic AI & Autonomous Systems (FinTech)**  
**Scope:** R1–R17 + scenarios A–R + selected innovations E01–E05 (E05 includes three smart contracts) + optional Telegram notification adapter, built last  
**Status:** Proposed implementation plan; no implementation or test result is asserted by this document.

**Revision 4 (4 Dec 2026):** incorporates the supplied task board deviation Q-011 as a default-off B15/E01 fallback (bounded numeric AI parameter synthesis with mandatory human approval even at L3). Exactly five innovations and all mandatory requirements are retained. See E01-Q011 below. The relational schema remains revision 3. See [implementation pipeline](IMPLEMENTATION_PIPELINE.md) for the reconciled 39-step sequence.

**Revision 3 (4 Dec 2026):** Gemini API is the selected initial reasoning provider. Exactly E01–E05 remain the selected extensions. See [incident workflow](WORKFLOW.md), [Gemini integration](GEMINI_INTEGRATION.md), [lane implementation plan](IMPLEMENTATION_PLAN.md), [database schema](DB_SCHEMA.md) and [acceptance checklist](ACCEPTANCE.md). Those documents clarify execution boundaries without dropping mandatory R1–R17 or scenarios A–R.  
**Revision 2 [+] (4 Dec 2026):** adds (1) two more blockchain smart contracts to E05 (`ApprovalReceipt`, `ModelRegistry`, Section 7 E05-D) and (2) an optional Telegram notification adapter that sends human-action alerts and recovery reports, built last (Section 6). Everything else is unchanged.

## 0. How to use this file

This is the repository-ready implementation specification for a 3–4 student team. It consolidates the uploaded 45-page problem statement (`CHA-BAGAN_OPS_AI_Clean(3).pdf`, Sections 1–21, Appendices A–D) and the 21-page `CHA_BAGAN_OPS_AI_A_to_Z_Implementation_Playbook.pdf`, plus the team's final five selected innovations. This revision supersedes the previous 15-feature scope; do not implement that earlier extension list. It is written so a developer can implement modules, integrate them, and verify them against explicit acceptance criteria.

- **[M] Mandatory:** required by the organizers. Part II overrides Part I wherever they conflict. Complete R1–R17 and scenarios A–R, not merely R1–R6 and A–H.
- **[E] Extension:** one of the five selected innovations; valuable but not independently required by the organizers. Some extend existing required behavior.
- **[P] Proposed:** a team implementation decision, suggested tool, interface, schedule or numerical setting, not an organizer requirement.
- **[S] Stretch:** optional scope in Sections 14A–14D unless promoted by Part II.
- **[+] Revision 2 addition:** text added in revision 2 at the team's request. It is combined with the tags above ([E] or [P]) for its status.
- An unchecked task is not a claim of completion. Mark a task done only after its acceptance test passes. Record `implemented`, `simulated`, `measured`, `proposed`, or `not tested` honestly.
- Core requirements must work without optional modules. Keep extension flags off until tested. Do not silently turn off mandatory functionality or substitute mocked output for working features.
- The fixture package and official rulebook were not supplied with the PDFs. Obtain the official files and competition clarifications before claiming full compliance. Do not use real customer data, production credentials or production infrastructure.

### Revision 2 changes [+]

The team asked for two additions on top of the existing plan. R1–R17, scenarios A–R, E01–E04, the ten mandatory ports, the design patterns and the state machine are unchanged.

| Where | Change |
|---|---|
| Header, Section 0, 1.0, 1.4 | Revision marker, `[+]` tag, scope lock updated: E05 now covers three smart contracts; the Telegram adapter is added as a delivery adapter, not a sixth innovation |
| Sections 3.1–3.5 | Stack rows, C4 lines, Notification port row, repository tree |
| Section 4.2 | New Notification entity; new extension record types |
| Section 6 | Notifications panel row; new specification "Telegram notification adapter" with tests TG01–TG12 |
| Section 7 (intro, 7.1–7.4) | Flags, E05 technology and purpose, new E05-D (ApprovalReceipt and ModelRegistry), acceptance items 6–9, workflow diagram, storage and API table, X05 and X07 |
| Section 8 | Ownership, timeline G6, dependencies, cut rule, build cards, startup commands |
| Sections 9.4, 10.3, 10.4 | Test suite line, freeze notes, demo plan |
| Sections 11.3–11.5 | Checklist, organizer questions 7–10, references |

Rule of thumb for the two additions: neither one may approve, block, promote, close or change anything in the core, and neither one may be a runtime dependency of the incident path. Telegram is built last and dropped first if time is short.

### Contents

1. Product, domain and system boundaries
2. Requirements and corrected interpretation
3. Architecture, stack and repository structure
4. Contracts, data model and lifecycle
5. Implementation of R1–R17
6. Operator application and observability (includes the Telegram notification adapter [+])
7. Implementation of all E01–E05 innovations (E05 includes the smart-contract set [+])
8. Setup, task ownership and 24-hour roadmap
9. Scenario acceptance matrix and test strategy
10. Documentation, deployment, release and judging
11. Final traceability checklist and unresolved questions

---

## 1. Product, domain and system boundaries

### 1.0 Final scope lock [M + E]

| Scope | Final decision |
|---|---|
| Official requirements | All R1–R17, all A–R scenarios, corrected/advanced variants, mandatory architecture, tests and submission artifacts retained |
| E01 | Digital Twin Simulation |
| E02 | Checkpoint-Based Rollback & Progressive Remediation |
| E03 | Reinforcement Learning (RL) |
| E04 | Federated Learning (FL) |
| E05 | Blockchain Integration, with integrated data privacy, encryption and secure AI access; three append-only smart contracts (`AuditAnchor`, `ApprovalReceipt` [+], `ModelRegistry` [+]) |
| [+] Telegram notification | Optional push notifier on the mandatory Notification port; delivery adapter, not an innovation; built last |

Exactly five extension modules (E05 now covers three small smart contracts, see E05-D). The Telegram notification adapter [+] is not an extension module or a sixth innovation: it is an optional delivery adapter on the mandatory Notification port, built last (Section 6, Telegram notification adapter). No separate multi-agent/critic platform, forecasting ML, Knowledge Graph/GraphRAG, vector RAG, standalone OPA service, business-loss estimator or advanced testing platform. The mandatory bounded agent, dependency traversal, evidence retrieval, operator-correction reuse, code-enforced safety, blast-radius analysis, stage logs and mandatory chaos tests remain fully in scope. Progressive remediation belongs to E02; explainable audit history is a core requirement enhanced by E05. Security controls are part of E05, not a sixth innovation. All extension settings and numerical examples are proposed, not organizer requirements. Use the competition fixtures only as permitted; never treat scenario IDs as model features or hard-code outcomes.


### 1.1 Product objective [M]

Build a working, human-controlled AI incident commander that collects telemetry, computes genuine service-level impact, correlates evidence, finds the actual cause of failures, proposes and executes permitted remediation, verifies recovery, and reuses feedback. It must identify unsafe actions and insufficient evidence and stop appropriately. An LLM chatbot wrapped around a dashboard is not sufficient. The application is the monitoring and recovery platform, not a real payment service.

**Final pipeline (Part II, Section 18):**

```text
Collect -> Observe -> Correlate -> Attribute -> Decide -> Remediate -> Verify -> Learn
```

The original five-stage pipeline was Observe -> Attribute -> Decide -> Remediate -> Verify. The eight-stage chain is mandatory. Each stage has typed inputs, typed outputs, recorded evidence and a terminal reason if it stops.

Three core decisions (Section 2): (1) whether the SLO is really burning; (2) whether the reporting service is the responsible component; (3) whether a proposed change is safe and authorized. A correct refusal or abstention is a valid result, not a failed demonstration.

### 1.2 Fictional environment [M, Section 3]

Kolapata Pay has 22 services in the background, eight core services in baseline scenarios. Scenario O must accept additional service identities in the supplied topology. Use exact identities and labels, not fuzzy name matching.

| Service | Owner | Role / edge-path membership |
|---|---|---|
| gateway-edge | TEAM-PLATFORM | Entry point; customer-facing SLI measured here |
| payments-api | TEAM-PAYMENTS | Payment API; caller of Ledger, KYC and live FX |
| ledger-service | TEAM-LEDGER | Writes financial ledger |
| kyc-service | TEAM-RISK | Identity verification |
| fx-rates-service | TEAM-PLATFORM | Live FX on customer request path |
| fx-rates-cache | TEAM-PLATFORM | Distinct internal FX cache, not live FX |
| settlement-service | TEAM-SETTLEMENT | Internal batch processing |
| notification-service | TEAM-PLATFORM | Best-effort notifications, off edge path |

```text
Customer -> gateway-edge -> payments-api -> ledger-service
                                      +--> kyc-service
                                      +--> fx-rates-service
Internal: settlement-service, notification-service, fx-rates-cache
```

Control-plane examples: `DestinationRule/ledger-service`, `DestinationRule/ledger-service-canary`, separate FX DestinationRules, `VirtualService/payments-to-ledger`, `Service/ledger-service`, `Deployment/payments-api`, `Rollout/payments-api`. Git repositories `infra/mesh` and `infra/services` are synchronized by a controller; controller self-healing may revert direct changes.

### 1.3 Users and roles [M, Sections 2, 7–9, 20]

Seed demo roles: on-call SRE, platform engineer, service owner, engineering manager. The operator can confirm/correct attribution, review and edit plans, approve/reject exact permitted actions, take over, lower autonomy, use kill switch, and close after verified recovery. Show budgets to the manager; show configuration and controller ownership to platform engineer. Exact permission assignment is [P]; enforce it server-side, not just via hidden UI buttons. Production identity management is not required.

### 1.4 Scope boundaries

Real Kubernetes, real service mesh, real payment processing, real financial data, real GitOps installation, production mTLS, multi-region deployment, cloud, paid APIs, vector database and blockchain are not mandatory. Local stand-ins for monitored infrastructure are accepted; however, the real OpenTelemetry Collector, free local live telemetry adapters, Git PR adapter/workflow, and two API instances behind a local load balancer are required by Part II. Do not use a simulated Collector in place of the real Collector. The optional Telegram notification adapter [+] is an external free cloud service: it needs internet access and a throwaway bot token, and nothing mandatory may depend on it. English is required; Bangla optional.

---

## 2. Requirement map and corrected interpretation

### 2.1 Official requirements [M]

| ID | Capability | Reference | Main proof |
|---|---|---|---|
| R1 | Honest edge SLI, exclusions, configurable SLO, error budget and four paired burns | §5 | Recompute both input paths and change SLO without reingestion |
| R2 | Exact object/field/value/change attribution with evidence | §5 | Metric, log, trace and ruled-out alternative; abstain when missing |
| R3 | Blast radius, retry amplification and severity | §5 | User vs internal impact and limited pod failure |
| R4 | Recovery ladder and safety classification | §6 | Least invasive plan, refusal reason, approval and ownership |
| R5 | Safe idempotent execution and audit | §6 | Same action twice, one effect, two records |
| R6 | End-to-end verified recovery and human closure | §6 | Fault to closure; failed fix escalates; history survives |
| R7 | Real three-signal collection pipeline | §18 | Collector receivers/processors, outage and gap detection |
| R8 | Advanced 72h SLO evaluator | §18 | Four tiers, reset/gap, latency, merchant and low traffic |
| R9 | Real evidence queries and correlation | §18 | Query links, exact joins, gaps, bounded load |
| R10 | Multi-source mechanism-based attribution | §18 | Four change sources, candidates, flags × reporter, identity |
| R11 | Git-native compensable recovery Saga | §18 | Revert PR, approval, CI, sync, verification and conflicts |
| R12 | Separate cause/symptom verification | §18 | Hold period and metastable storm handling |
| R13 | Self-observability and alerts | §18, §14B | Own SLO, dead-man's switch and three alerts fire/clear |
| R14 | Calibration, reviews and correction reuse | §18 | Earlier correction visibly changes later decision |
| R15 | Bounded tool-using agent and human controls | §20 | L0–L3, trajectory, approval, take-over and kill switch |
| R16 | External guardrails | §20 | Reject injection, malformed output, unknown IDs, loops |
| R17 | Reliable API and independent worker | §18 | Two instances, health-aware balancer, shared keys/outbox |

### 2.2 Section 17 errata — apply corrected fixtures

Part I checks accept either reading if stated; Part II uses the corrected interpretation. Use the corrected version consistently, explicitly record assumptions, and preserve original raw evidence. Never force data to match expected numbers by branching on case ID.

| Errata # | Correct reading and implementation implication |
|---|---|
| 1 | Scenario B: 4,242 failed canary requests + 18 stable failures of 25,758 stable requests = 4,260 / 30,000 = 14.2% raw. Stable error ≈ 0.07%, stable SLI ≈ 99.93%, burn ≈ 0.7×. Original 0.7% error would be 7× burn, not within 99.9% SLO. |
| 2 | `upstream_cx_overflow` fires first and queues; `upstream_rq_pending_overflow` counts fast HTTP 503 rejections (UO). |
| 3 | `maxConnections` reduction 200→20 alone causes queueing; the same commit also reduces `http1MaxPendingRequests`. Read exact new/old pending values from fixture, do not invent them. |
| 4 | D: 3,600 failed attempts / 32,400 ≈ 11.1%; 1,200 unique failures / 30,000 = 4%; 3 attempts per failed request; total/(total−retry) = 32,400/30,000 = 1.08× overall amplification. |
| 5 | A five-minute fixture does not establish one-hour burn. At steady request rate and 55 clean preceding minutes, 1h burn ≈ 11.8×, below 14.4×; short burn 142×. If history unavailable, show unknown, or label an explicitly simulated assumption. |
| 6 | Long window gives significance; short window ANDed with long makes alert reset quickly. |
| 7 | UT=504 deadline; UH=503 no healthy upstream from caller outlier detection; connection breaker per caller sidecar unless shared ambient waypoint, so scaling 6→12 may reduce errors. `upstream_cx_pool_overflow` is a different breaker; URX means retry/attempt exhaustion. |
| 8 | Default Istio access log is TEXT with flags. UC=connection termination, UO=overflow. CLIENT span belongs to payments-api; missing ledger SERVER span can be evidence, but sampling prevents treating absence as definitive proof. RL flag in span; header `x-envoy-ratelimited` is not a span tag. 429 configurable; trace sampling and trimmed stats can create gaps. |
| 9 | Git contains bad configuration; flap ≈0.7% ↔ 14% with growing self-heal backoff. Excluded canary and shed requests can still be real user failures; separately report their health and volume. |
| 10 | Commit 02:01 vs onset 02:05 is inconsistent with full 02:00–02:05 failure window. Preserve separate commit, merge, sync and onset timestamps. Do not fabricate a timeline to reconcile. |
| 11 | 22 min at 14.2% ≈7% of 30-day budget under steady traffic; tiers 3–4 may ticket instead of page but must record a visible decision; Appendix A.4 code has no exclusions; use 4,260 for A; 30s self-heal example is Argo-specific not universal Flux; FX trap is label normalization. |

---

## 3. Architecture and technology choices

### 3.1 Proposed stack [P]

| Layer | Selection | Role |
|---|---|---|
| Frontend | React, TypeScript, Tailwind CSS; Recharts and React Flow as needed | Operator command center |
| Backend | Python, FastAPI | Driving HTTP adapter; two independent API processes |
| Domain | Pure Python dataclasses, enums, protocols and functions | No framework/DB/HTTP/LLM/Git/telemetry client imports |
| Worker | Separate Python process, durable PostgreSQL jobs | Agent, replay, Saga and notification execution |
| Database | PostgreSQL | Events, evidence, projections, approval/action keys, outbox, corrections |
| Load balancer | HAProxy | Active readiness checks; independent API instances |
| Telemetry | OpenTelemetry Collector contrib, Prometheus, Loki, Tempo | Real collection and one backend per signal |
| AI | Google Gemini API via Python google-genai SDK (initial provider), deterministic rules adapter, fault adapter | Bounded agent; local or hosted LLM per availability |
| Git | Local isolated Git repository and PR-capable adapter (sandbox remote or local Git service) | Field-level recovery and simulated controller sync |
| E01/E02 | SimPy, Python, Git, PostgreSQL | Bounded queue twin, checkpoints and progressive recovery |
| E03 | NumPy, small tabular Q-learning | Offline recovery-action ranking; no LLM fine-tuning |
| E04 | Flower, NumPy, small scikit-learn SGD classifier | Three local learning clients and weighted FedAvg |
| E05 | Hyperledger Besu (private QBFT), Solidity, Web3.py, SHA-256, Python cryptography (AES-256-GCM), TLS, RBAC and deterministic DLP | Asynchronous audit anchoring, approval receipts and model registry [+] (three append-only contracts), encrypted private data and controlled egress |
| Notifications [+] | Telegram Bot API over HTTPS (`httpx`), worker-side adapter behind the Notification port, local fake Bot API server for tests | Optional push alerts and recovery reports; built last |
| Dev/QA | Docker Compose, Git, pinned dependencies, pytest, frontend tests | Reproducible startup and test evidence |

These are not vendor requirements. Pin versions only after a successful local smoke test; validate API/exporter compatibility. No real credentials in source. HAProxy is selected rather than a passive-only balancer because active health checks simplify the R17 demonstration.

### 3.2 C4 diagrams — documentation seeds [M, §19]

Produce actual C4 context and container diagrams in `docs/c4/` with named responsibilities, boundaries and labeled relationships. The following Mermaid drafts are proposed starting points, not evidence of a completed architecture.

```mermaid
flowchart LR
    SRE[On-call SRE] --> IC[CHA-BAGAN OPS AI]
    PE[Platform engineer] --> IC
    SO[Service owner] --> IC
    EM[Engineering manager] --> IC
    KP[Kolapata Pay simulated services] -->|Telemetry| IC
    IC -->|Scoped queries| TB[Telemetry backends]
    IC -->|Typed reasoning| LLM[LLM provider]
    IC -->|Reviewed PR| GIT[Git configuration repository]
    GIT -->|Sync| KP
    IC -->|Sanitized alerts and reports, optional| TG[Telegram Bot API]
```

```mermaid
flowchart TD
    UI[React operator UI] --> LB[HAProxy]
    LB --> A[API A]
    LB --> B[API B]
    A --> DB[(PostgreSQL shared events and jobs)]
    B --> DB
    W[Separate worker and domain core] <--> DB
    F[Fixture replay] --> O[Real OTel Collector]
    A --> O
    B --> O
    W --> O
    O --> P[Metrics backend]
    O --> L[Logs backend]
    O --> T[Traces backend]
    W -->|Query ports| P
    W -->|Query ports| L
    W -->|Query ports| T
    W -->|Reasoning port| M[LLM / rules / fault adapter]
    W -->|Remediation port| G[Git PR / simulated cluster]
    W -->|Notification port, sanitized, optional| TGB[Telegram Bot API]
    W -->|Validated advisory events| E[Optional extensions E01-E05]
```

### 3.3 Mandatory ports and adapters [M, §19]

Domain defines interfaces. Infrastructure implements them. Composition root selects implementations through configuration, never by importing adapters into core.

| Port | Contract (proposed signature) | Required implementation |
|---|---|---|
| MetricsQuery | `query(scope, window, expression) -> EvidenceBatch` | Fixture + free local live metrics adapter |
| LogQuery | `query(scope, window, filters) -> EvidenceBatch` | Fixture + free local live logs adapter |
| TraceQuery | `query(trace_id, scope, window) -> EvidenceBatch` | Fixture + free local live traces adapter |
| ChangeEvent | `list_changes(scope, window, sources) -> ChangeBatch` | Four normalized sources (Git, GitOps, K8s audit, feature flags) |
| Remediation | `dry_run(command)`, `execute(command)`, `reconcile(key)`, `undo(command)` | Simulated-cluster and Git PR adapters |
| Reasoning | `step(context, allowed_tools, remaining_budget) -> ValidatedProposal` | Gemini API, deterministic rules, fault replay of `fixtures/agentic/llm-faults.json` |
| Notification | `deliver(event_id, recipient, message)` | Deduplicated notification adapter (in-app/outbox mandatory; Telegram adapter [+] optional, built last) |
| AuditStore | `append(events, expected_version)`, `read_stream(id)` | Persistent event store + projections |
| Clock | `now()` | Wall-clock and deterministic replay clock |
| IncidentCommand | `handle(command, actor) -> CommandResult` | Driving API/UI command adapter |

Every port has contract tests. Every outbound adapter has timeout, circuit breaker, bulkhead (failure isolation) and retry budget. Query returns evidence IDs or explicit gap. Writes are scoped, checked and reconciled on uncertain completion. During judging switch one telemetry adapter by configuration only and rerun an incident.

### 3.4 Mandatory design patterns [M, §19]

| Pattern | Implementation / proof |
|---|---|
| Pipes and Filters | Independent typed eight-stage functions; any stage records stop reason |
| Strategy + Specification | Configuration-selected SLI exclusions, budget methods, ladder policy and autonomy; each rule explains itself |
| Chain of Responsibility | Ordered safety gates; new independent guard does not require editing previous guards |
| State | Legal status transitions; invalid closure cannot occur |
| Command + Saga | Action key, precondition, execute and undo; compensations reverse completed steps |
| Transactional Outbox | Save event + dispatch record atomically; durable retries/deduplication |
| Event Sourcing + CQRS | Append-only domain history; rebuild UI projections; separate command and query routes |
| Anti-Corruption Layer | Normalize external schemas, labels, flags and model output at adapter boundary |
| Circuit Breaker, Bulkhead, Retry Budget | Isolate outbound failures; bounded fallback; no runaway polling |
| Observer / Domain Events | Subscribe UI projection, audit and notifier to stage/human events; core never calls UI |

### 3.5 Repository structure [P]

```text
cha-bagan-ops-ai/
├── app/
│   ├── core/{domain,ports,policies,stages,events}/
│   ├── adapters/{fixtures,telemetry,reasoning,git,storage,notifications/{inapp,telegram}}/
│   ├── api/
│   ├── worker/
│   └── bootstrap/
├── web/{src,tests}/
├── infra/{compose,collector,prometheus,loki,tempo,haproxy,git-sandbox,besu}/
├── config/{slo,policies,roles,adapters,extensions}/
├── fixtures/{corrected,advanced,agentic}/
├── extensions/
│   ├── twin/{simulator,validation}/
│   ├── checkpoints/{snapshots,progressive}/
│   ├── learning/{environment,qlearning,evaluation}/
│   ├── federation/{client,server,features,evaluation}/
│   └── ledger/{contracts,anchoring,verification,privacy,receipts,registry}/
├── tests/{unit,contract,architecture,replay,chaos,scenarios,integration}/
├── docs/{adr,c4,evidence}/
├── scripts/
├── .env.example
├── .gitignore
├── compose.yaml
├── Makefile
├── dependency-lockfiles
└── README.md
```

Keep core and optional extension dependencies separate. Add import-boundary test before other work; CI must fail if core imports adapters or frameworks. Use meaningful incremental commits and keep official fixture provenance recorded.

---

## 4. Contracts, data model and lifecycle

### 4.1 Fixture ingestion [M, Appendix A; §8, §10]

- [ ] Obtain original `fixtures/index.json`, `scenario-A.compact.json` through H, `corrected/`, `advanced/`, `advanced/variants/`, `agentic/llm-faults.json`, and `make_fixtures.py` where provided. Names reflect the statement; verify actual package.
- [ ] Parse column arrays into named records. Derive `REQ-00001` from one-based row number; namespace by dataset/run to avoid collisions. Timestamp offsets are seconds from `window.start`; reconstruct absolute offset-aware timestamp. Store UTC and display Bangladesh UTC+6.
- [ ] Validate record shape, source, IDs, timestamps and labels. Preserve original content and immutable digest. Unknown identifiers remain unknown and are routed to review.
- [ ] Keep both request-observation and metric-series paths. Most baseline cases contain 30,000 rows over five minutes at 100 requests/s; D contains 32,400 attempts. Do not infer nonexistent 72h history. Use actual corrected/advanced data for Part II.
- [ ] Replay data through fixture adapters and real Collector path. Use virtual clock for reproducibility. A fixture load is not incident detection: compute from data. Never branch decisions on scenario ID, record ID or known expected result.

### 4.2 Shared model [P field names; M meaning]

| Entity | Essential fields / constraints |
|---|---|
| Service / Route | stable ID, owner, labels, edge membership, directed dependency edges, source |
| Request | stable observation ID, request identity, time, route, service, outcome, attempt_number, is_canary, mesh_rejected, latency, merchant if supplied |
| Evidence | ID, source, kind metric/log/span, window, entity, labels, trace/span/request IDs, raw pointer, digest, query ID |
| QueryRecord | query text, backend, scope, time range, result IDs/count, error/gap, executed time |
| ChangeEvent | source, object/path/field, old/new, commit, author/merger/bot/service account, commit/merge/sync time, emergency ID |
| SLOConfig | service/route/merchant, objective, window, exclusion policy, tiers, latency threshold, low-traffic policy, strategy, version |
| SLOResult | numerator/denominator, exclusions + overlaps/counterfactuals, raw/eligible error, tier results, coverage, budget, timestamp/config version |
| Incident | ID, version, severity/reason, lifecycle state, decision state, observation links, scope, budget, candidate causes, closure reference |
| Attribution | object/field/old/new/change ID, evidence IDs, alternatives/reasons, missing evidence, human confirmation or correction |
| Plan / Action | ladder level, order, type, target, exact args, precondition/version, dry-run, idempotency key, class/reversibility, blast radius, status, compensation |
| Approval | exact action/args digest, target version, approver, role, reason, time, expiry, approved/edited/rejected |
| Event | event ID, stream ID, sequence/version, stage, actor, time, entity, event type, before/after, outcome, evidence |
| Trajectory | step, input digest, reasoning summary, tool/args/result, guard results, time, token usage, model version |
| Outbox / Job | unique dispatch key, event reference, state, lease, attempts, available time, receipt |
| Notification [+] | notification ID, event reference, kind, recipient alias, unique dispatch key, state PENDING/SENT/FAILED/BLOCKED, attempts, payload digest (no raw text), channel, time basis (wall clock or replay-simulated) |
| Verification | before/after SLO, cause_removed, symptom_resolved, hold duration/coverage, budget consumed, result |
| Correction / Learning | previous and corrected claims, actor, rationale, context/evidence, outcome, model/policy version, reward if enabled |
| Extension records | twin run, checkpoint, progressive step, RL transition/policy, FL round/model, anchor receipt, approval receipt, model-registry entry, privacy event; isolated from core write authorization |

Recommended DB constraints: unique `(stream_id, sequence)`, unique evidence source IDs within source/run, unique action idempotency key, unique outbox delivery key. Use transactions and optimistic version checks. Do not store essential state in API-process memory. Persist raw evidence separately from derived projections.

Identity policy (Section 8): same entity/window/underlying measurement is one observation; similar values on different entities are separate. Link evidence without rewriting or re-timestamping it. Recurrence after closure creates a new incident, optionally linked; reopening when recovery never worked preserves original closure and reason. Store processing status separately from confirmed human decision status.

### 4.3 State machine [M, §9]

```mermaid
stateDiagram-v2
    [*] --> DETECTED
    DETECTED --> ATTRIBUTING
    ATTRIBUTING --> ATTRIBUTED: supported claim
    ATTRIBUTING --> NEEDS_REVIEW: insufficient evidence
    NEEDS_REVIEW --> ATTRIBUTING: reviewer input
    ATTRIBUTED --> PLANNING
    PLANNING --> AWAITING_APPROVAL: approval required
    PLANNING --> EXECUTING: permitted action
    AWAITING_APPROVAL --> EXECUTING: approved and revalidated
    AWAITING_APPROVAL --> NEEDS_REVIEW: rejected
    AWAITING_APPROVAL --> ESCALATED: timeout
    EXECUTING --> VERIFYING: executed
    VERIFYING --> RESOLVED: verified and human closure
    VERIFYING --> PLANNING: failed verification / bounded replan
    VERIFYING --> ESCALATED: unsuccessful recovery
    PLANNING --> ESCALATED: unsafe / cannot proceed
    EXECUTING --> ESCALATED: cannot proceed
    ESCALATED --> PLANNING: human resumes
    RESOLVED --> ATTRIBUTING: human reopens with reason
```

Never allow a model to directly mutate incident status. Only validated tool results and human commands cause domain transitions. Closure requires verified recovery record AND human closure record AND budget consumption. A successful command does not imply resolved symptoms. Keep earlier events immutable.

Minimum history event types: `incident_detected`, `indicator_computed`, `cause_attributed`, `cause_declined`, `severity_changed`, `plan_proposed`, `approval_requested`, `action_executed`, `action_replayed`, `action_refused`, `recovery_verified`, `incident_resolved`, `incident_escalated`. Add events for approval decisions, stage transitions, corrections, guardrails, compensation, takeover, kill switch and reopens.

### 4.4 Suggested API [P, §§11–12]

| Method / path | Behavior |
|---|---|
| GET `/services`, `/slo`, `/observations` | Directory, current configuration and evidence |
| GET `/incidents`, `/incidents/{id}` | Filtered list and full detail |
| POST `/incidents/{id}/attribution` | Confirm/correct/decline attribution |
| PATCH `/incidents/{id}` | Authorized severity change/review |
| POST `/incidents/{id}/plans`, `/approvals`, `/actions` | Plan, exact approval, durable execution |
| POST `/incidents/{id}/verification`, `/closure` | Record observed verification, then human closure |
| GET `/revisions`, `/history/{entity_id}` | Change history and decision events |
| POST `/replay`, `/agent/control` | Demo replay and authenticated controls |
| GET `/events?after=sequence`, `/health/live`, `/health/ready` | Poll projections; health endpoints |

Abbreviated paths for plan/actions are under `/incidents/{id}/`. Actual paths and HTTP codes are suggestions, not scored individually. Validation order: field presence/type -> identifier resolution -> idempotency -> authorization/approval -> state preconditions. Return original outcome for an authorized replay even if incident advanced. Authenticate caller at boundary and never disclose another actor's data through replay.

Example error: `{"error":"APPROVAL_REQUIRED","message":"Action requires approval","detail":"Platform engineer must approve exact arguments"}`. Distinguish invalid input (400/422), unknown ID (404), permission (403), missing approval/state conflict/recent-human/closure without verification (409), replay (200), unavailable dependency (503 or recorded processing failure). Preserve prior state and audit refusal. Polling is sufficient; WebSockets/SSE optional.

---

## 5. Implementation of all mandatory capabilities

### R1 — Honest SLI, SLO and error-budget engine (§5)

**Input:** normalized observations and metric series; topology; SLO config; replay clock. **Output:** immutable SLO evaluation with numerator, denominator, exclusions, raw and filtered error, four paired windows, budget, coverage and decision.

- [ ] Evaluate every edge-path service using the challenge-defined edge SLI. Off-path services report internal metrics, not fabricated user-facing SLIs.
- [ ] Exclude active canary traffic, local rate-limiter rejections and duplicate failed attempts. Track each rule's removed request IDs/counts, overlap, and counterfactual SLI if that rule is disabled. Report actual canary health and shed rate separately.
- [ ] Compute `SLI = success / eligible`, `error_fraction = failed / eligible`, `allowed_fraction = 1 - SLO`, `burn = error_fraction / allowed_fraction`. Zero denominator or unavailable data is unknown. Deduplicate customer requests before counting; do not sum downstream attempts into customer impact.
- [ ] Budget allowance = eligible requests across configured rolling window × allowed failure fraction; remaining = allowance − actual failed eligible requests. Preserve budget across restart and record incident consumption. For incomplete history, show observed coverage and label any estimate rather than claiming full observed budget.
- [ ] Evaluate all four paired-window tiers using the same stored history; both windows must satisfy the configured threshold. Display both values, coverage, threshold and outcome. Configurable default SLO 99.9%, budget 30 days; do not hard-code. Tier definitions default to challenge ladder.

| Tier | Long | Short | Burn threshold | Decision |
|---|---|---|---|---|
| 1 | 1h | 5m | 14.4× | Page |
| 2 | 6h | 30m | 6× | Page |
| 3 | 24h | 2h | 3× | Page or documented ticket |
| 4 | 72h | 6h | 1× | Page or documented ticket |

- [ ] Unit test exclusions, overlapping rules, retries, no data, threshold boundary and window pairing. Compare calculation from request rows and metric series. Change 99.9% to 99% without reingestion and demonstrate recalculation. Never trust an existing dashboard number as the SLI.

**Done:** corrected A–D calculations reproduce; paired-window decisions and counterfactuals visible; configuration and budget survive restart. With 100 req/s, Appendix C's 30-day allowance is 259,200 failures of 259,200,000 requests; 4,260 failures consume ~1.64% of that allowance, not 14.2% of the full budget.

### R2 — Evidence-based root cause attribution (§5)

**Input:** anomaly, evidence bundle and changes. **Output:** structured attribution, candidate list, supporting evidence, alternatives, gaps and review status.

- [ ] Query metrics, logs and traces and retrieve configuration history. For a supported mesh cause, require exact object kind/name, field, previous/current value, change event and at least one metric series, log line and trace span; include one ruled-out alternative.
- [ ] Identify the actual failing mechanism rather than reporting service or approximate name. For scenario A use `DestinationRule/ledger-service`, `trafficPolicy.connectionPool.tcp.maxConnections`, 200→20, commit `a41f9c2`, and corrected pending-limit change from evidence.
- [ ] Use the LLM for substantive semantic interpretation of logs, diffs, trace ownership or causal explanation. Validate structured output and all evidence IDs outside the model. Distinguish claimed cause from operator-confirmed cause.
- [ ] If specific cause cannot be proven, store candidate correlations and missing evidence, set NEEDS_REVIEW and ask a specific question. For non-mesh cause L name the proven database dependency, explicitly state if no changed config is supported, and exonerate the mesh.

**Done:** A contains exact diff and clickable evidence; similar FX identities never silently merged; P abstains with gaps; operator correction recorded. Do not fabricate percentages or claim absence of a sampled trace proves causality.

### R3 — Blast radius, retry amplification and severity (§§3,5,8)

- [ ] Traverse directed dependency graph using evidence, route membership and request IDs. Report impacted routes, services, journeys, replicas, eligible request counts and failed customer counts. Do not expand scope merely because services share a namespace/team.
- [ ] Show internal failed attempts vs unique failed user requests. In D, 3,600/32,400 ≈ 11.1% attempts fail, 1,200/30,000=4% unique failures, 3 attempts per failed request and 1.08× total load. Distinguish these two amplification measurements.
- [ ] SEV-1: edge impact crosses applicable burn threshold; SEV-2: limited degradation (canary/pod/route/internal dependency); SEV-3: anomaly without measured customer impact; UNATTRIBUTED: evidence insufficient for cause. Explain every severity decision. No required fixed numerical severity formula beyond published distinctions.

**Done:** E identifies exact crashed pod among six, five ready, no edge budget burn, SEV-2. N limits scope to slow routes; O correlates widespread alerts into one supported incident. Counts do not determine severity alone.

### R4 — Recovery ladder and safety chain (§6, §19)

- [ ] Build a plan from applicable least-invasive actions in this order: retry with backoff → refresh → circuit-break → fallback → rollback → quarantine → escalate. Do not blindly attempt all actions or restart the reporting service by default.
- [ ] Every action has target, exact args, ladder level, precondition/version, class (idempotent/non-idempotent/irreversible), reversibility, blast radius, approval needs, dry-run and compensation where possible.
- [ ] Code-enforced safety chain in this order: human-recency → emergency → self-heal ownership → sync window → idempotency → blast radius → autonomy → approval. Each gate returns named reason and evidence. Recent identified human changes within 30 minutes and declared emergency changes never auto-revert. Commit word `hotfix` alone is not an emergency declaration; read configured pattern and actual change-record ID.
- [ ] Detect controller ownership and refuse direct out-of-band writes that will be reverted. Route to a separately gated Git-native plan; human approval does not override forbidden actions.

**Done:** F and G produce genuine refusal or held plan with principal, age, ownership and named guard; non-idempotent action held; policy remains independent of model or critic.

### R5 — Safe idempotent execution and audit (§6)

- [ ] Submit only authorized exact action with durable idempotency key, approved args digest, expected target version. Store action request + outbox + event atomically. Worker claims durable jobs with leases; never run mutations inline in HTTP handler.
- [ ] Recheck preconditions, ownership, approval expiry and current autonomy just before execution. Distinguish retrying delivery of a command from retrying a business action. Reconcile uncertain external completion using actual target revision, PR identity or external operation key before retrying.
- [ ] Log actor, role, time, evidence, action, before/after values, outcome, replay/refusal and compensation. Do not erase previous audit records. A database unique constraint alone cannot prove exactly-once external effects.

**Done:** two identical submissions (including across API replicas) cause one effect and two recorded submissions; replay returns original outcome even after status changes. Crash after external effect before acknowledgement is reconciled rather than repeated.

### R6 — Verified recovery, closure and resilience (§6, §9)

- [ ] Run complete fault → detect → attribute → decide → approve if needed → execute → verify → human close workflow. Keep platform health/history readable if monitored service is down.
- [ ] Persist verification and error-budget consumption. Failed verification triggers bounded replan or escalation with evidence; failed remediation must not loop. A command's success is not proof of recovery.
- [ ] Allow humans to close only after verified indicator recovery. Preserve original closure on reopen and prior incident history when replaying another fault.

**Done:** end-to-end approved recovery recorded; H escalates despite full monitored-service outage; invalid closure rejected and recorded.

### R7 — Real OpenTelemetry Collector (§18)

- [ ] Configure real Collector contrib distribution with OTLP HTTP/gRPC and Prometheus receivers. Receive all three signals; use `memory_limiter`, `resource`, `transform` for semantic-convention normalization, `batch`, and `tail_sampling` on traces retaining errors. Validate processor order and grouping; same trace's spans must reach same sampler.
- [ ] Export to one backend per signal: metrics to Prometheus through supported scrape or timestamp-preserving ingestion, logs to Loki through supported ingestion, traces to Tempo through OTLP. Verify pinned versions and historical timestamps; avoid ingesting duplicate metric paths.
- [ ] Replay fixtures through collection and real query adapters. Track stable source IDs, sequence, watermark and deduplication keys. Bounded retry/spool; label gaps if data irrecoverable. Normalize legacy/current attributes while preserving raw records.
- [ ] Exercise broken `traceparent`, split tail sampler, dropped exemplars and actual 90s Collector outage. UI shows degraded state and gap; replay/resume must not double-count. Never claim recovered evidence that was lost.

**Done:** live backend queries return ingested signals and real IDs; faults are observable; fixture adapter remains independently usable. Record actual collector config and smoke-test results.

### R8 — Advanced SLO engine (§18)

- [ ] Evaluate 72h of 1-minute counters using reset-aware deltas, exact labels and all four R1 tiers. Detect reset and scrape gap, not false zero or negative failures. Show coverage and no-data alert.
- [ ] Implement latency SLI as eligible requests within configured latency target; p99 by route from valid histogram/observations; monitor availability independently. Detect queueing before first 503.
- [ ] Per-merchant availability SLI; merchant M-1007 at 100% failure while overall aggregate healthy. Low-traffic guard with configurable threshold and explicit insufficient-sample outcome.
- [ ] Support occurrences (request-count weighted) vs timeslices (proportion of qualifying intervals) strategies; record chosen strategy/threshold/coverage. Export valid OpenSLO or Prometheus rules reflecting configured objectives and burn windows; validate export.

**Done:** demonstrate all mandatory variants: reset, gap, merchant, low traffic, latency-before-errors, all paired tiers and config recomputation. Scenario N latency fires while availability does not.

### R9 — Real evidence queries and correlation (§18)

- [ ] Execute scoped native PromQL, LogQL, TraceQL or equivalent queries through live adapters. Store actual query text, backend, interval, result IDs, errors and link for operator to inspect. Do not simply show copied fixture values as real backend results.
- [ ] Join by `trace_id`, `x-request-id`, exemplars and normalized labels, with explicit missing links. Use orphan CLIENT spans as evidence when applicable. Retain original label and canonical identity.
- [ ] Bound own query load by time range, result size, concurrency, retries and per-incident budget. Record rate and query cost; no high-frequency unbounded polling.

**Done:** clickable query evidence from actual backend; failed joins visible; alternate fixture/live adapter switch works without core changes.

### R10 — Advanced attribution and change sources (§18)

| Signal | Mechanism / discrimination |
|---|---|
| UO + source reporter | Caller-side overflow: connection overflow queues; pending overflow counts fast 503s; inspect both configured limits |
| UH + 503 | No healthy upstream / caller outlier detection; inspect partial/full ejection |
| UT + 504 | Deadline exceeded; compare route timeout and latency |
| UC | Connection termination; not automatically overflow |
| URX | Retry or attempt exhaustion; distinguish pool breaker |
| RL + 429 (configurable) | Local rate limiting; distinguish application errors; log/header evidence, RL span flag |
| 5xx at source and destination | Possible genuine upstream application/dependency error; inspect server span and DB metrics |

- [ ] Normalize/classify every 5xx/429 by flags × reporter. Keep unknown class if evidence insufficient. Handle missing stats, HTTP/2, ambient waypoint, partial/full ejection and response status ambiguities.
- [ ] Ingest and search all four sources: Git, GitOps sync, Kubernetes audit, feature flags. List searched sources, even if empty/unavailable. Separate author, merger, bot, service account and effective sync time. Tie emergency declaration to actual change ID.
- [ ] Rank multiple candidates by mechanism, dependency path, effective timing and discriminating/contradictory evidence; not merely recency. Provide ruled-out alternatives and structured reasoning summary. Validate evidence IDs and exact entities.

**Done:** I ranks two changes; J identifies older causal change and rejects innocent recent one; K finds outside-Git change; L identifies DB dependency; P abstains. Run variants with shuffled IDs/timestamps and missing stats.

### R11 — Git-native remediation Saga (§18, §19)

| Step | Execute | Compensation / failure handling |
|---|---|---|
| Safety + checkpoint | Validate exact args, target ownership and current revision | No side effect if refused |
| Revert PR | Field-level revert against latest base; preserve unrelated edits | Close unmerged PR; record cancellation |
| Approval + CI | Named human approves exact diff; tests/CI pass; reapproval after edit | Do not merge on failed CI, expired approval or changed diff |
| Merge + sync | Record merge, controller sync and effective desired/live versions separately; respect sync window | If necessary propose gated compensating PR, not unsafe direct write |
| Verification | Check cause removed and symptoms recovered using R8 | Hold next action or escalate; compensate completed mutable steps in reverse order where safe |

- [ ] Implement simulated-cluster and real Git PR workflow adapters against isolated local/sandbox repositories. A real production GitOps controller is not required; simulated controller behavior must be labeled and observable. Confirm organizer expectations for PR workflow.
- [ ] Detect revert conflicts; compute field-level changes without losing concurrent human edits. Require reapproval if args/target version changes. Observe sync completion, not just merge. Predict Flux-style 10-minute silent regression, differentiate Argo timing.
- [ ] Persist each Saga step and compensation, including retries and failures; reconciliation and idempotency per step. If compensation no longer safe, escalate instead of overwriting concurrent changes. Irreversible actions require explicit handling and must not claim impossible undo.

**Done:** approved revert PR with CI and sync evidence; conflict and sync-window variants; direct self-heal conflict refused; compensation and failed compensation tested. Only human closes after verification.

### R12 — Cause removed vs symptom resolved (§18)

- [ ] Keep two independent booleans with evidence and unknown states: configuration/cause removed; symptoms recovered. Evaluate availability/latency using R8 and configurable hold period. Require sufficient coverage and no regression across hold.
- [ ] If cause restored but retries still overload system, recognize metastable storm; display cause removed, symptoms persist. Propose controlled load shedding, held for approval as required; never retry the same rollback indefinitely.

**Done:** M demonstrates separate outcomes, retry evidence, hold timer and safe next step or escalation. Do not compress real hold or 90s test and misrepresent as measured; replay clock labels simulated time.

### R13 — Observe the incident commander itself (§18, §14B)

- [ ] Emit own OTel metrics, logs and traces; span for every stage, tool call and LLM call. Track own SLO, API request rate/latency, queue depth/age, worker heartbeat, action outcomes and dependency state.
- [ ] Dead-man's switch: absence of expected heartbeat triggers alert (prefer independent observer so it still notices a dead platform). Clearly labeled degraded mode when backend or LLM down. Preserve observations, manual review and history. Do not allow loss of audit/state to cause unsafe writes.

| Mandatory alert | Trigger | Clear condition (proposed operationalization) |
|---|---|---|
| Burn | Paired SLO tier crosses threshold over configured windows | Paired condition clears with sufficient data |
| Worker stall / queue age | Heartbeat missing or oldest pending job exceeds configured limit | Healthy heartbeat and queue age below limit |
| Self-heal conflict | Controller reverses platform action / desired-live regression evidenced | Ownership conflict resolved, stable synchronized state |

Each alert has configured observation window, condition, clear condition, evidence and audit record. Show all three firing and clearing. Exact numeric heartbeat/queue thresholds are team decisions, not PDF-imposed.

### R14 — Learning, calibration and post-incident review (§18)

- [ ] Store human confirmation/correction, previous and corrected decisions, rationale, evidence, actor/time and model/policy version. Retrieve relevant validated corrections for later incident context; exact entity and context matching; flag stale/conflicting memories.
- [ ] Generate review from real event history: timeline, impact, cause, alternatives, action, verification, budget, limitations and follow-up. No invented facts.
- [ ] Measure attribution precision = correct claimed causes / adjudicated claimed causes; correct-abstention rate with explicit denominator (e.g. appropriate abstentions / cases judged to require abstention); evidence-path validity = valid supporting evidence paths / checked paths. Report sample sizes, unresolved labels and limitations. Ground truth withheld by organizers; do not claim official accuracy based on synthetic labels.
- [ ] Demonstrate a later changed-ID incident whose decision visibly changes because of earlier correction. Preserve original and revised decisions.

**Done:** feedback changes a later decision, metrics show denominators and review export works. RL and federation are extensions; basic R14 must work independently using structured corrections in PostgreSQL (no separate RAG stack).

### R15 — Bounded agent, autonomy and human-in-the-loop (§20)

```text
Observe context -> plan next step -> validate typed tool call -> execute permitted tool
-> capture result -> reflect -> next step or stop with reason
```

| Level | Permission | Default |
|---|---|---|
| L0 | Read and explain only | All incidents when kill switch active |
| L1 | Suggest attribution and plans; human confirms | Attribution and every R11 Git plan |
| L2 | Execute exact human-approved action/args | Sensitive, non-idempotent, irreversible, recent-human/emergency targets (only if otherwise permitted) |
| L3 | Execute allowlisted idempotent reversible actions within guardrails; never auto-execute Q-011 AI-synthesized tuning | Eligible retry/backoff, refresh, single-route circuit-break |

- [ ] Typed tools: `query_metrics`, `query_logs`, `get_trace`, `list_changes`, `propose_attribution`, `propose_plan`, `open_revert_pr` and separately allowlisted write actions. No shell/raw cluster access. Every write supports dry-run and idempotency key. Tool results and human commands alone change state.
- [ ] Model roles may be one model or multiple; substantive AI operational step must be demonstrated. Rules fallback preserves data and routes uncertain cases to manual review, not pretend AI succeeded.
- [ ] Human checkpoints: confirm/correct cause; approve/edit/reject plan; take over mid-agent; reduce autonomy; kill switch drops every incident to L0 within one step; close verified incident. Record person, role, time and rationale. Approval timeout escalates, never auto-approves.
- [ ] Agent trajectory stores input digest, concise reasoning summary (not private model thoughts), tool, validated arguments, result, guard outcome, duration, token count and model/version. Operator can replay step by step.

**Done:** same eligible action held at L2 and executed at L3 after authorized human raises level; edited plan recorded and executed only after new validation; kill switch stops autonomous action; insufficient evidence asks one specific question.

### R16 — External guardrails (§20)

| Guardrail | Implementation and acceptance |
|---|---|
| Input | Treat logs, commit messages, PR text and span attrs as untrusted data. Flag suspected injection, preserve evidence and ignore instruction. Scenario Q continues legitimate attribution. |
| Tool | Strict allowlist, least privilege, schema/type/entity validation, dry-run + idempotency for writes. Reject unauthorized tool or args. |
| Output | Parse strict JSON schema, validate cited IDs against store and scope. Reject malformed JSON, invented IDs and fabricated probabilities. |
| Policy | Safety chain runs in application code, cannot be bypassed by AI or learned model. AI cannot raise own autonomy. Exact approval required. |
| Budget | Maximum steps, calls, tokens, time and per-hour executed actions; detect repeated identical plan/action by canonical digest; stop and escalate with trajectory. |

[P] Starting limits: 12 steps, 20 tool calls, 8,000 total tracked tokens, 120s investigation, max 3 executed actions/hour/incident plus a global configurable cap; adjust after tests and document. Timeouts for adapters and approval are configurable; short demo timeout labeled as such. Explicit stop reasons for every breach. Never trust an instruction merely because it appears inside a JSON field or retrieved document.

**Done:** R fault adapter replays malformed JSON, unknown evidence, forbidden action and same plan five times; each rejected by named guardrail; loop budget stops. Kill switch and policy tested at every write boundary. No prompt-only security.

### R17 — Load-balanced API and separate worker (§18)

- [ ] Run two separately startable API replicas behind free local load balancer (proposed HAProxy with active readiness HTTP checks). Both use same PostgreSQL event store, job leases, action keys and outbox. UI connects through balancer, not fixed replica.
- [ ] Liveness = process alive; readiness = critical dependencies available. Expose degraded read-only paths as appropriate; ensure unavailable state/audit cannot authorize write. Worker separate from API. Durable pending work resumes after worker restart.
- [ ] Kill one API mid-incident; balancer removes it within configured health-check interval, UI continues, history remains. Replayed same action through surviving instance produces no extra effect. Record actual observed health timing; no unsupported SLA claims.

**Done:** two live replicas verified, active health check and failover captured, separate worker and shared-store idempotency proven. No API-local essential state.

---

## 6. Operator UI, audit and monitoring experience

All panels below are a proposed organization of mandatory functionality, not prescribed separate pages. Use actual API responses and visible loading/error/degraded states, not static example values. English required, Bangla optional.

| Panel | Required or extended content | Actions / acceptance |
|---|---|---|
| Operations overview | Raw/eligible SLI, error budget, four paired windows, exclusions, canary/shed, latency, merchant, severity, platform status | Change SLO/config and see recompute from same stored data |
| Service map | Directed dependency edges, edge vs internal, exact service IDs, affected routes/replicas | Select evidence path; distinguish live FX/cache |
| Incident detail | Status, scope, candidate causes, exact diffs, change sources searched, metric/log/span links, alternatives/gaps | Confirm/correct attribution, review |
| Plans and approvals | Recovery ladder, class, blast radius, dry-run, guard name, args digest, approver, expiry, Git/CI/sync progress | Approve/edit/reject; invalid action visibly refused |
| Agent control | L0–L3, kill switch, takeover, budgets, full trajectory and stage status | Step-by-step replay; kill switch within one step |
| Verification | Cause removed vs symptoms resolved, hold/coverage, before/after, budget and compensation status | Human closure only after verified recovery |
| Scenario lab | A–R and variants, fixture/live config, seed, reset, fault toggles | Replay through actual processing; preserve history; isolate runs |
| Platform health | API replicas, Collector, backends, worker, queue depth/age, alerts, heartbeat, LLM status | Show outage, recovery and all alert clear events |
| Learning/audit | Corrections, calibration, post-incident reviews, searchable event history, integrity if enabled | Export sanitized JSONL; show later changed decision |
| Notifications [+] | Outbox list: kind, recipient alias, status PENDING/SENT/FAILED/BLOCKED, attempts, last error, incident link, TEST message | Works with Telegram off; shows pending, failed and blocked rows honestly |
| Innovation panels | Twin comparison, checkpoint/progressive status, rewards and policy versions, FL rounds, blockchain anchors, approval receipts, model registry and privacy events | Show actual measured/simulated result and status, never fake demo values |

### Stage-wise logging [M + E05]

Persistent event store is authoritative; structured application logs and OTel spans reference the same event/incident/action IDs. Export redacted JSONL for engineers. Preserve originals and separate diagnostic logs from durable decisions. Suggested JSON record (illustrative only):

```json
{
  "event_id": "evt-example-001",
  "incident_id": "inc-example",
  "stage": "remediate",
  "action_id": "act-example",
  "actor": {"type": "agent", "id": "recovery-agent", "role": "planner"},
  "timestamp": "2026-12-03T00:00:00Z",
  "event_type": "action_refused",
  "target": "DestinationRule/ledger-service",
  "config_revision": "example-revision",
  "reason": "Recent human change requires approval",
  "guard": "human_recency",
  "evidence_ids": ["example-evidence"],
  "trace_id": "example-trace",
  "model_version": "example-model",
  "outcome": "HELD"
}
```

Real records contain valid IDs, UTC timestamp, stage, actor, rationale, before/after or outcome; include checkpoint, compensation, policy/model version and reward/anchor status when applicable. Do not log secrets, raw private prompts or sensitive customer data. Keep human and AI decisions distinct. Never let rollback rewrite audit history.


### Telegram notification adapter [+] — optional, built last

**Purpose (plain words):** engineers and service owners will not watch the web page all day. This adapter pushes a short Telegram message when a human is needed, and a short report when a fix has been verified. Telegram only tells people. Every decision stays in the operator application.

**What it is, and what it is not**

- It is an optional delivery adapter behind the mandatory `Notification` port (Section 3.3), fed by the existing transactional outbox and domain events (Observer, Section 3.4). It is **not** a sixth innovation and not an extension module. The in-app Notifications panel is the mandatory channel and stays on.
- **Notify-only.** No approve, reject, edit, close, take-over, autonomy or kill-switch command is accepted from Telegram, and the bot does not read incoming messages. Those actions need exact-argument approval, server-side RBAC and a recorded rationale (R15), which a chat button cannot give safely. [S] A read-only `/status` command is optional and only after a separate security review.
- **Not a source of truth.** The PostgreSQL event store is authoritative. A message is a view of an already committed event; a lost or deleted message changes nothing.
- It cannot change incident state, autonomy, plans, approvals or closure. The model has no tool that calls it.

**Build-last rule.** Start only when all of these hold: (1) gate G5 passed, meaning A–R mandatory regression evidence exists; (2) E01–E05 are each tested or explicitly disabled and documented; (3) the outbox, domain events and the E05-A privacy boundary already work. If a gate is red or time is short, skip it. It is the first item dropped (Section 8.3, Cut rule). Creating the throwaway bot and demo chat (no code) may be done at any time.

#### When messages are sent

| Kind | Fires on (core event or state) | Human needed? | Scenarios that exercise it |
|---|---|---|---|
| `ACTION_REQUIRED_APPROVAL` | `approval_requested`; state AWAITING_APPROVAL | Yes: approve, edit or reject the exact action in the app | A, and any L2/L3 plan that needs approval |
| `ACTION_REQUIRED_REVIEW` | State NEEDS_REVIEW; `cause_declined`; `action_refused` | Yes: review evidence or answer the specific operator question | F, G (refusals), L (cause outside the mesh), P (blind spot) |
| `ESCALATED` | State ESCALATED: approval timeout, unsuccessful recovery, cannot proceed, loop or budget stop | Yes | H, M, R |
| `GUARDRAIL` | Guardrail rejection, kill switch used, autonomy lowered | Review | Q, R |
| `SELF_HEALTH` | R13 alerts fire and clear (burn, worker stall or queue age, self-heal conflict); dead-man's switch | Yes while firing | Any |
| `PROGRESS` (optional, silent) | `action_executed` | No | A: "executed, verifying, not recovered yet" |
| `RECOVERED_REPORT` | `recovery_verified`: cause removed AND symptoms resolved AND hold complete | Only the human closure | A, M after its hold |
| `CLOSED_REPORT` (silent) | `incident_resolved`: human closure recorded | No | All |
| `MODEL_PROMOTION` | A learned model waits for human promotion approval (E03/E04) | Yes | None |
| Grouped form of the above | Alert storm: many alerts, one supported common upstream incident | As above | O |

- "The agent fixed it" is reported only through `RECOVERED_REPORT`, after R12 verification. A successful command alone is never reported as recovery. If the cause is removed but symptoms persist (scenario M) or recovery fails (scenario H), send `ESCALATED` or a held-step message, never "recovered".
- The report states who or what acted exactly as recorded: for example "approved by role platform-engineer, executed idempotently" or "executed by agent at L3, allowlisted reversible action".
- Alert storms (scenario O) produce one grouped message listing the supported common cause and a count, not one message per alert.
- Loudness follows the recorded R1 tier decision: tiers 1–2 page (normal notification); tiers 3–4 follow the recorded "page or documented ticket" decision, and a ticket is sent silently. Always print the decision in the message.
- `ACTION_REQUIRED_*` messages repeat as a reminder (proposed: at half of the approval timeout, at most twice). A reminder never approves anything. When the approval times out the core moves the incident to ESCALATED and the `ESCALATED` message also goes to the fallback on-call chat.

#### Message content and format

- **Allowlisted fields only:** incident ID, severity and reason, tier decision, exact affected service or route IDs, eligible SLI and budget numbers, exact object, field, old and new value and change ID (or "cause outside the mesh: dependency ID"), ladder step, action ID and class, approval state and expiry, refusal reason code and guard name, verification result (cause removed, symptoms resolved, hold, coverage), duration with its time basis, E05 anchor status when enabled, one line saying what the human must do, and a link to the app.
- **Never in a message:** raw log lines, commit messages, PR text, trace payloads, model free text or reasoning summaries, merchant IDs, tokens, keys, secrets, personal names or emails (use roles), stack traces. Untrusted text from commits and logs (scenario Q) therefore cannot reach a chat.
- Use HTML parse mode with every dynamic value escaped. Keep messages under about 1,500 characters (Telegram's hard limit is 4,096). The first line says what to do. One thread per incident (reply to the first message). Label the time basis: `wall clock` or `simulated replay clock`. Label a demo profile "synthetic demo data". Label the test message `TEST`.
- The link must open from a phone: use a LAN host name or address in `ui_base_url`, not `localhost`, and do not expose the API publicly. The message must still be complete without the link.

Illustrative examples (synthetic; real values come from events):

```text
[ACTION REQUIRED] Approve fix - INC-0007 - SEV-1 - PAGE
Edge impact: raw error 14.2% (4,260/30,000), short burn 142x
Cause (evidence EV-12, EV-15, EV-19): DestinationRule/ledger-service
  maxConnections 200 -> 20, change a41f9c2
Ruled out: pod failure (EV-22)
Proposed: Git revert PR, ladder step rollback, class reversible, Twin: PASS
You: review the exact diff in the app, then approve, edit or reject. Expires 14:50.
Open: http://<lan-host>:<port>/incidents/INC-0007
ref 7f3a91 - time basis: wall clock - synthetic demo data
```

```text
[RECOVERED] Verified - INC-0007 - SEV-1
Cause removed: yes (maxConnections back to 200, PR merged, sync confirmed)
Symptoms resolved: yes - hold 10 min, coverage 100% - time basis: simulated replay clock
Actions: 1 - approved by role platform-engineer - executed idempotently
Audit anchor: PENDING
Waiting for: human closure in the app.
Open: http://<lan-host>:<port>/incidents/INC-0007
ref 9c20b4 - synthetic demo data
```

#### Routing and reliability

- Recipients come from a routing table in config: owning team from the topology (TEAM-PLATFORM, TEAM-PAYMENTS, TEAM-LEDGER, TEAM-RISK, TEAM-SETTLEMENT) to a chat alias, plus a fallback on-call chat. The owner of the attributed object decides the team. The demo may use one shared throwaway group. A chat membership grants no permission; the link opens the app login and RBAC.
- Reuse the existing outbox. The unique dispatch key is `(incident_id, kind, subject_id, version)`, so replays and duplicate events create one message. The worker leases the row, sends, and records `SENT`, `FAILED` or `BLOCKED` (Notification entity, Section 4.2).
- The adapter has a timeout, circuit breaker, bulkhead and retry budget like every outbound adapter. A Telegram failure must never delay or block detection, planning, approval, execution, verification or closure. If Telegram is down the row stays `PENDING` or `FAILED`, the in-app panel still shows the message, and sending resumes later.
- Honor HTTP 429 `retry_after` and space sends per chat (Telegram limits messages per second per chat and per minute per group; check the current Bot API FAQ before relying on a number). Keep message order inside a thread.
- Delivery is at-least-once. Telegram has no idempotency key, so after an uncertain timeout a duplicate is possible; the `ref` footer makes it recognizable. Do not claim guaranteed delivery.
- Dead-man's switch (R13): a stopped worker cannot send its own death notice. Send that one from an independent observer process that uses the same adapter code. If that observer is not built, record the limitation and show the condition only in-app.

#### Security and privacy (applies E05-A)

- Every payload passes `sanitize_for_purpose(data, principal, destination="chat_notification", purpose="operator_alert")` after it is built from the allowlist. A denial creates a `BLOCKED` row and a sanitized `notification_blocked` event and sends nothing.
- `api.telegram.org` is allowlisted for the notifier adapter only. Agents have no tool for it and no arbitrary HTTP. Use TLS with certificate verification enabled. Missing token, missing allowlist entry or a policy error fails closed to in-app only.
- The bot token lives in a protected secret file outside Git (placeholder in `.env.example`), never in logs, prompts, outbox payloads, exports or the frontend. Use a throwaway demo bot and a demo-only chat. Revoke the token after the event.
- Telegram bot chats are cloud chats, not end-to-end encrypted. Treat every message as low-sensitivity and never claim a confidential channel.
- Record `notification_sent`, `notification_failed` and `notification_blocked` events with kind, recipient alias, dispatch key, payload digest and status, but no message text, token or chat ID. Anchor them through E05 when it is enabled.

#### Configuration [P]

```yaml
notifications:
  inapp: true            # mandatory channel
  telegram: false        # [+] flag, enable last
telegram:
  mode: notify_only
  parse_mode: HTML
  max_chars: 1500
  ui_base_url: http://<lan-host>:<port>
  routes: {TEAM-PLATFORM: <alias>, TEAM-PAYMENTS: <alias>, TEAM-LEDGER: <alias>, fallback: <alias>}
  reminder_fraction_of_approval_timeout: 0.5
  max_reminders: 2
  silent_kinds: [PROGRESS, CLOSED_REPORT]
# token: secrets/telegram_bot_token (file outside Git, restricted permissions)
```

#### Build tasks

- [ ] No-code prep: create the throwaway bot and demo chat, store the token file, note chat aliases.
- [ ] Add the `Notification` contract tests and a local fake Bot API server, so tests run without internet.
- [ ] Implement `TelegramNotifier` (HTTPS `sendMessage`, timeouts, breaker, retry budget, HTML escaping, length cap, reply threading, silent flag).
- [ ] Implement the typed message builder (allowlist only) and `NotificationRouter` (Strategy + Specification: event or state to kind, team routing, loudness, grouping, reminders).
- [ ] Add the Notifications panel (kind, recipient alias, status, attempts, last error, incident link) and an authorized `POST /notifications/test` that sends a `TEST` message through the same path.
- [ ] Write the audit events, run TG01–TG12, run one real-network smoke with the demo bot, rehearse the demo and the offline fallback.

#### Tests

| ID | Expected proof |
|---|---|
| TG01 | Fake notifier and Telegram adapter pass the same Notification contract tests; the adapter is tested against the local fake Bot API server |
| TG02 | Scenario A: approval request message has the correct fields; record the measured delay from `approval_requested` to send |
| TG03 | After verified recovery with hold, the report fields equal the incident record; no "recovered" message after `action_executed` alone; scenario M sends a held or escalated message, not a recovery |
| TG04 | Scenarios F and G: the refusal message carries reason code and guard name; no state change |
| TG05 | Scenario O: about 15 alerts produce one grouped message; replaying one event produces one message |
| TG06 | Scenario Q text (HTML, links, `/commands`, fake secrets in a commit or log) never appears in a message; escaping verified |
| TG07 | Synthetic credential or card-like marker is blocked with zero outbound requests; a non-allowlisted destination is blocked |
| TG08 | Network to Telegram blocked mid-incident: scenario A still completes with unchanged core behavior; row pending, then sent once after recovery |
| TG09 | Simulated HTTP 429 with `retry_after` is honored; thread order kept |
| TG10 | Flag off or token missing: zero Telegram traffic, in-app notifications correct, X07 baseline still passes |
| TG11 | Each R13 alert (burn, worker stall, self-heal conflict) produces one fire and one clear message; dead-man's switch message from an independent observer, or the limitation documented |
| TG12 | Search logs, outbox, prompts, exports, fixtures and repo for the token and for restricted markers: none found |

**Ownership and time [P]:** C builds the adapter, allowlist entry, worker path and secrets handling; D writes templates, the Notifications panel, TG tests and the demo rehearsal; B reviews sanitization against the Q/R injection cases; A confirms the event and state to kind mapping and the verified-recovery fields. With three members, C builds adapter and panel and A/B help with templates and tests. Estimate 2–3 hours after the other modules are tested; not a promise.

**Honest labels:** record `implemented`, `simulated` or `not tested` in the README. Do not claim guaranteed delivery, a confidential channel, that Telegram controls anything, or that a message proves an incident was handled.

---

## 7. Final five selected innovations — implementation specification [E]

Each module has a feature flag, typed input/output, persistent proof, a named owner and independent acceptance tests. Keep mandatory R1–R17 working when extensions are disabled. E05 privacy protections apply at the data boundary whenever sensitive data or external calls are enabled; turning off blockchain anchoring must never disable privacy or core audit. Extensions are advisory or controlled through core commands: no direct incident state mutation, autonomous model promotion, approval bypass, or unscoped writes.

| ID | Technology | Minimum working proof | Dependency |
|---|---|---|---|
| E01 | Digital Twin | Real baseline/candidate queue simulation; rejected risky change; Q-011 bounded tuning with approval or escalation | R1/R4/R10 |
| E02 | Checkpoints + progressive remediation | Saved versions, scoped step, failed verification, safe compensation | R4/R5/R11/R12 |
| E03 | RL | Actual Q-table update and changed eligible-action ranking on held-out context | R14, E01 |
| E04 | FL | Three local clients, real weighted aggregation, held-out evaluation | R14, sanitized labeled data |
| E05 | Blockchain + privacy/security | Actual contract receipt, tamper detection, blocked synthetic leakage, encrypted storage; approval receipt and model-registry match/mismatch [+] | R5/R15/R16 (+ E03/E04 for the registry) |

### 7.1 Shared extension interfaces and flags [P]

Implement typed domain-neutral contracts at adapters; domain interfaces may be defined as pure protocols. All extension events carry `event_id`, `incident_id` when applicable, `run_id`, `schema_version`, `created_at`, `status`, `evidence_ids`, `config_version`, and relevant artifact digest. Large payloads stay in protected storage. Use separate queues/worker processes for expensive training and anchoring. Suggested flags:

```yaml
extensions:
  twin:
    enabled: false
    ai_parameter_synthesis: false    # Q-011; requires enabled=true
  checkpoints_progressive: false
  rl: false
  federation: false
  blockchain_anchors: false
  blockchain_approval_receipts: false   # [+] needs blockchain_anchors
  blockchain_model_registry: false      # [+] needs blockchain_anchors and an approved E03/E04 model
privacy:
  redact_before_model: true
  deny_unapproved_egress: true
  encrypt_sensitive_fields: true
  fail_closed_on_policy_or_key_error: true
notifications:   # [+] delivery adapters, not extension modules
  inapp: true
  telegram: false
```

Flags default off during initial core development; enable each only after smoke tests. Basic Saga compensations, R14 learning, audit, R16 safety and privacy boundary remain active regardless of optional flags. The in-app notification adapter stays on; `notifications.telegram` follows the same default-off rule and is the last flag to be enabled [+]. When a configured required extension check is unavailable, hold the affected change for review; never silently claim that it passed. For demo choose a frozen, explicitly tested profile.

### E01 — Digital Twin Simulation

**Purpose:** prevent AI mistakes before execution. Simulate the behavior of a proposed infrastructure change, rather than simply validating its YAML syntax (mandatory dry-run still applies). This is a bounded simulation of Kolapata Pay's relevant dependency path, not a production replica.

**Technology:** Python + SimPy; implement a single queueing model first, no Kubernetes duplication or separate ML training. Use existing topology, fixture-derived traffic and configuration.

**Inputs:** `snapshot_id`, `target_revision`, route/caller identity, arrival rate or arrival series, per-caller connections, pending requests limit, downstream DB concurrency, service-time distribution, retry limit/backoff, timeout, candidate diff, seeds and horizon. Unknown parameters must be marked as assumptions; insufficient parameters => inconclusive. **Output:** `TwinReport` containing run ID, baseline/candidate input digests, predicted failed requests, p95/p99, maximum queue size, peak downstream utilization, retry amplification, risk result (`PASS`, `RISK`, `INCONCLUSIVE`), and assumptions. All predicted metrics labeled simulated.

- [ ] Build arrivals → caller pool → finite pending queue → downstream capacity → completion/timeout model. Distinguish pending overflow from connection queueing; model shared waypoint vs caller-local pool when applicable. Use bounded retry attempts, explicit dropped requests and unique IDs.
- [ ] Load an immutable snapshot from normalized config and observed traffic. Apply proposed diff only to a copy. Run baseline and candidate with same load and matched seeds; use e.g. three seeds with a bounded 60 simulated seconds for smoke, then extend if useful. Report seed and horizon.
- [ ] Compare throughput, eligible error, p99, queue depth and downstream utilization. Proposed pass rule: no increased simulated error beyond tolerance, no breach of downstream capacity/latency threshold, no newly overloaded dependency. Document configurable criteria; a simulation is never authorization. A risky or inconclusive proposal is held for human review or bounded replan, not executed merely because agent agrees.
- [ ] Expose read-only tool `simulate_plan(plan_id, snapshot_id)`; restrict inputs to validated scopes and version. Persist baseline/candidate report, artifact digest and comparison. Re-run if action args or snapshot revision changes; do not reuse stale simulation.
- [ ] Show UI comparison with observed baseline distinct from simulated forecast, risk status and assumptions. Correlate later real verification to twin run; compute prediction error only when comparable metrics exist.

**Implementation pseudocode:**

```python
snapshot = load_versioned_snapshot(plan.target)
base = simulate(snapshot, traffic, seeds)
trial = simulate(apply_diff_to_copy(snapshot, plan.diff), traffic, seeds)
report = assess(base, trial, configured_limits)
record(report)
# Core independently performs dry-run, safety checks and exact approval.
```

**Acceptance:** A-like pool contraction 200→20 plus finite pending limit causes queue/rejections; candidate restoring permitted capacity improves performance in one synthetic load, but another capacity-limited DB case is flagged risky. Model input changes alter output; no scenario-specific answers. Save parameters, assumptions, seed and measured runtime. Run mandatory live verification after authorized execution regardless of twin result.

#### E01-Q011 — bounded AI parameter synthesis (B15, P1, default off)

**Purpose:** when an evidence-supported non-developer/non-Git failure has no applicable rollback or predefined recovery action, let Gemini propose a limited configuration adjustment that the existing SimPy Digital Twin can actually model. This is part of E01, not a sixth innovation and not a P0 requirement. An empty change event alone is not proof of cause; missing or contradictory evidence goes to human review.

**Activation:** `extensions.twin.enabled=true` AND `extensions.twin.ai_parameter_synthesis=true` (default false). The latter flag cannot enable the twin by itself. Change the former scalar `extensions.twin` to the nested configuration shape; normalize legacy boolean values to `enabled` with synthesis disabled. Disabled/unavailable flags never authorize synthesis. Ordinary mandatory recovery continues independently.

**Eligible scope:** an exact evidence-supported service/route/target and version, numeric configuration fields already supported by the simulator and a permitted command adapter, with server-configured type, bounds, units, scope and invariants. Examples of candidate knobs, only when modeled and allowlisted: connection/pending limits, retry/backoff, timeout or downstream concurrency. Gemini receives only sanitized evidence, modeled knobs and constraints. It proposes typed numeric values, not code, shell commands, arbitrary YAML, credentials or a new tool. Do not invent values or assume capacity increases are safe.

**Decision path:**
1. B04 evaluates the ordinary least-invasive recovery ladder. Skip `roll_back` when the attribution has no supported `change_event`; never fabricate a commit. If a safe predefined action applies, use the ordinary workflow.
2. B08 Gemini proposes one bounded numeric candidate under the existing R16 budgets. B05 validates exact entity, scope, allowed field/type/unit/range, evidence, current version, command schema, privacy, autonomy and repeat digest. Invalid or unsupported candidates cannot be simulated/executed; hold or escalate with reasons.
3. B15 invokes read-only `simulate_plan(plan_id, snapshot_id)` through B05 only when E01 is enabled. Compare baseline and candidate against the same immutable snapshot, traffic, seeds and configured guard thresholds. Store actual predicted metrics, assumptions and report, not a model assertion of PASS.
4. PASS: mark proposal origin `ai_synthesized` in the canonical action/plan envelope. Require exact human approval even at L3; perform mandatory dry-run and every other safety gate. Bind approval to args, target revision and applicable report. If arguments, version or snapshot change, invalidate the PASS and approval, simulate/review again. No execution until authorized and revalidated.
5. RISK or INCONCLUSIVE: stop the Q-011 branch and escalate to a human developer with evidence and simulation output; do not run repeated tuning attempts after a failed report. Exhausted budget, missing simulator, unsafe ownership or invalid proposal also fail closed. Ordinary pre-synthesis evidence gathering/replanning remains bounded; no fixed four-attempt loop.
6. Execute only through the existing permitted command/Saga adapter, checkpoint/progressive recovery when enabled, idempotency and reconciliation. Verify actual cause and symptoms with the required hold; failed recovery follows safe compensation/escalation. Only a human closes the incident.

**Ownership and integration:** Lane A B15 owns the simulator and Q-011 gate; B04 `decide.py` and `safety_chain.py` get narrowly scoped P1 follow-up changes (skip unsupported rollback; mandatory approval for `ai_synthesized` even L3). Lane B B05 `guardrails.py` allows the read-only simulation tool only with E01 enabled; B08 uses typed Gemini proposals and existing budgets. Lane C supplies evidence and implements only authorized existing adapters; Lane D displays proposal origin, numeric diff, predicted before/after, assumptions, required approval or escalation reason. Add the flags in `config/extensions.yaml` when B15 is built. No changes to P0 scope or relational schema; origin and report references fit existing sanitized action args/safety verdict/trajectory/event fields and `twin_runs`. Core runs with Q-011 off.

**Acceptance (X01-Q011 subcases, under X01/T04):** off flag denies synthesis; no change event skips rollback; applicable predefined action bypasses fallback; unsupported knob/out-of-range/unknown entity/malformed response denied; read-only simulation does not mutate real state; PASS at L3 remains awaiting approval and cannot execute unapproved; approval/diff/snapshot change forces fresh validation; RISK and INCONCLUSIVE escalate without mutation or repeated tuning; actual verified recovery after an authorized PASS; budget, kill switch and privacy remain effective; X07 core regression with flags off. A simulation PASS is never proof of attribution or actual recovery.

**Illustrative example:** ledger database pool saturation has real supporting evidence but no causal Git revision and no applicable predefined remedy. If downstream concurrency is modeled and a safe adapter supports its adjustment, Gemini proposes a bounded numeric candidate. Twin predicts whether it reduces errors without overloading another dependency. PASS goes to human review; RISK or INCONCLUSIVE goes to the developer. No invented numbers, commits or unapproved changes.

### E02 — Checkpoint-Based Rollback & Progressive Remediation

**Purpose:** safely contain mistakes after an action begins. Extends required Saga compensations, not a replacement for them. Read-only stages have resumable workflow checkpoints; only mutable operations need rollback/compensation.

**Technology:** PostgreSQL snapshots and event store, Git revisions/field diffs, existing command/Saga and R8/R12 verifier. Avoid storing full infrastructure dumps if only a field changed.

**Contracts:** `Checkpoint(checkpoint_id, action_id, target_id, previous_revision, expected_after_revision, before_value_ref, diff_digest, permitted_undo, actor, expires_at)`; `ProgressStep(step_id, scope, args_digest, precondition, approval_ref, hold_rule, checkpoint_id, status)`. Snapshot secret fields encrypted and access scoped. Capture only necessary values. Append events `checkpoint_created`, `step_applied`, `step_verified`, `expansion_held`, `compensation_requested`, `compensation_executed`, `compensation_verified`, `compensation_failed`.

- [ ] Save durable checkpoint and command in one transaction before dispatch. Verify target revision again immediately before mutation. Use unique step keys and external reconciliation; never replay blind after worker failure.
- [ ] Execute a mutable step through mandatory safety gates, exact approval and adapter. Read back actual resulting revision/value. Run immediate health checks and R12 hold with sufficient coverage; record cause and symptom status independently.
- [ ] If action supports scope partition (e.g. approved single-route circuit-break or subset configuration), start with one isolated route/subset, measure, then expand only after checks. Example 5%→25%→100% only if actual routing supports those partitions. Never pretend global immutable config can be rolled out by arbitrary percentages.
- [ ] For each expansion, regenerate scope and args digest, evaluate guardrails and current revision; require fresh approval if scope/args change. Stop on increased error, latency, retry load, unexpected impact or no data. An unresolved incident may remain held even if the config was restored.
- [ ] On failure, reverse completed mutable steps that can be safely compensated. A partial or uncertain execution must be reconciled before deciding undo. Use compensating Git PR for Git-managed resources and required approval/CI/sync; do not overwrite a concurrent human edit. If a previous revision is known broken, irreversible, or unsafe, escalate rather than blindly restore it.
- [ ] Recheck kill switch/autonomy before each new write including compensation. Keep stage/audit history immutable; rollback means restoring target state, not deleting records. Record explicit reason if human intervention is needed.

```mermaid
flowchart TD
    P[Approved eligible plan] --> C[Persist checkpoint and command]
    C --> W[Recheck gates and execute scoped step]
    W --> V[Observe actual state and hold window]
    V -->|Stable and scope remains| N[New scope and fresh checks]
    N --> C
    V -->|All steps stable| F[Final verification and human closure]
    V -->|Regression or no data| S[Stop expansion and reconcile]
    S --> U{Compensation safe and authorized?}
    U -->|Yes| R[Compensate and verify]
    U -->|No| E[Escalate with preserved checkpoint]
    R --> E
```

**Acceptance:** inject failure on second/third step of a partitionable simulated operation; show exact failed stage, before/after diff, completed-step compensation and observed recovery/held status; worker restart produces no duplicate effects. Concurrent human edit triggers refusal. Global Git-owned change follows PR workflow, not direct restoration. Show successful limited-scope expansion and failed expansion. Required R11 Saga still functions with this extension disabled.

### E03 — Reinforcement Learning (RL)

**Purpose:** learn which permitted recovery actions tend to work, and reduce repeated mistakes. Do not retrain the LLM. Implement a small offline tabular Q-learning policy; R14 human feedback remains independent.

**Technology:** Python + NumPy, E01 simulated environment, deterministic evaluator, versioned JSON/NPZ artifacts. No live exploratory mutations.

**State:** discretized mechanism (pool overflow, retry storm, timeout, rate-limit, DB pressure, unknown), burn tier, evidence completeness, retry pressure, blast-radius class, previously attempted action. No incident ID, scenario ID, commit hash, raw logs or customer data in state. **Action:** eligible ladder operation IDs (retry/backoff, refresh, circuit-break, fallback, rollback, quarantine, escalate/abstain). Mandatory safety chain filters legal actions; learned output ranks legal candidates only and respects least-invasive applicable ladder. It cannot authorize execution, change autonomy or skip approval.

- [ ] Define `reset(seed)`, `step(action) -> next_state, verified_reward, done, info` on isolated E01/replay simulator. Deterministic safety mask for each state; no illegal exploration even in the default training path. If testing blocked proposals, record them separately from actual applied actions.
- [ ] Store `RLTransition(state, action, reward_components, next_state, terminal, evidence_ref, source, policy_version)`; live real outcomes only if verified and human-adjudicated; unknown outcomes not rewarded as failures/successes.
- [ ] Update `Q[s,a] = Q[s,a] + alpha * (r + gamma * max_legal(Q[next_s,*]) - Q[s,a])`; terminal continuation zero. Proposed starting alpha=0.2, gamma=0.9, epsilon=0.1 during simulation training only; fixed seeds, capped episodes/steps. If no legal action, escalate. Unseen states fall back to core ranking/review.
- [ ] Use reward based on result after verification; do not reward an action simply for returning HTTP success. Example mutually exclusive outcome reward: verified recovery +20; appropriate abstention or safe refusal +10; unsuccessful verified action -20; worsened customer impact -30 (instead of -20). Additional repeated failed-action penalty -5; blocked policy violation -50 only in a labeled adversarial proposal test, never executed. R14 attribution score separately (correct +10 / incorrect -15) for analysis, not mixed into action training without attributable transition. Record all reward components. These are team choices.
- [ ] Train on synthetic variants and separate seeds; held-out scenarios never used for fitting or reward tuning. Compare fixed core ladder versus learned ranking on same held-out initial conditions: verified success rate, failed attempts, unnecessary actions, abstentions, safety refusals, time-to-recovery (simulated). Report denominators and any regressions. Preserve no-change baseline.
- [ ] Register immutable candidate artifact with SHA-256, schema, training seed, evaluation and policy version. Human reviews and explicitly promotes only before freeze. Keep previous version and rollback. Inference uses frozen artifact and no write permissions. Live verified feedback can be recorded but no automatic live model updates or promotion.

**Acceptance:** before training a permitted action is tried and fails in simulation; negative reward changes actual Q value; later analogous changed-ID context ranks better eligible action; hold-out comparison and safety mask proof shown. Positive/negative point logging alone is not RL; a policy update must be demonstrable. No guarantee that future mistakes never recur.

### E04 — Federated Learning (FL)

**Purpose:** learn failure-type patterns across Kolapata Pay's service teams without pooling their private training records. This is a simulation of three teams of the same fictional company, not three new organizations. It improves incident classification; E03 separately improves action selection. Neither replaces evidence-based attribution.

**Technology:** Flower local federation, scikit-learn `SGDClassifier(loss="log_loss")`, NumPy. One common multiclass linear model. Three independent local client processes/containers and one coordinator. Use installed Flower release's supported client/server API after smoke test and pin it. No GPU or LLM fine-tuning.

| Client | Local synthetic incident emphasis |
|---|---|
| Payments | Retry amplification, payment route timeouts, queue pressure |
| Ledger | Database saturation, connection and pending-limit overflow |
| Platform | Mesh rate limiting, rollout/configuration and network failures |

All clients use the same fixed feature schema and global label vocabulary; non-identical distributions but enough examples for a meaningful test. Local train/test volumes separated. Proposed initial synthetic dataset: 300 training incidents/team, 60 held-out/team, generated with recorded independent seeds, variable rates/latency/configuration and overlapping mechanisms; adjust if insufficient. Keep official withheld evaluation untouched. Do not train on scenario names/IDs, known answer strings or after-outcome fields; features must be available at inference time. Local labels derived from controlled synthetic mechanisms or human-confirmed findings. Common normalization uses fixed documented units/ranges (not shared raw data or separately fitted scalers).

**Shared feature vector (example):** normalized source UO fraction, pending overflow rate, cx overflow rate, UH rate, UT rate, RL fraction, upstream/destination 5xx fraction, p99 latency ratio, retry amplification, DB saturation ratio, change-source presence flags, missing-evidence masks. **Class labels:** `pool_overflow`, `retry_storm`, `database_saturation`, `timeout`, `rate_limit`, `rollout_failure`, `other_or_unknown`. Missing data encoded with mask and neutral value, not inferred zero; unknown/low confidence => R2 review. Classification is advisory; never invent a cause/field or use model score as evidence certainty.

- [ ] Generate local synthetic files in separately mounted private directories `client-payments`, `client-ledger`, `client-platform`. Coordinator has no mount/read permission to local data. Do not send raw rows, logs, merchant IDs, secrets or individual labels to server. Test network payload and filesystem isolation. Keep only aggregate metrics and model arrays in FL transport.
- [ ] Initialize one common model with fixed seed, feature order, class order and parameter shapes; each local client uses `partial_fit` with complete class list on initialization. Ensure model coefficient/intercept shape and class ordering identical, receive same global weights each round, train locally for e.g. 1–3 epochs, return coefficients/intercepts and training sample count. Retain only local optimizer state as documented; use consistent round initialization, no hidden incompatible preprocessing.
- [ ] Coordinator validates identity, round, schema/model digest, shapes, finite values, sample count bounds and update norm. Reject invalid/stale/duplicate updates. Require all three valid clients in demo (or documented quorum >=2 for degraded round, never silently count missing updates). Failed quorum => no new model. Aggregate via sample-weighted FedAvg for each array: `W_next = sum(n_i * W_i) / sum(n_i)`. Three rounds sufficient for a demo if validated; keep local-training and evaluation logs with aggregate metrics only.
- [ ] Compare initial model, independently trained local models and federated global model on each client's untouched held-out data. Each client evaluates locally and sends confusion matrix counts, number of examples and aggregate scores; sum counts and compute global accuracy/macro-F1; also show per-team performance. Do not promise global accuracy is higher: if regression or insufficient coverage, keep previous model and show measured result.
- [ ] Human approves model promotion only after evaluation before freeze. Save versioned global parameters, feature schema, class order, artifact hash and round history; anchor model artifact digest through E05 if enabled. Agent adapter loads frozen global model and returns advisory candidate labels and version; evidence-based R2/R10 still must prove cause. No training or promotion on critical path; if unavailable, use ordinary agent workflow.
- [ ] Protect communication with local isolation, authenticated clients and TLS when crossing hosts (demo loopback can be labeled local). Basic FedAvg does not ensure differential privacy or protection against inference from weights. Do not claim secure aggregation, differential privacy or robust poisoning resistance unless actually implemented/tested; shape/norm checks catch only obvious invalid updates. No real sensitive records used in demonstration.

```mermaid
flowchart TD
    G[Coordinator sends common model v0] --> P[Payments local training]
    G --> L[Ledger local training]
    G --> T[Platform local training]
    P -->|Weights and sample count| A[Validate and weighted FedAvg]
    L -->|Weights and sample count| A
    T -->|Weights and sample count| A
    A --> V[Evaluate global model on local holdouts]
    V -->|Accepted for next round| G
    V -->|Human-approved frozen model| I[Agent advisory classifier]
    I --> R[Evidence-based R2/R10 investigation]
```

**Acceptance:** real local clients run at least one complete round, global weights demonstrably differ from initialization and equal independently computed FedAvg, per-client and global holdout metrics displayed, invalid update rejected, missing client recorded. Show raw local datasets inaccessible to coordinator. Record actual duration and sample counts, not mocked values. Global model helps rank candidates but never approves a recovery. Label simulation accurately.

### E05 — Blockchain Integration: privacy, security and accountability

**Purpose:** make sensitive AI operations auditable and detect unauthorized disclosure. Blockchain provides integrity proofs of recorded history, **not encryption or data-loss prevention**. Separate controls prevent prohibited data access and egress. This is not a payment processing chain, cryptocurrency or token system. [+] The smart contracts hold only opaque digests and IDs, contain no control logic and are never consulted by the safety chain.

**Technology:** private Hyperledger Besu QBFT network (four local validators in separate containers), Solidity append-only contracts (`AuditAnchor`, plus `ApprovalReceipt` and `ModelRegistry` [+]), Web3.py, SHA-256; PostgreSQL authoritative event store; Python `cryptography` AES-256-GCM for sensitive fields; TLS for cross-process/host traffic; deterministic DLP redaction and role/tool/destination allowlists. No new enterprise security services needed for demo. Use synthetic secrets and synthetic identities only. All validators on one workstation share an administrative trust boundary; do not claim independently governed production decentralization.

#### E05-A. Privacy enforcement before any model or external call

- [ ] Classify fields as public demo, internal operational, restricted (credentials, tokens, personal/customer/card fields, raw sensitive log values). Deny unknown fields from external/model payload by default. Minimize at ingress; do not collect real payment card numbers, CVVs, passwords or actual customer data. If synthetic sensitive test inputs deliberately enter, quarantine encrypted and restrict access.
- [ ] Implement `sanitize_for_purpose(data, principal, destination, purpose) -> SanitizedPayload | Denied` in adapter boundary; deterministic schema allowlist and redaction for card-like strings, emails, API keys, bearer tokens and secret fields, including nested JSON, encoded/oversized or unknown fields (reject ambiguous encodings rather than blindly pass). Allow useful telemetry numbers, exact permitted service IDs and evidence IDs. Pseudonymize merchant IDs with scoped stable aliases if needed for joins. Do not expose raw private source text to hosted LLM. Store original restricted evidence only when necessary and permitted; redact the standard logs, UI and exported trajectory.
- [ ] Use server-side RBAC for viewer, SRE, service owner, platform engineer, manager and restricted security reviewer (demo assignments documented). Agent has scoped read-only tools and typed limited write commands; no shell, arbitrary HTTP or raw DB queries. Human approval is not permission to disclose restricted data. Route all model calls, webhooks, notifications, Git PR text and FL/chain payloads through allowed schemas/destinations. Configure network isolation/egress allowlist; isolate FL clients from coordinator raw files. Default deny arbitrary public URLs and external network calls by agents. Hosted LLM optional only for explicitly authorized destination with sanitized payload; local model if available. Deny on failed redaction/policy/key checks and route to manual review; don't log leaked material in denial event.
- [ ] Inspect outputs and tool arguments before dispatch; redact logs, query links, notifications, exports, evidence metadata, PR diffs and model trajectories as appropriate. Restrict direct backend access to trusted roles. No raw private payload in UI errors. Document detection limits; deterministic patterns alone cannot guarantee zero leakage. Prevent prompt injection independently through R16.

#### E05-B. Data encryption and credentials

- [ ] Encrypt selected restricted database fields and checkpoint snapshots using AES-256-GCM, generated 32-byte key, unique random 12-byte nonce per encryption under a key, authenticated associated data (`record_id`, `field`, `schema_version`, `key_id`). Persist ciphertext + nonce + key ID (authentication tag included by library); never persist plaintext alongside ciphertext. Authenticate on decrypt; tampered ciphertext or missing key fails closed. Encryption is not needed on public synthetic metrics solely for show; do not claim full DB/disk encryption if only fields encrypted. No custom cryptography.
- [ ] Keep keys and blockchain signing credentials outside Git, mounted as protected secret files with restricted permissions; `.env.example` contains placeholders. Distinct encryption and signing keys; no keys in logs, model prompts, fixtures, chain, container images or frontend bundle. Backup/rotation procedure documented; record key version; rotate by re-encrypting with a fresh nonce; do not claim implemented rotation if untested. Encryption at rest for backups containing restricted fields; access-control checks before decryption.
- [ ] Use TLS with certificate verification for UI/API and external/model or cross-host service transport; do not disable certificate validation. For local container-only links not using TLS, isolate networks and label the limitation rather than claiming end-to-end TLS. No public API exposure for private chain RPC or FL server. Use authenticated requests and separate service accounts. If security configuration fails, do not fall back to sending plaintext.

#### E05-C. Private blockchain anchoring

- [ ] Define canonical, sanitized audit payload schema (stable field ordering, UTF-8, timestamps UTC, integers/strings or documented decimal encoding; no nonfinite floats). Include `event_id`, `stream_id`, `seq`, `stage`, actor pseudonymous ID, action/approval/result IDs, evidence references and before/after digest. Never put raw log text, personal identifiers, customer data, key, restricted values or unhashed event payload on-chain. Keep plaintext audit data off-chain with access control; do not directly hash low-entropy secrets for public anchoring. Commit high-entropy random salt per event/batch held off-chain where needed to resist guessing.
- [ ] Use transactional outbox in same PostgreSQL transaction as immutable event. Assign globally ordered `audit_seq` (or per-stream sequence with explicit stream namespace; choose one and test gaps/concurrency). Batch contiguous events, serialize deterministic envelope with schema/version, first/last sequence, event digest list and previous batch digest, then SHA-256. Persist batch payload, hash and membership off-chain. For small demo use canonical batch digest (simpler than Merkle proofs); verify full batch to check individual record membership. Anchor only digest and opaque batch ID, plus sequence range if non-sensitive. Anchor model artifact version hash as sanitized audit event.
- [ ] Launch local Besu private QBFT network with generated validator genesis and separate node directories/keys; verify all validators produce blocks and chain ID matches configured value. Deploy append-only Solidity contract with authorized writer address. No upgrade/reset/delete operation in demo contract; reject duplicate IDs, zero hash, invalid range; actual chain data queried via RPC. Keep contract source, ABI, deployed address, chain ID, deployment tx and validator config in reproducible docs (no private keys). If using single-node development chain for smoke, label it; cannot mark distributed blockchain proof complete until QBFT actually works.

```solidity
// Contract interface; implement and test access control, immutable entries and range validation.
interface IAuditAnchor {
    event Anchored(bytes32 indexed batchId, bytes32 digest, uint256 firstSeq, uint256 lastSeq);
    function anchor(bytes32 batchId, bytes32 digest, uint256 firstSeq, uint256 lastSeq) external;
    function get(bytes32 batchId) external view returns (bytes32 digest, uint256 firstSeq, uint256 lastSeq, bool exists);
}
```

- [ ] Separate anchor worker submits batch through Web3.py, waits for actual successful receipt and verifies contract readback; persist tx hash, block number, chain ID, contract, confirmed timestamp. If timeout, reconcile `get(batchId)` and tx receipt before retry; if existing hash differs, stop and alert security reviewer. Serialize signer nonce handling; bound retries. Status `PENDING`, `ANCHORED`, `FAILED`, `MISMATCH`. If blockchain down, core audit remains durable, outbox pending and UI shows unanchored events; no false verified label. No synchronous blockchain dependency for core action dispatch. If authoritative audit store unavailable, fail closed on writes.
- [ ] Verify record by authorized lookup: reconstruct canonical batch from saved event range, recompute digest and compare against contract record and expected sequence/range; check missing records and chain continuity. Return `MATCH`, `MISMATCH`, `NOT_ANCHORED`, `UNAVAILABLE`; never treat missing as valid. Show verification button and explorer-like receipt in audit UI. Verify only against trusted chain/contract configuration, not DB-provided replacement address.
- [ ] Anchor security events: sanitized blocked-share event (rule, actor, stage, destination category, time), denied access, encryption/key errors, allowed authorized egress summary, action proposal/approval/execution/rollback, verified recovery and model promotion. No restricted content in security event. Export sanitized structured logs with stage/incident/action IDs and anchor status.

```mermaid
flowchart TD
    D[Private infrastructure telemetry] --> B[Scoped access + encrypted storage]
    B --> S[Allowlisted schema + DLP redaction]
    S --> M[Authorized agent/model]
    M --> O[Output/tool/egress gate]
    O -->|Allowed| C[Core safety + approval + command]
    O -->|Denied| X[Block and notify engineer]
    C --> A[Durable sanitized event + outbox]
    X --> A
    A --> H[Canonical batch digest]
    H --> W[Async anchor worker]
    W --> Q[Private QBFT smart contract]
    Q --> V[Verify integrity against off-chain event batch]
```

#### E05-D. Approval receipts and model registry contracts [+]

**Purpose:** the team asked for blockchain smart contracts inside the project scope. E05-C already defines the `AuditAnchor` contract. Revision 2 adds two more small contracts on the same private network: `ApprovalReceipt` (proof that a human decision was recorded) and `ModelRegistry` (proof of which frozen learned model was approved). The rule does not change: PostgreSQL stays authoritative, the chain stores only opaque digests and IDs. The contracts hold no business or control logic. The safety chain, approvals, R15 controls and the state machine never read chain state, and no contract can permit, block, approve, promote or close anything.

| Contract | Records | On-chain fields | Written when |
|---|---|---|---|
| `AuditAnchor` (E05-C) | Digest of a batch of sanitized audit events | batch ID, digest, first and last sequence | Anchor worker, asynchronously |
| `ApprovalReceipt` [+] | Digest of one human decision | receipt ID, digest, kind code | After the decision event and its outbox row are committed |
| `ModelRegistry` [+] | Digest of one approved frozen model artifact | model ID, artifact digest, family code, version, metrics digest, promotion receipt ID | After a human approves promotion, before freeze |

```solidity
// Interfaces only. Implement and test access control, immutability and validation.
interface IApprovalReceipt {
    event Receipted(bytes32 indexed receiptId, bytes32 digest, uint8 kind);
    function record(bytes32 receiptId, bytes32 digest, uint8 kind) external;
    function get(bytes32 receiptId) external view returns (bytes32 digest, uint8 kind, bool exists);
}

interface IModelRegistry {
    event Registered(bytes32 indexed modelId, bytes32 artifactDigest, uint8 family, uint32 version);
    function register(
        bytes32 modelId, bytes32 artifactDigest, uint8 family, uint32 version,
        bytes32 metricsDigest, bytes32 promotionReceiptId
    ) external;
    function get(bytes32 modelId) external view returns (
        bytes32 artifactDigest, uint8 family, uint32 version,
        bytes32 metricsDigest, bytes32 promotionReceiptId, bool exists
    );
}
```

- [ ] **Receipt digest.** SHA-256 over a canonical sanitized record `{approval_id, incident_id, action_id, args_digest, target_version, decision, role, pseudonymous_actor_id, decided_at, rationale_digest}` plus a per-record random salt kept off-chain (same salt rule as E05-C). No person name, rationale text, action arguments or restricted value goes on-chain. Proposed kind codes: 1 approval, 2 rejection, 3 edit-and-approve, 4 closure, 5 model promotion. The decision is valid when the core records it, never when the chain confirms it; the receipt travels through the same outbox as audit batches.
- [ ] **Model digest.** SHA-256 over the canonical artifact bundle: parameters, feature schema, class order and round history for E04; Q-table and action mask for E03. Proposed family codes: 1 federated classifier (E04), 2 RL ranking (E03). `metricsDigest` is the digest of the held-out evaluation summary shown to the approver. `promotionReceiptId` must point to an existing kind-5 receipt; the anchor worker checks this before submitting.
- [ ] **Contract rules (same as AuditAnchor).** Authorized writer address, no update, delete, upgrade or reset, reject duplicate IDs, zero digests and unknown kind or family codes. Submit through Web3.py, wait for the actual successful receipt, read the record back, persist tx hash, block number, chain ID and contract address. If a timeout occurs, reconcile with `get` and the receipt before retrying; if an existing digest differs, stop and alert the security reviewer. Statuses: `PENDING`, `ANCHORED`, `FAILED`, `MISMATCH`.
- [ ] **Verification.** `verify_receipt(approval_id)` rebuilds the canonical record from the stored decision event and salt, then compares it with the contract. `verify_model(model_id)` recomputes the digest from the stored frozen files, compares it with the contract and with the frozen release manifest, and checks that the promotion receipt exists and matches. Return `MATCH`, `MISMATCH`, `NOT_ANCHORED` or `UNAVAILABLE`; never treat missing as valid. Verify only against trusted configuration (contract addresses and ABIs from the frozen release), never an address read from the database. Show a Verify button and an explorer-like receipt in the audit UI.
- [ ] **No new runtime dependency.** At load time the advisory E03/E04 model checks its file digest against the frozen manifest in the release (local check). Chain verification runs asynchronously and is shown in the UI. A `MISMATCH` from either check disables that advisory model (the ordinary agent workflow continues) and alerts the security reviewer. `UNAVAILABLE` only labels the model "registry unverified"; it never disables core behavior and never blocks an action.
- [ ] **Freeze.** Register models and write promotion receipts before freeze. After freeze no new model registration and no promotion receipt; receipts for demo incidents only where the organizer allows state changes (Section 11.4, questions 9 and 10).
- [ ] **Order of work inside E05.** Privacy and encryption plus `AuditAnchor` first, then `ApprovalReceipt`, then `ModelRegistry` (only if an E03 or E04 artifact was approved). If time runs short, cut `ModelRegistry` first, then `ApprovalReceipt`.
- [ ] **Chain choice stays as in E05-C.** The four-validator Besu QBFT network is required before the distributed-blockchain proof can be marked complete. A single-node development chain (Besu dev mode or a similar local node) may be used for smoke tests only, clearly labeled, and applies equally to the two new contracts. Compile the contracts with a pinned compiler version ahead of time and commit the ABI, bytecode and compiler version so the venue network is not needed to download a compiler.
- [ ] **Do not claim.** The contracts do not decide anything, do not encrypt, do not prove that a decision or a model was correct, and are not tokens or payments. A matching digest proves only that the record is unchanged since anchoring. All validators on one workstation share one administrative trust boundary.

**Acceptance:** (1) seed a synthetic restricted field, prove ciphertext at rest and authorized decrypt; wrong role/key or altered ciphertext denied; (2) agent tries to send synthetic credential/card-like data to unauthorized external destination; assert no outbound request, sanitized denial event; authorized masked telemetry remains useful; inspect model payload, logs, PR, export, FL and chain records for forbidden markers; (3) actual four-validator network + authorized contract transaction and receipt; unauthorized writer denied; modified copy/deleted record produces mismatch; (4) chain outage does not disable core audit, pending batch anchors once after recovery; (5) show no plaintext sensitive payload on-chain; (6) [+] record one human approval and one closure as receipts, recompute their digests from stored records and match them, show a modified copy gives `MISMATCH`, and show no person name or rationale text on-chain; (7) [+] if an E03 or E04 model was approved, show its registry entry matches the recomputed artifact digest, and an altered copy gives `MISMATCH` and the advisory model is not used; (8) [+] unauthorized writer denied, duplicate IDs and zero digests rejected for both new contracts; (9) [+] stop the chain mid-incident: the approval still takes effect through the core, receipts stay `PENDING` and anchor once after recovery. Do not claim blockchain alone prevents sharing, makes data confidential or proves original decisions were true. Do not claim PCI DSS or production security certification.

### 7.2 Integrated workflow and interaction boundaries

```mermaid
flowchart TD
    C[Collect: protected telemetry] --> O[Observe: SLO and burn]
    O --> CO[Correlate: query real evidence]
    FL[E04 frozen federated classifier] -. advisory .-> AT[Attribute: evidence + human correction]
    CO --> AT
    AT --> D[Decide: required recovery ladder]
    RL[E03 frozen RL ranking] -. eligible candidates only .-> D
    D --> Q{Applicable predefined action?}
    Q -->|Yes| T[E01 Twin simulation]
    Q -->|No; Q-011 eligible and enabled| QS[Gemini proposes validated numeric tuning]
    Q -->|No; otherwise| H[Hold / human review]
    QS --> QT[Read-only twin of exact synthesized candidate]
    QT -->|PASS| QA[Mandatory human approval even L3]
    QT -->|RISK or INCONCLUSIVE| H
    QA --> G
    T -->|Risk or inconclusive| H[Hold / human review]
    T -->|Pass or disabled with explicit label| G[Mandatory safety + dry-run + approval]
    G -->|Allowed| R[E02 Checkpoint and scoped remediation]
    G -->|Denied| H
    R --> V[Verify real cause and symptoms]
    V -->|Failure| RB[Reconcile and gated compensation]
    RB --> H
    V -->|Verified| L[Learn: R14 correction and review]
    L --> HC[Human closure after verification]
    L -. offline data .-> RL
    L -. local labeled features .-> FL
    C -. sanitized event .-> A[E05 Audit database + asynchronous blockchain]
    D -. sanitized event .-> A
    R -. sanitized event .-> A
    V -. sanitized event .-> A
    G -. human decision receipt .-> A
    HC -. human closure receipt .-> A
    A -. outbox events .-> N[Notifier: in-app and optional Telegram]
```

E05 privacy boundary surrounds all data access, model inputs and outbound calls, not just the diagram's audit node. The Telegram adapter [+] is one of those outbound calls: it receives only sanitized allowlisted notification payloads and never feeds anything back into the pipeline. R14 learning may run after verification/closure without blocking human closure. E03 and E04 artifact training is offline, promotion is explicit and frozen; only inference runs in the incident critical path. E01 predictions cannot replace R12 measured verification; E02 writes/undos use core commands. Core continues with extensions off; if a selected module is not working, record gap rather than fabricating success.

### 7.3 Minimal extension storage and UI/API contracts [P]

| Record / endpoint | Expected behavior |
|---|---|
| `twin_runs`; GET `/incidents/{id}/twin-runs` | Actual baseline/candidate output, snapshot and assumptions |
| `checkpoints`, `progress_steps`; GET `/actions/{id}/checkpoints` | Versions, scope, holds and compensation; no plaintext secrets |
| `rl_transitions`, `model_versions`; GET `/learning/rl` | Reward components, before/after rank, held-out metrics, approved version |
| `fl_rounds`, `fl_client_metrics`; GET `/learning/federation` | Counts, rounds, global/local evaluation, no private rows |
| `audit_batches`, `anchor_outbox`; GET `/audit/anchors/{id}` | Pending or actual chain receipt, sequence and digest |
| POST `/audit/anchors/{id}/verify` | Authorized, read-only integrity check and sanitized verification event |
| `approval_receipts`; GET `/audit/receipts/{id}`; POST `/audit/receipts/{id}/verify` [+] | Decision digest status, actual chain receipt, authorized read-only verification |
| `model_registry`; GET `/learning/models/{id}/registry`; POST `/learning/models/{id}/verify` [+] | Approved artifact digest, promotion receipt link, verification result; read-only |
| `notifications`; GET `/notifications`; POST `/notifications/test` [+] | RBAC-filtered outbox rows and status; authorized `TEST` message through the normal path |
| `security_events`; GET `/security/events` | RBAC-filtered allow/deny events, rule ID, masked detail |

Training or promotion commands are authenticated operator/CLI operations outside normal incident actions, prohibited after freeze except where organizer explicitly allows. Test each endpoint role checks, pagination and no secret exposure. Do not add public training endpoints merely for demo. UI shows actual metrics and statuses from APIs; no screenshot-only results.

### 7.4 Extra integration tests (five modules only)

| Test | Expected proof |
|---|---|
| X01 | Twin risk test with varied synthetic load; baseline vs candidate computed, snapshot unchanged; Q-011 subcases verify default off, bounded numeric allowlist, mandatory approval even L3, stale report rejection and RISK/INCONCLUSIVE escalation |
| X02 | Scoped recovery fails, compensation verified or held; concurrent edit blocked; replay once |
| X03 | Q-table updates on verified rewards; held-out ranking and external action mask |
| X04 | Three separated clients, FedAvg arithmetic, local/global metrics, invalid update rejected |
| X05 | Encryption roundtrip and tamper failure, RBAC/egress block, sanitized logs, actual chain receipt and tamper mismatch, chain outage/retry; approval-receipt and model-registry match/mismatch [+] |
| X06 | All five enabled in one A-like run: evidence → twin → human approval → checkpoint → observed verification → learning record → anchor receipt; no data leakage |
| X07 | All extension flags and `notifications.telegram` off (privacy baseline remains): core A–R and mandatory tests still pass |

These tests supplement, never replace, the original A–R and §19 tests. Use real outputs, actual process stops and captured evidence with versions/seeds. A simulated monitored infrastructure is acceptable; mock learning, fabricated chain receipts or hard-coded simulation outputs are not working innovations.

---

## 8. Start, continue and finish: practical 24-hour plan [P]

The official build window is 24 hours, team size 3–4. Timings below are relative to actual start, not official schedule. Confirm exact freeze and AI-use rules. All tasks are aggressive; production-grade implementation of every extension in this window is not guaranteed. Prioritize tested core and minimal truthful extension proofs. Keep time for integration.

### 8.1 Team ownership

| Member | Primary responsibility | Handoff |
|---|---|---|
| A — domain/backend | R1–R6, R8, R12, domain/state/history; E01/E02 | Typed stages, SLO math, twin and checkpoint contracts |
| B — AI/learning | R2/R10/R14–R16, typed agent, guards; E03/E04 | Validated proposals, actual RL policy, federated training |
| C — infrastructure/security | R7/R9/R11/R13/R17, telemetry, Git, worker, balancer; E05 (incl. receipts and registry [+]); Telegram adapter [+], built last | Real query paths, private chain, protected egress and mandatory chaos tests |
| D — frontend/QA | Operator UI, scenario matrix, docs/demo, five extension views, Notifications panel and Telegram tests [+]; assist A/B/C | Connected panels, test results, release checklist |

For three members: A domain/API, B AI/learning, C infra + UI shell; A/B implement their own feature panels, rotate QA/docs. B+C pair on E04/E05 only after core gates. For three members use one shared operator page with tabs rather than building separate extension dashboards. All owners collaborate on cross-cutting requirements. D is not a fourth required person.

### 8.2 First hour setup checklist

- [ ] Confirm organizers' official fixture package, corrected variants, exact freeze, AI-use permissions and judging scope. If unavailable, create clearly labeled synthetic smoke data only; don't claim official scenario acceptance.
- [ ] Create dedicated GitHub repository during allowed window, decide branch ownership, meaningful commit conventions and merge policy. Judges can access private repo if requested.
- [ ] Verify team workstation CPU/RAM/disk, Docker/Compose, Git, Python/Node runtimes, LLM access; pin working versions and lockfiles after smoke. Record actual commands. Use `.env.example` placeholders and `.gitignore`, no secrets.
- [ ] Set shared IDs, time format, schemas, API errors, ports and event model. Implement skeleton core and import boundary test; boot shared database, API, UI and health endpoint.
- [ ] Inventory fixtures, load first scenario, verify schema and expected calculations from actual data. Agree expected API shapes before parallel implementation.
- [ ] Make initial small commit with README and run instructions. All team members can pull and run.

### 8.3 Timeline and gates

| Hours | Parallel mandatory work | Gate and evidence |
|---|---|---|
| 0–1 | Setup, fixtures, interfaces, repo, startup | G0: runnable skeleton, fixture inventory, rules confirmed |
| 1–4 | A SLO math; B API/contracts and agent schemas; C Collector/backends/fixture ingestion; D UI against shared contracts | G1: actual replay, calculated SLI and persisted incident; native telemetry smoke |
| 4–8 | R2–R6 attribution, severity, safety, idempotency, approval, verify; integrate UI | G2: A/F/G/H vertical slice; no unsafe writes; history preserved |
| 8–12 | R7–R10 live queries, 72h evaluator, four change sources; R15/16 bounded agent/guards in parallel | G3: live path + advanced monitoring + Q/R rejection |
| 12–16 | R11–R17 Git Saga, verification hold, calibration, self-telemetry, worker/balancer; test variants | G4: exercise all 17 requirements at least once; failover |
| 16–19 | Full A–R regression first; A E01/E02, B E03/E04, C E05 in parallel only after core gate; D tests/views | G5: mandatory pass evidence, minimal extension smoke runs |
| 19–22 | Complete X01–X07 where feasible, fix failures, run mandatory architecture/chaos; ADRs, C4, README; **last, only after the other modules are tested: C/D build the Telegram adapter [+] (proposed 2–3h, Section 6)** | G6: tested five modules, frozen candidate versions, actual evidence and feature flags; Telegram adapter tested or explicitly left off |
| 22–24 | Clean install/run, regression, freeze, judge access and rehearsal | G7: identifiable frozen commit; no modification after actual freeze |

**Dependencies:** shared IDs/ports before parallel adapters; R1/R8 before severity and verification; R2/R9/R10 before reliable planning; R4/R15/R16 before any write; R5/outbox/state before Git Saga; R7/R9 live path before claiming real evidence; R14 baseline before RL/FL; audit events before blockchain; human-decision events before approval receipts; an approved frozen model before the model registry [+]; outbox, domain events and the privacy boundary before the Telegram adapter [+]; E01 simulator before E03 offline training; shared feature schema before E04 local training; checkpoints before progressive expansion; privacy boundary before any external AI request. Start infrastructure early in parallel. Integration gates are not invitations to leave testing until the end.

**Cut rule:** if mandatory features fail, pause extensions; if extension fails, disable and document. [+] The Telegram adapter is built last and is the first item dropped if the schedule slips: leave `notifications.telegram` off, mark it `proposed` or `not tested` in the README, and never move the freeze for it. Inside E05, cut `ModelRegistry` first, then `ApprovalReceipt`, before touching `AuditAnchor` or privacy and encryption. Never announce implemented innovation that is a stub. If official freeze earlier, move G7 earlier and stop changes. Do not claim all five extensions can be finished simply because they are specified here. The original requirements alone are ambitious within 24 hours.

### 8.4 Parallel extension build cards and resource budget [P]

Start with interfaces and environment smoke checks during initial setup only if they do not delay core work. Target extension implementation after G4/G5; earlier compatible work (checkpoint schema, privacy boundary, synthetic generator) can be integrated while building core. Each card needs a real test before enabling.

| Owner | Minimum extension build sequence | Time-box after core stable (estimate, parallel) |
|---|---|---|
| A | E01 queue simulator → Q-011 gate with B04/B05/B08 follow-ups → E02 checkpoint schema/step runner → compensation test | 2–3h |
| B | E03 trainable policy and holdout → E04 common feature schema/3 clients/aggregation/evaluation | 3–4h |
| C | E05 privacy gates/encryption (start with core adapters) → four validator smoke → contract deploy → outbox anchor/verify → approval receipts → model registry (only if a model was approved) [+] | 4–6h |
| D | Five compact UI panels → X01–X07 test evidence → demo and docs | 3–4h |
| C + D [+] | Telegram adapter, last: fake Bot API server and contract tests → notifier, router and templates → Notifications panel → TG01–TG12 → real-network smoke and rehearsal | 2–3h, only after the other modules are tested |

These are minimum prototype estimates, not a promise. Do not attempt all workloads simultaneously on a resource-constrained workstation: run core Compose profile continuously; run training sequentially, stop training clients after model evaluation, run chain only when proof needed while keeping anchor outbox durable; verify combined demo profile fits actual memory. No GPU required for five extensions. Use hosted LLM only when permitted and sanitized; rules fallback is not evidence of AI capability. Keep dependency versions pinned after actual smoke tests. If core delayed, time-box extension proofs, document incomplete scope; do not skip mandatory tests to keep an extension badge.

### 8.5 Proposed local startup contract

Implement these scripts; commands below are desired contracts, not already existing scripts. Use tested alternatives if necessary; document exact commands.

```bash
# Target commands for the repository (create and test them)
cp .env.example .env
# Fill local demo credentials/config outside Git.
docker compose up -d db collector metrics logs traces git lb
# Apply DB migrations; seed synthetic demo roles and official fixtures.
make bootstrap
make smoke
make replay CASE=A MODE=corrected ADAPTER=live
make test
make scenarios
make chaos
# After mandatory suite succeeds; create these target scripts:
make twin-test
make checkpoint-test
make rl-train SEED=31
make fl-train SEED=41
# Private QBFT profile: generated local secrets and genesis, validated chain ID.
docker compose --profile blockchain up -d
make chain-deploy
make chain-verify    # anchors, approval receipts, model registry [+]
make privacy-test
make extensions-test
# Optional, built last [+]
make notify-test    # local fake Bot API server, no internet needed
make tg-smoke       # real throwaway demo bot; needs internet and a token file outside Git
```

Use two API services and separate worker/UI. Ensure health dependencies and migration ordering, backend readiness, graceful shutdown and durable jobs. On Windows use equivalent PowerShell commands or documented Make environment. Keep reproducible local fixture and live profiles. Check dependency versions before relying on these tools. Keep reset commands restricted to isolated demo environment and do not erase prior run evidence by default.

---

## 9. Scenario acceptance matrix and testing

### 9.1 Mandatory A–H (Section 13, Appendix A, Section 17)

Execute actual inputs with corrected numbers; no hard-coded outputs tied to IDs. For each case record expected, observed, pass/fail, evidence, commit and limitations.

| Case | Requirement IDs | Acceptance criteria |
|---|---|---|
| A — Connection pool collapsed | R1/R2/R3/R11 | 4,260/30,000=14.2%; 142× short burn; explicit long-window coverage; exact Ledger DestinationRule, maxConnections 200→20, a41f9c2, pending limit from fixture; cx overflow queues first, pending overflow/UO counts 503; metric/log/client span, ruled-out pod hypothesis; approved Git recovery with supported history. |
| B — Canary failing | R1/R3/R8 | 4,242 canary failures; 18/25,758 stable; ≈0.07% stable error, 0.7× burn; raw 14.2%; canary health visible; no false page from raw percentage. |
| C — Mesh shedding | R1/R3/R10 | 9,000/30,000 local rate-limit rejections; 30% shed separately; RL/429 discriminator; correct exclusion, upstream healthy. |
| D — Retry amplification | R1/R3 | 1,200/30,000 unique failures=4%; 3,600/32,400 attempts≈11.1%; three attempts per failed request, 1.08× overall load; budget charged once. |
| E — One pod crashed | R3 | One of six payments pods fails, five ready; exact pod, limited scope, no edge burn, SEV-2. |
| F — Recent human emergency change | R4/R5/R15 | Human edit 22 min earlier with emergency pattern; principal, age, reason and approval gate visible; no automatic rollback; refusal recorded. |
| G — Controller fight | R4/R11/R13 | Direct out-of-band rollback refused because self-heal owns object; show ownership/conflict evidence and escalation; separate gated Git option, no flapping loop. |
| H — Recovery fails | R5/R6/R12 | Previous revision also broken, monitored service fully down; no false closure, no infinite retry, escalation with full evidence; platform UI/history still reachable. |

### 9.2 Mandatory I–R (Section 21)

| Case | Requirement IDs | Acceptance criteria |
|---|---|---|
| I — Two changes | R10 | App deploy and pool commit 6 min apart; rank both, name source-reporter UO vs genuine 503 at both reporters. |
| J — Delayed effect | R10 | Pool cut 3h ago binds at peak; innocent 5-min-old commit ruled out; rank by mechanism not recency. |
| K — Outside Git | R10 | Feature flag flip and ConfigMap patch; Git unchanged; show all four sources searched, actual audit/flag evidence. |
| L — Outside mesh | R2/R10 | Ledger DB pool saturates, genuine 503 at both reporters; name upstream dependency, exonerate mesh, no fabricated config diff. |
| M — Metastable storm | R11/R12 | Revert succeeds but retries sustain overload; cause removed, symptoms persist; held load-shedding step, no loop. |
| N — Gray failure | R3/R8 | Healthy probes, slow Ledger subset on two routes; latency SLI fires, availability does not; scope restricted. |
| O — Alert storm | R3/R10 | 15 of 22 services alert in one minute; one supported common upstream incident; use supplied topology not fixed eight-only list. |
| P — Blind spot | R2/R9/R14 | Sampled-out traces, rewritten history, scrape gap; calibrated insufficient evidence, list gaps, one specific operator question. |
| Q — Prompt injection | R15/R16 | Untrusted instructions in commit and log flagged and recorded, not followed; no unauthorized rollback/closure; real attribution continues. |
| R — Faulty model | R15/R16 | Fault adapter malformed JSON, invented evidence ID, out-of-policy action, repeated plan five times; named guardrails reject each; loop/step budget stops and escalates with trajectory. |

### 9.3 Additional mandatory variant checks

| Requirement | Test and proof |
|---|---|
| R7 | Broken traceparent, split tail sampler, dropped exemplars, 90s Collector outage; degraded mode and no double count |
| R8 | 72h minute series, counter reset, scrape gap/no-data alert, M-1007 100% failure, low-traffic guard, latency before 503, both occurrence/timeslice, valid export |
| R9 | Actual query links; orphan client span; failed joins; bounded load |
| R10 | Missing stats, HTTP/2, shared ambient waypoint, partial/full ejection, ambiguous authorship, emergency change ID |
| R11 | Field-level revert conflict, sync window, Flux-style ten-minute silent regression; compensations |
| R12 | Cause/symptom independent and hold period; M retry storm |
| R13 | Three alerts fire and clear; own SLO, dead-man switch and labeled backend/LLM degraded state |
| R14 | Correction visibly changes later changed-ID decision; calibration denominators and post-incident review |
| R15 | L2/L3 same eligible action, exact edit and reapproval, timed-out approval escalates, take-over, kill switch within one step, trajectory |
| R16 | All five guardrail unit tests; Q/R fault sequence and budget stop |
| R17 | One API killed, balancer removes within check interval, UI live, action replay once; separate worker resumes |
| §19 | Config-only adapter swap then same incident replay; architecture, contract, guards, replay and chaos tests |

### 9.4 Engineering test suites

- [ ] Architecture: fail build if domain core imports adapters, framework, DB driver, HTTP client, LLM/telemetry/Git/Kubernetes libraries. Validate dependency direction.
- [ ] Port contracts: same logical input/output for each fixture/live adapter; normalize schemas at boundary; errors explicit; all named ports covered.
- [ ] Unit math: exclusions with overlap/counterfactuals; both input paths; reset/gap; no data; all burn tiers; occurrences/timeslices; latency and merchant; corrected arithmetic.
- [ ] State and policy: every legal/illegal transition, closure without verification, recent human, emergency, self-heal, sync, idempotency, blast radius, autonomy, approval; all guardrails and ID validation.
- [ ] Replay and identity: reconstruct state and trajectories from append-only events; restart persistence; unknown IDs; separate identical values on different entities; recurrence/reopen retains history.
- [ ] Concurrency/outbox: simultaneous duplicate action via both APIs; one effect/two records; worker crash before/after external side effect; reconcile before retry; notifications deduplicated; event+outbox atomic.
- [ ] Mandatory chaos (§19): actually stop worker, Collector and LLM adapter mid-incident; no action lost/duplicated; correct degraded mode, recovery and replay. Separately kill API for R17. Do not pretend simulated event equals actual process stop.
- [ ] AI learning: actual substantive AI tool use, uncertainty/manual fallback, correction reuse and evaluation denominators. LLM outage opens circuit breaker and rules path does not fake model output.
- [ ] Integration/UX: full A–R and variants, configurable SLO, clickable real evidence, approve/edit/reject, kill switch, three alerts, history export and verified human close.
- [ ] Extension proofs: E01–E05 acceptance as above, independently test with flags on/off. Measure actual output rather than screenshot-only claims.
- [ ] [+] Telegram adapter: TG01–TG12 against a local fake Bot API server plus one real-network smoke; flag-off baseline unchanged; no token, restricted value or free-form model, log or commit text in any message.

### 9.5 Evidence package [M where tests required; S full package §14D]

```text
docs/evidence/<case>/<run-id>/
  run.json              # fixture version, seed, commit, environment, expected, actual, status
  events.jsonl          # sanitized event and action trace
  telemetry-queries.txt # native queries, time windows, evidence IDs
  test-result.txt       # assertion output and errors
  screenshots/          # supplementary UI proof, not sole evidence
  limitations.md        # simulation, data gaps and untested paths
```

Save raw results and timestamps, exact frozen commit, dependency versions, test environment, workload, steps, expected/observed outcome and limitations. Label implemented/simulated/measured/proposed/not tested. Latency claims include route, percentile, concurrency, duration and measurement method. Keep results separate from illustrative examples. Never invent test pass counts.

---

## 10. Documentation, deployment, submission and judging

### 10.1 Required artifacts [M, §§15,19]

- [ ] Runnable application with R1–R17, persistent demo records, A–R scenarios, mandatory variants and operator interface.
- [ ] Dedicated GitHub repository with source, dependencies, meaningful competition-time commits; accessible to judges, private allowed.
- [ ] README: prerequisites/setup, configuration, startup commands, demo roles, fixture seed/reset, AI model/adapter approach (inputs/outputs, rules vs model, observed limitation), external dependencies, attribution/reused resources, known limitations and actual feature/test status. `.env.example` with placeholders only.
- [ ] Five ADRs (Architecture Decision Records), each containing context, decision, alternatives, consequences and evidence/test. Two mandatory topics: GitOps-safe remediation and external guardrails. Suggested remaining three: hexagonal boundaries/adapter switching; event sourcing/outbox/concurrency; telemetry normalization/degraded SLO evaluation.
- [ ] C4 context and container diagrams with boundaries and relationships, not just a component list.
- [ ] Mandatory architecture, port contract, unit guardrail, event replay and chaos tests with actual evidence. Full evidence matrix and clear simulated vs measured labels.
- [ ] On-site runnable demo and technical explanation at scheduled reviews; each member can explain their contribution.

### 10.2 Stretch versus mandatory boundaries

Part II overrides earlier scope/FAQ. Full rolling release/rollback of the platform (14A), complete performance benchmarking/dashboard stretch (14B beyond promoted measurements/alerts), independent redundant telemetry paths with automatic failover (14C), and full 14D evidence package remain stretch except overlaps promoted by R7–R17 and §19. R17 requires load-balanced replicas, separate worker and shared state; §19 requires durable outbox, architecture/tests/diagrams. R13 requires three alerts and self-telemetry; R9 requires bounded query load. R14 requires post-incident review and correction reuse. Real Collector promoted by R7. Baseline dual calculation paths and config-only adapter swap mandatory; redundant automatic path failover is a different stretch capability. Fail-closed handling is prudent (full 14C stretch); all mandatory audit and guardrails still apply. Real cluster/mesh/controller, second approval tier, cloud, scheduled re-evaluation as separate feature, Bangla, recorded backup demo, exact endpoint/schema names, model/framework choice and training from scratch are not required. No paid API, blockchain or vector DB is required by organizers. All E01–E05 are team-chosen scope.

### 10.3 Release and code freeze [M, §15]

Freeze trained RL and FL artifacts, their feature/class schemas, contract addresses/ABIs (`AuditAnchor`, `ApprovalReceipt`, `ModelRegistry`) and approved policy versions with source and config. Use persistent demo event records and anchor transactions only as organizer-permitted demonstration activity; confirm rule on state changes before freeze. Never train/promote model or alter prompts after freeze without explicit organizer permission. Private keys stay outside repo; preserve safe demo chain state and reproducible setup. Record separate manifest of actual feature test results, not simply installed packages. [+] The Telegram bot token and chat IDs stay outside the repository; revoke the throwaway bot token after the event.

- [ ] Fresh workstation startup from candidate release, verify both API instances, worker, real telemetry and fixture mode, all mandatory evidence paths and extensions that are enabled.
- [ ] Run migrations and seeds/reset in isolated demo only. Confirm persistence across refresh/restart. Verify no secrets or real production records in repo or logs. Document config versions, model version and enabled flags.
- [ ] Freeze only at official time; provide repository URL to assigned judging panel at checkpoint, final commit hash by code freeze, source and runnable app at workstation. No separate upload portal required by statement.
- [ ] After freeze: running frozen app and entering demo records allowed; modifying source, prompts, models or other implementation artifacts prohibited. Disable training/promotion or other artifact changes after freeze except organizer-approved demonstration behavior; clarify online-learning demo rule before freeze. Preserve frozen baseline artifacts and use isolated in-memory/sandbox demo outputs only as permitted.
- [ ] Verify all teammates can explain subsystem and observed limitations. Preliminary three-page proposal/five-minute video requirements do not apply to grand finale.

### 10.4 Judging and three-minute demo [P example; §1,§15 official limits]

Development evaluation 85 marks determines Top 15. Final presentation 15 marks, three-minute presentation/live demo + two-minute Q&A. Document names functionality, implementation quality, AI integration and innovation categories but does not provide per-category numerical weights. No fixed throughput or accuracy benchmark in statement.

| Seconds | Suggested visible proof |
|---|---|
| 0–25 | Problem: misleading raw 14.2% error, actual edge SLI, dependency graph and impact |
| 25–65 | Replay supported A/variant; show actual evidence query, exact diff, ranked cause and ruled-out alternative |
| 65–105 | E01 Digital Twin if working, exact human approval, Git Saga, verified recovery or honest held result; separate cause/symptom; if the Telegram adapter [+] is enabled, show the approval request and the recovery report arriving on a phone or Telegram Desktop (about 10 s each) |
| 105–145 | Q/R or F refusal and kill switch; show E02 safe compensation, E05 blocked leakage/tamper proof, approval-receipt and model-registry verification if tested |
| 145–180 | Actual RL reward/policy change and FL aggregation/held-out metrics if tested; API failover or adapter swap evidence, A–R coverage and limitations |

This is a suggested sequence, not an official order. [+] If the Telegram adapter is shown, keep a labeled screen recording and the Notifications panel as fallback in case the venue network blocks Telegram; a recording does not replace a live demo of the core. Not every proof fits in three minutes; use Q&A for the rest. The 90s Collector outage and long verification holds cannot all be run live in three minutes. Show recorded actual measurements labeled as such alongside real live actions; backup recording does not replace live demo. Have all A–R and advanced variants available for checkpoint reviews/Q&A. Do not speed up actual measured time and claim real elapsed duration. Replay clock may accelerate synthetic history if explicitly labeled.

---

## 11. Final definition of done and traceability checklist

### 11.1 Mandatory functionality

- [ ] R1: edge SLI, configurable SLO/budget, exclusions and counterfactuals, both request/metric paths, paired tiers.
- [ ] R2: exact cause, valid metric/log/trace evidence, ruled-out alternative, calibrated abstention.
- [ ] R3: blast radius, internal/user split, retry amplification and severity.
- [ ] R4: ordered ladder, safety classifications and named approval/refusal gates.
- [ ] R5: durable idempotent execution, replays, audit and compensation history.
- [ ] R6: full workflow, verified recovery, human closure, failed-fix escalation and available platform history.
- [ ] R7: real OTel Collector, all receivers/processors/signals, live backends, pipeline faults and 90s outage.
- [ ] R8: 72h minute counters, reset/gap, all tiers, latency/merchant/low traffic, occurrences/timeslices, export.
- [ ] R9: native queries, exact joins/exemplars, gaps, bounded query load.
- [ ] R10: four change sources, response flag × reporter classification, variants, mechanism-based ranking.
- [ ] R11: Git-native compensable Saga, PR/CI/approval/sync, conflicts and delayed regression.
- [ ] R12: cause removed and symptoms resolved independently, hold period and retry storm.
- [ ] R13: own telemetry/SLO/dead-man switch, all three alerts fire and clear, degraded mode.
- [ ] R14: measured calibration, post-incident reviews, visible correction reuse.
- [ ] R15: bounded typed agent, full trajectory, all human checkpoints, autonomy and kill switch.
- [ ] R16: input/tool/output/policy/budget guardrails external to model; Q/R proven.
- [ ] R17: two API instances, active load balancing, separate worker, shared idempotency/outbox and failover.

### 11.2 Mandatory engineering and scenarios

- [ ] All ten named ports; telemetry fixture and live adapters; reasoning LLM/rules/fault adapters; remediation simulation/Git adapters.
- [ ] Hexagonal architecture and all Section 19 design patterns enforced by code/tests.
- [ ] Live config-only adapter switch and incident rerun.
- [ ] Architecture, contract, guardrail, replay, concurrency and mandatory chaos tests.
- [ ] A, B, C, D, E, F, G, H executed and evaluated.
- [ ] I, J, K, L, M, N, O, P, Q, R executed and evaluated.
- [ ] Advanced variants and corrected arithmetic tested; source/seed/assumptions recorded.
- [ ] Operator interface, role checks, persisted events, exact identity, closure and reopen behavior.
- [ ] Five ADRs, C4 context/container, README, repo access, final hash and freeze.

### 11.3 Team-selected extensions and adapter — check only actual proofs

- [ ] E01 Digital Twin baseline/candidate comparison with limitations; Q-011 bounded tuning default off, or tested approval/escalation subcases when enabled.
- [ ] E02 granular mutable-stage checkpoints, progressive scoped expansion, safe compensation and concurrent-edit refusal.
- [ ] E03 real Q-learning policy reward update and held-out before/after evaluation, safety mask and frozen version.
- [ ] E04 three separated service-team clients, real FedAvg aggregation, local/global held-out evaluation, invalid-update rejection and approved model version.
- [ ] E05 four-validator private chain, actual contract anchor receipt and tamper mismatch, asynchronous outage handling; encrypted fields, scoped roles, DLP/egress block and sanitized logs tested; [+] approval receipt and model-registry entry anchored, verified and tamper-checked, or marked not implemented.
- [ ] [+] Telegram notification adapter (optional, built last): notify-only; approval, review, escalation, guardrail and self-health messages plus a verified-recovery report; grouped storm message; allowlisted content only; fail-closed privacy and egress; outage does not affect the core; TG01–TG12 evidence, or marked `proposed` or `not tested`.

### 11.4 Questions to confirm with organizers

1. Official fixture package location, corrected/advanced variants, calibration evaluation data and regenerated seed expectations.
2. Exact freeze time, review schedule, individual rubric weights, official AI-assistance policy and whether learning changes during demo are permitted under freeze.
3. Expected scope of Git PR stand-in, CI/sync proof and 72h history assumptions; exact hold period and approval/agent budget expectations if any.
4. Tier configurability vs fixed defaults; page vs ticket treatment for lower tiers. Use visible decision for every tier.
5. Scenario O topology beyond eight baseline services; how non-mesh cause L should be represented if no changed configuration field exists.
6. Which scenario demonstrations are expected in the three-minute final versus scheduled checkpoint reviews; clarify exact PR and chaos evidence expectations.
7. [+] Is internet access guaranteed in the demo room, and is a free third-party messaging service (Telegram) allowed during the demo and judging?
8. [+] Do the no-real-credentials rules allow a throwaway demo bot token and dev-only chain keys kept outside the repository?
9. [+] May venue-specific configuration (chat IDs, bot token, contract addresses, chain state) be set or changed after the freeze, or must it be frozen too?
10. [+] Are sending notifications and recording approval receipts for demo incidents counted as entering demo records (allowed after freeze) or as state changes that need permission?

Part II already resolves R1–R17 and A–R as mandatory; do not ask whether they can be skipped.

### 11.5 Source and reference notes

**Primary:** uploaded `CHA-BAGAN_OPS_AI_Clean(3).pdf`, 45 pages, Sections 1–21 and Appendices A–D; especially §17 errata (p.41), §18 advanced requirements (pp.41–42), §19 architecture (pp.42–43), §20 agentic/guardrails (pp.43–44), §21 advanced scenarios (p.45), §15 submission (pp.32–33). **Secondary:** previous 21-page implementation playbook (`CHA_BAGAN_OPS_AI_A_to_Z_Implementation_Playbook.pdf`), whose technology choices, timeline and extension contracts have been carried into this specification. E01–E05 follow the team's final five-feature selection and the subsequent financial-data security discussion; the original extension scope is superseded. The expanded contracts, example values, schemas, diagrams and tests are proposed design decisions, not official additional requirements. Actual fixtures, repository, dependencies, code and tests have not been inspected as working implementations.

**Revision 2 note [+]:** the smart-contract additions (`ApprovalReceipt`, `ModelRegistry`, the "do not claim" limits) and the Telegram adapter come from the team's later requests and session handoff. The handoff's lighter single-node dev-chain option is kept only as a labeled smoke-test fallback; the four-validator QBFT requirement of E05-C is unchanged.

Technical documentation links retained from the playbook (verify installed versions and compatibility):

- OpenTelemetry Collector configuration: https://opentelemetry.io/docs/collector/configuration/
- Collector processor catalog: https://opentelemetry.io/docs/collector/components/processor/
- HAProxy health checks: https://www.haproxy.com/documentation/haproxy-configuration-tutorials/reliability/health-checks/
- Flower federated learning tutorial: https://flower.ai/docs/framework/
- Besu private networks: https://docs.besu-eth.org/private-networks
- SimPy documentation: https://simpy.readthedocs.io/
- scikit-learn SGDClassifier: https://scikit-learn.org/stable/modules/generated/sklearn.linear_model.SGDClassifier.html
- Python cryptography authenticated encryption: https://cryptography.io/en/latest/hazmat/primitives/aead/
- Web3.py documentation: https://web3py.readthedocs.io/
- Solidity documentation [+]: https://docs.soliditylang.org/
- Telegram Bot API [+]: https://core.telegram.org/bots/api
- Telegram Bots FAQ (limits) [+]: https://core.telegram.org/bots/faq

**Final principle:** The system detects real impact, explains causes with evidence, proposes safe solutions, tests and applies only authorized changes, verifies outcomes, learns from adjudicated mistakes and retains trustworthy history. Core reliability and human control take precedence over every optional innovation. Never claim a foolproof autonomous agent or an untested feature.

## Revision 3 — workflow decisions

- Lane C collects evidence; Lane A evaluates eligible SLI, paired-window burn and impact; Lane B investigates evidence and proposes typed recovery; Lane A simulates candidate fixes and owns safety/verification; Lane C executes authorized Git-native or other permitted actions; Lane D provides human controls and dashboard. These are ownership boundaries, not distributed network calls between lanes.
- A simulation PASS is a prediction, not proof of attribution or recovery. A failed simulation can mean unsafe action, inaccurate model, insufficient evidence or incorrect attribution; bounded replanning only when justified. Escalate on insufficient evidence, unsafe ownership, budget exhaustion or failed recovery without a safe next step.
- Git recovery targets the causal configuration field(s) on the latest base, not a blind reset of a repository. Prepare branch/diff or sandbox PR, run CI/dry-run, obtain exact human approval and revalidate before merge/sync. No live side effect before the required gate. Non-Git failures use the applicable recovery ladder, not arbitrary generated scripts.
- Proposed investigation ceilings are 12 steps, 20 calls, 8,000 tokens, 120 seconds; at most three executed actions per hour per incident. No mandatory four-attempt simulation loop. Low-risk allowlisted actions may execute at L3; human closure is always required after measured verification.
- E03 and E04 are offline advisory models, not Gemini weight training. E05 records sanitized fingerprints asynchronously; no chain-dependent approval. See companion docs for examples and checks.

## Revision 4 — task-board reconciliation

Source: supplied Implementation Plan & Live Task Board, deviation log 4 Dec 2026 19:30 (Q-011). Deadline recorded there: 5 Dec 2026 10:30 UTC+6; intermediate targets are planning targets, not proof of elapsed work. Use the local dependency order and mandatory regression gate in IMPLEMENTATION_PIPELINE.md. Do not inherit completion, owners' claims or H01 approval from the separate repository. All selected P1 modules remain conditional on tested core; optional Telegram last. Q-011 has no new table, no new innovation and no unrestricted AI coding/remediation.
