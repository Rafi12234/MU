# R03 release candidate — selected scope and evidence

**State:** engineering candidate, human approval pending. B18 follow-up merged at `6e5acb100868988d2c6003668ecddf6d2d5de65c`. Final R03/H05 tooling requires exact-head CI. No freeze or final demo has been performed.

## Final-wave decisions

| Phase | Disposition |
| --- | --- |
| 36 H04 | Operator reported direct Bot API test success and private local credentials. No credential copied to Git. |
| 37 B18 | Notify-only adapter merged; default-off. Dedicated CI passed six unit and four isolated integration tests. Full TG01–TG12 and live application delivery remain open. |
| 38 R03 | README, environment guidance, release evidence, clean-image reproduction and rehearsal checklist prepared. Exact-head regression and local rehearsal still required. |
| 39 H05 | Human must approve scope and exact green commit, record freeze and perform demo. Not approved or frozen. |

This selects the core demo only: deterministic rules replay and authorized
fixture recovery where seeded; no production effects. G5 remains open.
No optional extension or notification is activated to bypass the gate.

## Verified merged evidence before R03

| Phase / commit | Evidence | Verified result and boundary |
| --- | --- | --- |
| 31 R02 / `7ee6580` | [CI 80](https://github.com/Rafi12234/MU/actions/runs/47417929668), [PR 1](https://github.com/Rafi12234/MU/pull/1) | Technical and security baseline; core gaps documented. |
| 32 B15 / `bc6ee54` | [CI 103](https://github.com/Rafi12234/MU/actions/runs/47430210031), [B15 13](https://github.com/Rafi12234/MU/actions/runs/47430210066), [PR 3](https://github.com/Rafi12234/MU/pull/3) | 12 unit + 6 isolated integration tests. Versioned fixture scopes, holds, concurrency refusal; no live Q-011. |
| 33 B16 / `7df3269` | [CI 107](https://github.com/Rafi12234/MU/actions/runs/47431782893), [B16 1](https://github.com/Rafi12234/MU/actions/runs/47431783000), [PR 4](https://github.com/Rafi12234/MU/pull/4) | 5 focused tests; synthetic RL and three local SGD processes, no approved model or authenticated Flower network. |
| 34 B17 / `b7166a8` | [CI 111](https://github.com/Rafi12234/MU/actions/runs/47433453250), [B17 2](https://github.com/Rafi12234/MU/actions/runs/47433453287), [PR 5](https://github.com/Rafi12234/MU/pull/5) | 7 unit + 1 PostgreSQL test; compiled/deployed three contracts in real four-validator ephemeral Besu QBFT. No runtime scheduler or real model promotion. |
| 35 T04 / `0795883` | [CI 114](https://github.com/Rafi12234/MU/actions/runs/47434046715), [T04 1](https://github.com/Rafi12234/MU/actions/runs/47434046739), [B15 16](https://github.com/Rafi12234/MU/actions/runs/47434046641), [PR 6](https://github.com/Rafi12234/MU/pull/6) | All three head workflows passed; 15 unit + 1 selected integrated fixture case; 12 + 6 B15 tests; 12 frontend tests. Integrated anchor transport is a test double. |

The B17 #2 synthetic network used chain 17777 and anchor block 6;
receipt hash `0x651c7cd59c506ee25166163a792fee5d7c98ea290268c8424fa23a4394442296`.
It was ephemeral; the CI log is evidence, not a public explorer or persistent chain.
Counts above overlap across suites and are not a unique-test total.

## Acceptance and risk boundaries

- R1–R17 and official A–R full acceptance remains open. 26 ordinary corrected,
  advanced and variant bundles ran through actual API/isolated PostgreSQL; Q/R
  remain quarantined, synthetic injected fault tests are not full Q/R playback.
  Full causal and metric-only attribution, paired window coverage, live recovery
  and actual hosted-provider smoke remain outstanding.
- Active worker supports exact human-approved fixture rollback only. GitOps
  production mutation and compensating Git PR are not established. Existing
  collector spool is process-local; no arbitrary multi-fault or exactly-once guarantee.
- X01/X02: simulation assumptions can force INCONCLUSIVE; Q-011 is advisory,
  not connected to a trusted non-change execution adapter. Versioned progressive
  fixture recovery and escalation are tested, not a real rollout.
- X03/X04: offline Q table and synthetic subprocess FedAvg are tested;
  authenticated Flower, private mount isolation, authorized promotion and
  agent activation are not established.
- X05/X06: real ephemeral contract smoke and isolated persistence tests exist;
  full runtime event/decision/approved model anchoring and actual chain-outage
  integrated scenario remain open. T04 bridge uses memory transport.
- X07: default-off regression and DLP test passed, but no full mandatory acceptance
  or production security assessment is inferred.
- H01 live Neon catalog/grants, production identity and encryption key lifecycle,
  dependency/secret-history review and external penetration testing remain open.

See [T02](implementation/T02.md), [T03](implementation/T03.md),
[B15](implementation/B15_WIP.md), [B16](implementation/B16_WIP.md),
[B17](implementation/B17_WIP.md), [T04](implementation/T04_WIP.md) and the
[security self-assessment](SECURITY_SELF_ASSESSMENT.md). No acceptance checkbox
is closed merely because a CI workflow passes.

## Candidate verification protocol

1. Full CI on exact R03 branch head; extension workflows B15, B16, B17 and T04
   rerun on the same head. R03 clean-image smoke uses a fresh isolated PostgreSQL
   service and core-only Docker image. No hosted provider or Neon connection.
2. Inspect workflow conclusions, skip counts, test logs and actual receipts.
   Confirm branch is based on the latest main, then merge only if all pass.
3. Recheck main CI at merge SHA. Record actual SHA, run URLs, known gaps and
   selected scope in the human freeze record. Rehearse using the local workstation.
4. H05 remains a human decision. No tag, release publication, freeze stamp or
   claim of demo rehearsal before explicit approval. If scope changes, rerun
   the relevant regression and request approval of the new SHA.

See [demo runbook](DEMO_RUNBOOK.md) and [human freeze checklist](RELEASE_FREEZE.md).

## Reopened notification scope (B18 follow-up)

The earlier H04/B18 cut was the previous candidate's scope, superseded by the decisions above. The owner requested Telegram and reported private credentials plus direct Bot API test success. See [B18](implementation/B18_WIP.md) for default-off adapter, setup and limitations. Actual application delivery, G5 and full TG01–TG12 remain open. H05 must review the new exact commit after regression; the previous candidate is not frozen.

## Updated release verification

B18 exact-head push and PR checks all passed: [PR #9](https://github.com/Rafi12234/MU/pull/9), [B18 #2](https://github.com/Rafi12234/MU/actions/runs/47443097420), [full PR CI](https://github.com/Rafi12234/MU/actions/runs/47443252694). The final clean-image check additionally verifies that the disabled Telegram endpoint refuses a platform operator and that viewers cannot send. The local `scripts/smoke_telegram_app.py --send-test` explicitly queues one synthetic message and records the actual notification status without secrets. The reported checkout SHA is not deployed-image attestation. H05 CI evidence collector reads the seven required push workflows at exact current main, refuses stale/missing/red runs, and cannot freeze or approve. See [freeze checklist](RELEASE_FREEZE.md).

## Phase 40 follow-up

See [Phase 40](implementation/PHASE40.md). Default-off connected GitOps and additional pinned scenario evidence are under regression; full acceptance and live remote verification remain open.
