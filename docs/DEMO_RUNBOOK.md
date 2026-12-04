# Judge demo and clean-machine reproduction

This is a rehearsal plan, not a record of a completed rehearsal. Use only
synthetic records and isolated infrastructure; never show secrets, authorization
headers or raw adversarial input to judges.

## Clean-machine database

With Docker running, create a **new disposable** local database. If port 5432 or
the container name is in use, stop and select an unused test port/name; do not
replace another database. The password below is deliberately test-only.

```sh
docker run --name mu-release-test-db -d -p 127.0.0.1:5432:5432 -e POSTGRES_USER=ci_test -e POSTGRES_PASSWORD=ci_test_only -e POSTGRES_DB=cha_bagan_test postgres:16-alpine
docker exec mu-release-test-db pg_isready -U ci_test -d cha_bagan_test
```

Wait for pg_isready success. In a separate local ignored environment file or
shell set POSTGRES_URL and POSTGRES_TEST_URL to the following disposable URL
for host-side tools only:

```text
postgresql+psycopg://ci_test:ci_test_only@localhost:5432/cha_bagan_test
```

Example POSIX shell commands (PowerShell uses `$env:NAME = "value"`):

```sh
export POSTGRES_URL=postgresql+psycopg://ci_test:ci_test_only@localhost:5432/cha_bagan_test
export POSTGRES_TEST_URL="$POSTGRES_URL"
uv run alembic upgrade head
uv run alembic upgrade head
uv run python -m app.adapters.storage.schema_check
uv run python -m app.adapters.storage.seed
uv run python -m app.adapters.storage.seed
uv run pytest -q tests/integration/test_replay.py tests/integration/test_postgres_audit_outbox.py tests/integration/test_api.py tests/integration/test_recovery_worker.py tests/integration/test_observer.py
uv run pytest -q tests/integration/test_scenario_matrix.py
```

Do not point Docker containers at localhost for a DB running on the host.
For a simple cross-platform local demo use the host API below with the above
disposable database, rather than exposing database networking. For the full
two-replica stack on Docker Desktop with a host-side DB, configure the DB URL
with the correct host gateway and verify connectivity; the standard Compose
stack also supports a reviewed external Neon URL. Never disable remote TLS.

## Host-side dashboard walkthrough

In the private local .env configure the disposable host POSTGRES_URL, a random
AUTH_SIGNING_SECRET (at least 32 bytes), AUTH_DEMO_ENABLED=true,
REASONING_ADAPTER=rules, REQUIRE_WORKER=false and VITE_API_BASE_URL=http://localhost:8000.
Generate the signing secret locally, do not share it. For example,
`uv run python -c "import secrets; print(secrets.token_hex(32))"` prints a local
secret to copy into .env; never record it in logs or screenshots.

```sh
uv run --env-file .env uvicorn app.api.main:app --host 127.0.0.1 --port 8000
```

In another terminal:

```sh
pnpm --dir web dev
```

Open http://localhost:8000/health/ready and require status ready, then open
http://localhost:5170 and choose platform_engineer. Fixture replay works without
a hosted model key. For observability use the isolated collector/metrics/logs/traces
stack only if those services are running and configured.

## Suggested rehearsal order

| Step | Show | Evidence / stop rule |
| --- | --- | --- |
| 1 | Overview and SLO configuration | Use real API values. Empty history is not a healthy measurement. |
| 2 | Scenario Lab, corrected A | Select a fresh stable run ID; replay the same ID to demonstrate persistence, not a second effect. |
| 3 | Incident detail, requests and configuration diff | Inspect actual evidence; keep unsupported cause hypotheses unconfirmed. |
| 4 | Recovery plan and exact approval | Show role separation and digest/version binding. Never execute on an unseeded simulator or live target. |
| 5 | Verification and human closure | Only if a separately seeded test run provides actual later fixture evidence, sufficient coverage and hold. Otherwise demonstrate refusal. |
| 6 | Agent control and platform health | Show stop/refusal and audit, not a promise to undo an in-flight effect. |
| 7 | Learning/audit and extension evidence | Explain configured-off modules and show recorded CI evidence; do not fabricate a live model, chain receipt or percentage. |
| 8 | In-app notifications | SENT means available in app, not external delivery. Telegram default-off; see B18 for isolated opt-in after approval. |

For a reproducible authorized recovery demonstration, use the existing isolated
PostgreSQL integration test `tests/integration/test_recovery_worker.py` and its
actual output. It seeds a file simulator and verifies a real worker crash/restart
boundary; it does not execute a live Git PR. The B15 and T04 tests provide
separately labeled progressive and cross-extension fixture evidence.

## Fallbacks

- Authentication fails: verify /health/ready, ensure the private signing secret
  is present and identical across API replicas, ensure demo auth is explicitly
  enabled only on loopback, and select the role again. Never print a bearer token.
- Gemini unavailable: use rules mode and explain the degraded/uncorroborated
  outcome. Do not invent provider results.
- Missing DB/telemetry: show the unavailable state and pre-recorded actual CI
  evidence instead of swapping to mock mode without disclosure.
- No proven recovery: stop at review/verification and explain the pending evidence.
- Before the demo, shut down other writers and keep optional flags false.
  Remove only the disposable test container when no longer required:
  `docker rm -f mu-release-test-db`. Never delete the existing Neon database.

## Rehearsal record (human to fill)

Workstation / commit / readiness / fixture run ID / observed results / problems /
reviewer / date: **pending**. Do not enter secrets. See [freeze checklist](RELEASE_FREEZE.md).
