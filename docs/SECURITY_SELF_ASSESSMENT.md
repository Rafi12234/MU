# Security self-assessment (R02)

**Assessment baseline:** `17cff7faf114a8ea95225f3e048a9b637d5296fd`; [CI 79](https://github.com/Rafi12234/MU/actions/runs/47416049140). This is an engineering self-assessment of repository controls and known gaps, not penetration testing, certification, or production authorization.

## Trust boundaries and assets

Untrusted fixture/telemetry/change text, API clients, operator commands and provider outputs cross explicit validation boundaries. Assets include DB credentials, Gemini keys, signing configuration, merchant identifiers, incident evidence, approval digests, versioned plans, audit events and simulator state. The backend alone contacts the provider; the UI has no provider credential or direct cluster write access. The deployment is a loopback demo, not an exposed multi-tenant production service. Use only synthetic fixture records.

| Threat | Implemented control / evidence | Residual risk and required follow-up |
| --- | --- | --- |
| Unauthorized API access / privilege escalation | Authenticated role policy and opt-in six-role demo tokens; [B06](implementation/B06.md), integration API tests | Demo role switcher is not production identity; do not expose publicly. Verify real identity, authorization coverage and DB grants before deployment. |
| Injection / forged AI evidence | [B05](B05_GUARDRAILS.md), [B08](implementation/B08.md): typed structured validation, bounded read tools, independent evidence, budget/repetition policy, degraded fallback; synthetic fault tests | Heuristic scanning and sanitizer cannot guarantee all attacks blocked; official Q/R playback, full trajectory/rejection audit and real provider smoke outstanding. |
| Sensitive evidence leakage | Nested DLP, merchant pseudonyms, selected evidence, privacy-filtered report exports, viewer cannot export; AES-256-GCM envelope helper in [B02](B02_POSTGRES.md) | Production salt/key management, rotation and catalog privileges not verified; encryption helper does not imply every field encrypted. No secrets in logs, prompts, exports or Git. |
| Unsafe or replayed actions | Exact digest/version/expiry and independent worker rechecks, controller ownership and kill switch; [B10](implementation/B10.md), [ADR-001](architecture/ADR-001-gated-remediation.md) | In-flight action not necessarily reversible; only seeded fixture effects tested; live GitOps/cluster mutation not authorized. |
| Duplicate effect / lost audit | Transactional intent, ordered events, atomic simulator receipt and restart reconciliation; [ADR-004](architecture/ADR-004-audit-outbox.md), [T03](implementation/T03.md) | No blanket remote exactly-once guarantee. No external immutable ledger proof; blockchain disabled. |
| Outage / incomplete data | Readiness-based HAProxy, observer rules, collector degradation, bounded provider fallback; [T03](implementation/T03.md) | Process-local spool can be lost on restart; injected provider faults not a Google outage. Unknown health or missing evidence cannot authorize action. |
| Supply-chain/configuration | Frozen uv/pnpm lockfiles, CI lint/type/test, CI token read-only, ignored local credentials, isolated DB | No dependency CVE scan, SBOM review, secret history scan, signing/protection audit or external penetration test asserted. |

## Required operating policy

- Do not connect real payment workloads, public demo authentication, production Git or Kubernetes write targets.
- Keep secrets outside Git; use distinct local demo signing and Grafana credentials, private TLS PostgreSQL connection, least-privilege DB roles and separate CI/test data.
- Preserve deterministic safety checks outside model authority. Refuse when attribution, approvals, configuration versions, evidence freshness, policy or coverage is unknown. Stop is prospective, not a promise to undo an already-dispatched action.
- Record incidents and security events without raw credentials or sensitive prompt dumps. Preserve report truncation and uncertainty; never equate absence of evidence with recovery.
- Keep all five P1 extension flags and Telegram disabled until their own evidence and mandatory core gate pass. No federated privacy, Q-learning safety, simulation validity or immutable-chain guarantees are claimed in the current build.

## Residual-risk register and evidence gates

| ID | Severity (engineering triage) | Open evidence |
| --- | --- | --- |
| SEC-01 | High | Production-grade identity and DB privileges not assessed; demo-only |
| SEC-02 | High | Full official adversarial Q/R and end-to-end guard rejection evidence missing |
| SEC-03 | High | Live GitOps/controller recovery, compensation and post-effect verification not accepted |
| SEC-04 | Medium | Production pseudonym/encryption key lifecycle and comprehensive egress testing not established |
| SEC-05 | Medium | Durable telemetry replay, full coverage and multi-fault resilience incomplete |
| SEC-06 | Medium | Dependency, secret-history and branch-protection review not performed |
| SEC-07 | Medium | Real provider sanitized smoke and actual hosted DB privilege checks not independently verified |

Severity is a prioritization judgment for the planned system, not a measured exploit score. These findings do not assert exploitation or exposure. The isolated CI suite provides bounded evidence, not a security clearance. G5 mandatory acceptance remains open; do not mark B15–T04 or release complete based on this document. Reassess at R03 against the actual selected release tree and repeat regression after any extension changes.
