# CHA-BAGAN OPS AI

Hackathon incident commander for fictional Kolapata Pay. This repository contains an
authenticated FastAPI/PostgreSQL backend, React dashboard, pinned fixture replay,
deterministic safety and approval policies, a scoped fixture recovery worker, and
a local observability stack. The optional Digital Twin, checkpoint, offline RL/FL
and blockchain foundations have dedicated tests, but are **disabled by default**.

**Release status:** candidate, not frozen or fully accepted. See the
[release candidate report](docs/RELEASE_CANDIDATE.md) for verified evidence and
limitations, [demo runbook](docs/DEMO_RUNBOOK.md) for the judge rehearsal, and
[acceptance checklist](docs/ACCEPTANCE.md) for outstanding requirements.

## Quick start (isolated synthetic demo)

Requirements: Git, Python 3.12, uv, Node.js 22, pnpm 10, Docker Compose v2.
Run the following from the repository root. Never use a production database.

```sh
git clone https://github.com/Rafi12234/MU.git
cd MU
cp .env.example .env
uv sync --extra dev --frozen
pnpm --dir web install --frozen-lockfile
uv run python scripts/fetch_fixtures.py
```

Fixture import downloads the reviewed pinned data and verifies Git blob IDs and
sizes. It deliberately refuses to replace an existing fixtures/official directory.
Do not feed the quarantined Q/R inputs to a model.

### Database and private configuration

For an existing Neon demo database, set POSTGRES_URL in the ignored local .env and
run the read-only schema check. Do not create, stamp, reseed or migrate an existing
database without explicit catalog review and approval.

```sh
uv run --env-file .env python -m app.adapters.storage.schema_check
```

For a fresh disposable local database, the exact commands are in the
[clean-machine guide](docs/DEMO_RUNBOOK.md#clean-machine-database).
Use only that disposable database for migration and regression testing.

Set a private AUTH_SIGNING_SECRET of at least 32 bytes, AUTH_DEMO_ENABLED=true
**only for the isolated loopback demo**, REASONING_ADAPTER=rules for the offline
fixture walkthrough, and a unique local Grafana password. Leave REQUIRE_WORKER=false
for a read-only walkthrough. Keep all optional feature flags off. The Gemini
adapter is available with separately configured authorized credentials; no key
is required for the rules replay.

### Start the application

```sh
docker compose --env-file .env -f infra/compose/docker-compose.yml up -d --build api-1 api-2 lb collector metrics logs traces grafana observer
docker compose --env-file .env -f infra/compose/docker-compose.yml ps
pnpm --dir web dev
```

The frontend is served separately by Vite (not by Compose). Open the dashboard
and select the demo role only after readiness succeeds.

| Service | Local URL |
| --- | --- |
| Dashboard | http://localhost:5170 |
| API docs | http://localhost:8000/docs |
| API liveness | http://localhost:8000/health/live |
| API readiness | http://localhost:8000/health/ready |
| Grafana | http://localhost:3000 |
| Prometheus | http://localhost:9090 |

Liveness does not prove PostgreSQL readiness. Role tokens expire after one hour;
switch roles again after refreshing. For the controlled recovery path, a worker
must have a deliberately seeded, isolated simulator state file at its configured
container path. No live Kubernetes/Git writes are supported by the active worker.
Do not enable an unseeded worker merely to demonstrate success.

### Tests and verification

```sh
uv run ruff check app extensions tests scripts
uv run mypy app extensions
uv run pytest -q
pnpm --dir web lint
pnpm --dir web test
pnpm --dir web build
docker compose --env-file .env -f infra/compose/docker-compose.yml config --quiet
```

Tests requiring PostgreSQL are skipped without a dedicated local
POSTGRES_TEST_URL. For complete CI coverage, use the repository workflows
and the [release evidence](docs/RELEASE_CANDIDATE.md). The optional extension
dependencies can be installed for testing with
`uv sync --extra dev --extra extensions --frozen`; this does not activate them.

## Architecture and documentation

- [Documentation index](docs/README.md), [39-step pipeline](docs/IMPLEMENTATION_PIPELINE.md)
  and [runtime workflow](docs/WORKFLOW.md).
- [Actual architecture and ADRs](docs/implementation/R01.md),
  [technical documentation](docs/TECHNICAL_DOCUMENTATION.md),
  [security self-assessment](docs/SECURITY_SELF_ASSESSMENT.md).
- [Core acceptance coverage](docs/implementation/T02.md),
  [chaos tests](docs/implementation/T03.md), [extension regression](docs/implementation/T04_WIP.md).
- [Release candidate](docs/RELEASE_CANDIDATE.md), [human freeze checklist](docs/RELEASE_FREEZE.md).

## Scope and safety

No production credentials, public demo authentication, automatic external
infrastructure mutation, approved active learning model or live blockchain
integration is claimed. Q-011 and the five extensions remain off. Telegram is an optional notify-only adapter, default-off; see [B18 setup](docs/implementation/B18_WIP.md).
Missing evidence is not recovery. CI success is not full R1–R17/A–R acceptance.
