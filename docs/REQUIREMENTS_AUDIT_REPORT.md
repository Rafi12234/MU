# CHA-BAGAN OPS AI — Requirements Audit Report

**Source Specification:** `problem-statement.pdf` (Part I: Sections 1–16, Appendices A–D; Part II: Sections 17–21 — R1–R17, Scenarios A–R)  
**Supporting Docs Checked:** `docs/RELEASE_CANDIDATE.md`, `docs/ACCEPTANCE.md`, `docs/implementation/T02.md`, `docs/implementation/T03.md`, `docs/implementation/R01.md`  
**Local Test Verification:** `uv run pytest -q --ignore=tests/integration` → **166 passed, 7 skipped**

---

## Executive Summary

**Overall Verdict:** **Not all requirements are completely built end-to-end.**

The hexagonal domain core, safety/guardrail policies, PostgreSQL schema/outbox/audit store, React operator UI, HAProxy/OTel/Prometheus/Loki/Tempo Docker Compose stack, ADRs, and C4 diagrams are well-built. However, several **Part II mandatory requirements** (**R10**, **R11**, **R13**, **§19 FaultAdapter**, **Scenarios Q & R**, and **metric-only I–P detection/attribution**) are either **not built yet** or **only partially wired** between the domain core and the live API/worker.

---

## 1. Not Built Yet

| Requirement / Spec | What is missing | Evidence in codebase |
| --- | --- | --- |
| **R10 — `response_flags × reporter` failure classifier & mechanism-based attribution engine** | No classifier mapping every 5xx/429 by `response_flags × reporter` (`UO`, `UH`, `UT`, `UC`, `URX`, `RL` × `source`/`destination`) to rank multiple candidates and attribute by mechanism rather than recency (required for R2/R10 and Scenarios A, I, J, K, L, variants). | `app/api/routes/replay.py` (lines 200–222) builds all candidates with `corroborated: False, evidence_ids: []` and unconditionally transitions `/incidents/{id}/analyze` to `NEEDS_REVIEW` (`CAUSE_DECLINED`, lines 264–267). |
| **§19 & Scenario R — Fault adapter for `fixtures/agentic/llm-faults.json`** | §19 requires `Reasoning` to ship a **fault adapter** that replays `fixtures/agentic/llm-faults.json` (malformed JSON, invented evidence ID, out-of-policy action, 5× repeated plan). No such adapter exists in `app/`. | `fixtures/official/agentic/llm-faults.json` exists, but zero references to it exist in `app/`; Scenario `R` is quarantined in `app/api/routes/replay.py` (lines 41–49). |
| **Scenarios Q & R — Replayable prompt-injection & faulty-model scenarios** | Both `Q` (prompt injection) and `R` (faulty model) are explicitly blocked/quarantined at the `/replay` API regex (`^(?:[A-P]\|variant-[a-z0-9-]+)$`). Only synthetic unit-test doubles exist, not full fixture playback through the API. | `app/api/routes/replay.py` (lines 41–49) and `docs/RELEASE_CANDIDATE.md` (lines 35–39). |
| **R13 — Platform's own OTel traces, OTel logs, and dead-man's switch** | The platform exposes Prometheus `/metrics` and 3 self-alerts, but emits **no OTel traces** (no span per stage, tool call, or LLM call), **no OTel-exported logs**, and has **no dead-man's switch** alert rule. | `app/adapters/telemetry/self_metrics.py`, `app/worker/observer.py`, `infra/prometheus/self-alerts.yml`. |
| **R11 — Runtime Git PR Saga execution (wired to API/worker)** | `GitSandbox` (`app/adapters/git_remediation/sandbox.py`) and `remediate_saga.py` (`app/core/stages/remediate_saga.py`) exist as standalone modules with unit tests, **but are not wired into the API or worker**. The active worker only executes `SimulatedCluster` file rollbacks. | `app/worker/runner.py` (lines 57–81) and `docs/RELEASE_CANDIDATE.md` (lines 40–42). |

---

## 2. Partially Implemented

