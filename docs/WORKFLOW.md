# Incident workflow — Kolapata Pay
## Example
Payments suddenly returns errors after a ledger connection-pool configuration change. Lane C receives metrics, logs, traces and changes. Lane A calculates eligible user-visible error rate, paired-window SLO burn, remaining budget and affected services. Lane B (Gemini) correlates evidence: payments is the symptom, a ledger mesh configuration limit is a candidate cause. It names the exact object, field, old/new values and source change, links metrics/logs/traces and rules out alternatives. If evidence is missing, it requests review instead of guessing. Lane A evaluates blast radius and the proposed recovery. The optional Digital Twin compares baseline and candidate without modifying the running system. A failed or inconclusive simulation may trigger bounded evidence gathering or a different eligible solution; it does not prove attribution false. A PASS only predicts improvement.

For a Git-caused configuration issue, Lane C prepares a scoped revert diff or PR against the latest sandbox base (e.g. restore a pool limit from 20 to 200, and any other causal fields supported by evidence). Preserve unrelated commits. Test the candidate/diff in isolation, run CI, obtain exact human approval, revalidate ownership/version and only then merge and allow the controller to sync. For a failure not caused by Git, first use the appropriate least-invasive predefined recovery action: backoff, refresh, circuit-break, fallback, supported rollback, quarantine or escalation. Skip rollback if no supporting change event exists. If the cause is evidence-supported and none applies, optional Q-011 (B15/E01) may ask Gemini for a bounded numeric adjustment to a modeled, allowlisted parameter. The Digital Twin tests the exact candidate: PASS always goes to human approval (even L3), RISK/INCONCLUSIVE escalates to a developer. No arbitrary code, repeated tuning after a failed report, or write before approval. A recent human/emergency change, unsafe write or active conflicting controller must be held/refused as policy requires. L3 can execute only eligible, allowlisted reversible actions without per-action approval; all Git recovery requires approval. Never allow Gemini to execute arbitrary commands.

Before an authorized change, checkpoint the relevant state (E02) and apply progressively where supported. After execution, check actual telemetry: cause removed and symptoms recovered, adequate observation coverage and hold time. If verification fails, hold further changes, safely compensate if permitted, or escalate with evidence; no endless loops. An authorized human closes the incident only after verified recovery and recorded budget use. Lane B learns from corrections and verified outcomes; RL and FL run offline, and humans approve frozen models. Lane C asynchronously anchors sanitized audit fingerprints; Lane D shows the timeline, human controls and evidence. Optional Telegram sends notices only.

## Control flow
```mermaid
flowchart TD
 C[Lane C: Collect evidence] --> O[Lane A: Observe SLI and burn]
 O --> I[Lane B: Correlate and attribute]
 I --> E{Evidence sufficient?}
 E -->|No| H[Human review or escalation]
 E -->|Yes| P[Lane A and B: Impact and recovery plan]
 P --> Q{Applicable predefined action?}
 Q -->|Yes| T{Optional twin enabled?}
 Q -->|No; Q-011 enabled and eligible| QS[Gemini proposes validated numeric value]
 Q -->|No; otherwise| H
 QS --> QT[Simulate exact synthesized candidate]
 QT -->|PASS| QA[Mandatory approval even L3]
 QT -->|RISK or INCONCLUSIVE| H
 QA --> QG[Dry-run and safety checks]
 QG -->|Approved and revalidated| X
 QG -->|Refused or stale| H
 T -->|Yes| S[Simulate exact candidate]
 T -->|No| G[Safety gates and dry-run]
 S -->|Pass| G
 S -->|Risk or inconclusive| R{Safe bounded replan possible?}
 R -->|Yes| I
 R -->|No| H
 G -->|Refused| H
 G -->|Permitted Git plan| PR[Prepare scoped PR and run CI]
 PR --> A[Human approval of exact diff]
 G -->|Other action requiring approval| A
 G -->|Eligible L3 action| X[Checkpoint and execute]
 A -->|Approved and revalidated| X
 A -->|Rejected or expired| H
 X --> V[Observe cause and symptoms after fix]
 V -->|Failed or insufficient| F[Safe compensation or bounded replan or escalate]
 F --> H
 V -->|Verified and hold complete| HC[Human closure]
 HC --> L[Learn offline and record review]
 C -. audit .-> B[(Postgres and async blockchain)]
 P -. audit .-> B
 A -. audit .-> B
 X -. audit .-> B
 V -. audit .-> B
 HC -. audit .-> B
```
Every stage emits a durable event and can stop for a recorded reason. A harmless user-visible SLO result does not justify automatic SEV-1 intervention; internal/canary issues remain separately visible. The diagram simplifies the mandatory eight stages Collect, Observe, Correlate, Attribute, Decide, Remediate, Verify, Learn. Lane labels are ownership, not separate network services.

## Retry and safety boundaries
No mandatory four-attempt loop. Q-011 RISK/INCONCLUSIVE specifically stops the synthesized-parameter branch and escalates; a PASS needs exact human approval and revalidation even at L3. Proposed R16 investigation budget: 12 steps, 20 calls, 8,000 tracked tokens, 120 seconds, at most three executed actions/hour/incident and configurable global cap. Reject identical repeated plans; stop earlier on missing evidence, policy refusal, budget exhaustion or uncertain effect. Human review can supply new evidence. A simulation does not authorize a write. Git CI and human review may be ordered flexibly before merge, but both must be current and successful. Approval must bind exact action arguments and target version; changed diff needs reapproval. No force reset of shared repository; no direct write fighting GitOps.

## Five extensions
| Extension | Where | Example |
|---|---|---|
| E01 Digital Twin | Before execution | Compare load and queueing for current vs restored limits. |
| E02 Checkpoints/progressive | During permitted execution | Save versioned state, apply small scope, hold, compensate if safe. |
| E03 RL | After verified outcomes, offline | Reward recovery with minimal harm; penalize failed recovery and escalation costs; rank eligible actions only. |
| E04 FL | Offline learning, advisory inference during attribution | Send global classifier weights to Payments, Ledger and Risk clients; train locally on sanitized incident features; return weights and counts; weighted FedAvg; validate and evaluate before approval. No raw rows or Gemini fine-tuning. |
| E05 Blockchain/privacy | Throughout | Store actual records in PostgreSQL, encrypt restricted fields, anchor salted sanitized digests through private Besu smart contracts; verify independently. |

See [Master Plan](MASTER_PLAN.md) sections 5–7 for exact contracts, scenarios and acceptance criteria.

## Q-011 example — no code change caused the incident

Suppose Ledger's database pool is saturated, with supporting metrics/logs/traces but no causal Git change and no applicable predefined recovery action. With both twin flags on, Gemini can propose a numeric adjustment only to a supported modeled and allowlisted knob. It receives sanitized evidence and explicit allowed bounds. Lane A tests it against the same snapshot/load/seed and reports real simulated results. If PASS, the dashboard requests an engineer's exact approval regardless of autonomy; if RISK/INCONCLUSIVE, the incident is escalated to a human developer. The worker applies only an approved and still-valid action, using the existing checkpoint/safety mechanisms. Actual measurements then establish recovery; blockchain anchors the sanitized audit history if enabled. No new table or innovation is introduced. See Master Plan E01-Q011 for the full contract.
