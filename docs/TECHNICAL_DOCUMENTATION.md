# CHA-BAGAN OPS AI — Technical documentation (R02)

## Scope and evidence baseline

This assessment describes the actual Phase 30 tree at `17cff7faf114a8ea95225f3e048a9b637d5296fd` in this repository only. It is not a release certification or a claim of all R1–R17 acceptance. Application version 0.1.0; Python 3.12, Node 22, pnpm 10, PostgreSQL 16 (CI), FastAPI, React 19/Vite 5.4.21, SQLAlchemy/psycopg, Google GenAI SDK, Docker Compose, HAProxy, OpenTelemetry Collector, Prometheus, Loki, Tempo and Grafana. Exact resolved Python and frontend dependencies are in [uv.lock](../uv.lock) and [pnpm-lock.yaml](../web/pnpm-lock.yaml). Production payment workloads are not connected.

## Deployment and data flow

See [C4 context and container diagrams](architecture/C4.md) and [five ADRs](implementation/R01.md). Two authenticated API replicas behind HAProxy share PostgreSQL; a separate worker processes transactional queued actions, and an independent observer records health transitions. The React operator UI reads typed API projections. Pinned fixtures are verified and normalized before persistence; ordinary A–P and ten advanced variants can be replayed with stable run identities. The telemetry stack accepts synthetic metrics/logs/traces and offers bounded query adapters; the application currently exports baseline replay metrics only. Advanced cumulative metrics and nested OTLP are retained locally, not claimed as complete live evaluation.

The reasoning boundary supplies selected sanitized evidence to the configurable Gemini or rules adapter. Gemini provides hypotheses, not trusted corroboration or authority. Store-backed evidence and deterministic policy constrain proposals, and unproven attribution goes to review. Human-approved exact rollback is executed only in the seeded file simulator; the isolated Git sandbox is a separate foundation, not live GitOps. Verification requires later independent fixture observations and human closure. Correction memory is advisory, with explicit calibration denominators. Audit JSON/JSONL and browser print use the same privacy-filtered recorded projection.

## Requirements traceability and outstanding gaps

| Requirement | Existing implementation / evidence | Acceptance gap |
| --- | --- | --- |
| R1/R8 | [SLI/SLO](B01_SLI_SLO.md), stored request-outcome evaluation, burn policy tests | Full paired rolling windows, metric-only advanced cases and 30-day live budget not proven |
| R2/R9/R10 | [bounded reasoning](implementation/B08.md), [change evidence](implementation/B09.md), [replay](implementation/B14.md) | Full causal attribution A–R and live four-source polling not proven |
| R3/R4 | [blast radius](B03_BLAST_RADIUS.md), [recovery safety](B04_SAFETY_RECOVERY.md), exact approval flow | All scenario outcomes and automatic ordered recovery ladder not proven |
| R5/R11 | [Git sandbox](implementation/B09.md), [worker](implementation/B10.md) | Live controller/PR/CI/sync saga and compensation not accepted |
| R6/R12 | Independent later fixture evidence and authorized closure | Live measured recovery and all mechanism-specific verification not accepted |
| R7/R13/R17 | [telemetry](B07_TELEMETRY.md), [observer](implementation/B12.md), [chaos](implementation/T03.md) | Persistent collector spool and full live controller/stage instrumentation incomplete |
| R14/R15/R16 | [feedback](implementation/B11.md), [bounded agent](implementation/B08.md), [guards](B05_GUARDRAILS.md) | Actual Gemini account smoke, official Q/R playback and complete rejection history not evidenced in CI |

## Recorded verification

[CI run 79](https://github.com/Rafi12234/MU/actions/runs/47416049140) succeeded on the baseline commit. Counts below are observed from its logs, not estimates. The suites overlap and must not be added as a unique test total.

| Job | Observed evidence |
| --- | --- |
| backend | Ruff, MyPy, fixture fetch, Compose config passed; 138 pytest passed, 38 skipped |
| postgres-integration | Alembic twice, schema check, seed twice; 9 integration tests passed (4 warnings); 26 scenario matrix tests passed; API-2 served shared DB/auth 10.04s after API-1 kill and both replicas ready after restart |
| frontend | Lint and production build passed; 6 test files, 11 tests passed |
| telemetry-smoke | Synthetic metric/log/trace readback, collector stop/restart and duplicate suppression (4.67s), Grafana dashboard and three data sources, Prometheus three-rule validation/tests passed |

CI uses isolated credentials and services; no hosted Neon mutations or real Google service outage were exercised. T02 quarantines Q/R from normal replay; its synthetic transport faults are not complete official Q/R playback. See [T02](implementation/T02.md) and [T03](implementation/T03.md) for limits, including process-local buffering and simulator-only exactly-once receipt scope.

## Reproduction and release constraints

Use Python 3.12, uv, Node 22, pnpm 10 and Docker; copy .env.example to ignored .env and supply private keys locally. Follow the exact commands in [.github/workflows/ci.yml](../.github/workflows/ci.yml) using an isolated PostgreSQL database, not hosted production data. On existing Neon, follow [B02's read-only schema comparison and explicit baseline review](B02_POSTGRES.md); never run initial migration blindly. Configure Gemini only with approved private credentials and synthetic evidence. Use loopback demo endpoints, explicit fixture simulator initialization, and least privilege. Default extensions and Telegram remain off in [config](../config/extensions.yaml).

## Gate decision

R02 documents the tested core and limitations; it does not close G5. The [serial pipeline](IMPLEMENTATION_PIPELINE.md) requires mandatory regression/acceptance before B15 and P1 integration. Block progression to Phase 32–35 until the remaining core gaps have explicit test evidence, especially official Q/R playback, scenario-specific causal and outcome assertions, metric-only evaluation, and required live replay/recovery scope. Do not turn placeholders into reported working features. Record a new evidence commit and CI run when those gates are actually satisfied. R03 final reproduction and H05 freeze remain future work.