| Requirement / Spec | What is built | What is missing / incomplete |
| --- | --- | --- |
| **R1 & R8 — Observe / 72h SLO evaluator** | Core domain implements edge SLI, 3 configurable exclusions + counterfactuals, 30-day budget, 4-tier burn ladder, 72h reset-aware counters, scrape-gap detection, latency/per-merchant SLIs, low-traffic guard, and OpenSLO/Prometheus YAML export (`app/core/stages/observe.py`, `app/core/stages/observe_72h.py`, `app/core/policies/burn_ladder.py`). | 1. `/replay` detection (`app/api/routes/replay.py`, lines 58–95) **only evaluates request-level observations** (`if not scoped: continue`), so metric-only advanced scenarios (**I–P** and variants) return `"evaluation_gap": "No request-level observations; metric-only evaluation pending"` and create no incidents.<br>2. `/replay` checks `slo.sli_value >= config.objective` instead of the multi-window burn-rate ladder, and does not trigger on single-pod CrashLoopBackOff (**E**), latency-only gray failure (**N**), or alert storms (**O**).<br>3. OpenSLO / Prometheus-rule export functions are not exposed as API endpoints or UI actions. |
| **R2 & R9 — Attribution & Correlation** | `TelemetryCorrelator` (`app/adapters/telemetry/correlator.py`) joins by `trace_id`, `x-request-id`, exemplars, and labels, surfaces orphan CLIENT spans and join gaps. Prometheus/Loki/Tempo live adapters and fixture adapters exist. Manual `POST /incidents/{id}/attribution` works with exact revision matching and evidence checks. | 1. Automated causal attribution in `POST /incidents/{id}/analyze` always declines (`NEEDS_REVIEW`) because no causal corroboration step populates candidate `corroborated`/`evidence_ids` (`app/api/routes/replay.py`, lines 208–267).<br>2. `TelemetryCorrelator` is unit/contract-tested but not invoked in the `/incidents/{id}/analyze` pipeline. |
| **R3 — Blast radius, retry amplification & severity** | Core `app/core/stages/correlate_blast.py` implements directed dependency traversal, retry amplification, `SEV-1`/`SEV-2`/`SEV-3`/`UNATTRIBUTED` severity, and `correlate_alert_storm` (Case O). | `correlate_alert_storm`, `pod_statuses` (Case E), and `slow_routes` (Case N) are not wired into `detect()` in `app/api/routes/replay.py` (line 94). |
| **R4 — Ordered recovery ladder & SafetyChain** | Core `app/core/stages/decide.py` builds ordered plans across all 7 ladder levels; `SafetyChain` (`app/core/policies/safety_chain.py`) implements all 8 Chain-of-Responsibility guards. | `POST /incidents/{id}/plans` (`app/api/routes/commands.py`, lines 233–310) does **not** call `build_recovery_plan`, hard-restricts plans to `action == "roll_back"` only (line 263), and returns `"safety_gate_results": []` (`SafetyChain` is only evaluated later at `POST /incidents/{id}/actions`). |
| **R5 — Idempotent execution & audit trail** | Outbox-backed worker, idempotent replay suppression (`action_replayed`), approval digest binding, and durable receipts exist (`app/api/routes/commands.py` lines 369–420, `app/worker/runner.py`). | Only `roll_back` on `SimulatedCluster` is executable. Note also `app/adapters/git_remediation/simulated.py` (line 4) imports Unix-only `fcntl` (runs in Linux/Docker, not native Windows). |
| **R6 & R12 — Verification & Closure** | Core `app/core/stages/verify.py` separates `cause_removed` vs `symptom_resolved`, checks hold/coverage, and detects metastable retry storms (Case M). `POST /incidents/{id}/verification` and `/closure` enforce verified recovery before `RESOLVED`. | API verification (`app/api/routes/verification.py`, lines 165–176) only runs in `fixture` mode against a second distinct `fixture_run`, hard-requires `after == Decimal(1)` (100% success), and does not pass `retry_amplification` into `verify_recovery()` (so Case M metastable storm detection is not triggered via the API). |
| **R7 — Real OTel Collector pipeline** | `infra/compose/docker-compose.yml` runs real OTel Collector, Prometheus, Loki, and Tempo; `OTelReplayer` (`app/adapters/telemetry/otel_replayer.py`) detects broken `traceparent`, split tail sampler, dropped exemplars, and 90s Collector outage with spooling. | 1. In `infra/collector/otel-collector-config.yaml` (lines 98–102), `prometheus` receiver is defined under `receivers:` but **omitted** from `service.pipelines.metrics.receivers` (only `[otlp]` is enabled).<br>2. `POST /replay` with `telemetry="live"` only exports metrics to the Collector—raw logs and traces are not exported (`app/api/routes/replay.py`, lines 148–150), and advanced cumulative series return `degraded: True` (line 144).<br>3. Collector replay spool is process-local in memory, not persisted. |
| **R15 & R16 — Bounded agent loop & guardrails** | `BoundedReasoning` (`app/adapters/reasoning/bounded.py`), `GeminiTransport` (`app/adapters/reasoning/gemini.py`), 5 external code guardrails (`app/core/policies/guardrails.py`, `app/core/policies/budget_guardrail.py`), trajectory persistence, L0–L3 autonomy, and global kill switch (`PUT /agent/control`) are implemented. | 1. In `app/api/routes/replay.py` (lines 229–232), `BoundedReasoning(transport)` is instantiated with `tools=None` and called with `allowed_tools=()`, so the live API agent loop cannot actually invoke `query_metrics`, `query_logs`, `get_trace`, or `list_changes` tools.<br>2. Approval timeout auto-escalation (§20: *"An approval request that times out escalates"*) is checked for expiry (`expires_at > now`) in `check_action`, but no background job transitions expired `AWAITING_APPROVAL` incidents to `ESCALATED`.<br>3. Live hosted Gemini smoke has not been verified/recorded in CI. |
| **Scenarios A–H & I–R** | All corrected A–H, advanced I–Q, variants, and `llm-faults.json` fixtures are present. Unit/scenario tests verify A–H domain arithmetic & invariants (`tests/scenarios/test_baseline_a_to_h.py`); 26 ordinary bundles run through API/DB ingestion in integration tests. | Full end-to-end scenario-specific outcome assertions (especially for I–R: two changes, delayed effect, change outside Git, DB pool saturation, metastable storm, gray failure, alert storm, blind spot, prompt injection, faulty model) remain incomplete (also noted in `docs/implementation/T02.md`). |
| **§19 — Contract & API tests** | Architecture boundary test (`tests/architecture/test_hexagonal_boundaries.py`) passes and strictly enforces zero external imports in `app/core/`. Telemetry port contract tests pass (`tests/contract/test_telemetry_ports.py`). | 3 contract tests in `tests/contract/test_mandated_api.py` (lines 57–69) remain `@pytest.mark.skip(reason="pending B06/B10")`. |

---

## 3. Built & Verified

| Requirement / Deliverable | Status | Reference |
| --- | --- | --- |
| **Hexagonal Architecture & 10 Ports (§19)** | Built & verified | `app/core/ports/__init__.py`, `tests/architecture/test_hexagonal_boundaries.py` |
| **10-State Lifecycle Machine (§9)** | Built & verified | `app/core/domain/state_machine.py` |
| **14 Mandated API Endpoints (§11–§12)** | Built & verified | `tests/contract/test_mandated_api.py`, `app/api/main.py` |
| **R14 — Learning, Calibration & Post-Incident Review** | Built & verified | `app/api/routes/learning.py`, `app/adapters/reasoning/learning.py` |
| **R17 — Multi-Instance Load-Balanced API & Separate Worker** | Built & verified | `infra/haproxy/haproxy.cfg`, `infra/compose/docker-compose.yml` |
| **Operator UI (React/Vite)** | Built & verified | `web/src/app/App.tsx` (Overview, Topology, Incidents, Plans, Agent Control, Verification, Scenario Lab, Platform Health, Learning/Audit) |
| **Documentation Deliverables (§15 & §19)** | Built & verified | 5 ADRs (`docs/architecture/ADR-001`–`ADR-005`), C4 diagrams (`docs/architecture/C4.md`), `README.md`, `docs/DEMO_RUNBOOK.md`, `docs/RELEASE_CANDIDATE.md` |

---

## 4. Recommended Priority Order to Close Gaps

1. **R10 + R2/R9:** Add a `response_flags × reporter` classifier and causal corroboration engine, wire `TelemetryCorrelator` into `POST /incidents/{id}/analyze`, and pass live read tools into `BoundedReasoning`.
2. **R8 + I–P Detection:** Enable metric-only evaluation in `/replay` `detect()` using `evaluate_observe_stage()` / `evaluate_72h_counters()`, multi-window burn-rate gating, pod-status (Case E), latency-only (Case N), and alert-storm correlation (Case O).
3. **§19 + Scenarios Q & R:** Implement `FaultReasoningAdapter` replaying `fixtures/official/agentic/llm-faults.json` and enable controlled replay for Scenarios `Q` and `R`.
4. **R4 + R11:** Wire `build_recovery_plan()` + `SafetyChain` into `POST /incidents/{id}/plans`, and wire `GitSandbox` + `remediate_saga.py` into the worker for Git-native PR remediation.
5. **R7 + R13:** Add `prometheus` to `service.pipelines.metrics.receivers` in `infra/collector/otel-collector-config.yaml`, add OpenTelemetry tracing/logging spans for stages/tools/LLM calls, and add a dead-man's switch alert rule in `infra/prometheus/self-alerts.yml`.
