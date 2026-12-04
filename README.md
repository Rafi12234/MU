# CHA-BAGAN OPS AI

Incident commander for fictional Kolapata Pay. S00 foundation only; no recovery, AI or telemetry processing is claimed implemented yet. See [documentation](docs/README.md) and [implementation pipeline](docs/IMPLEMENTATION_PIPELINE.md).

## Local setup

Use Python 3.12, uv, Node 22, pnpm 10 and Docker Compose (optional for the API replica skeleton).

```sh
cp .env.example .env
make bootstrap
make lint typecheck test web-check
uv run --env-file .env uvicorn app.api.main:app --port 8000
```

In a separate terminal: `pnpm --dir web dev`. The UI is a foundation placeholder only; F01/F06 will implement live views.

API process liveness: `GET /health/live`. It does not claim database readiness. The optional two-replica HAProxy skeleton starts with `docker compose -f infra/compose/docker-compose.yml up --build`; health-aware dependency readiness, worker and real Collector/backends follow later chunks.

## Existing Neon database

Set POSTGRES_URL in your ignored local .env to the existing Neon connection string (TLS enabled). Run `make neon-check` for a read-only SELECT 1; never paste your real URL into GitHub. Do not run initial CREATE TABLE migrations against the populated database. B02 must compare the existing schema and establish the Alembic baseline. Use a separate test database, not the existing Neon data, for destructive tests. No real Gemini call or database access is needed for S00 tests.

Reference stack and lockfiles: Rafi12234/MU-Hackathon-2026 dev commit d007dae97530b60ffc41e9258743848d2307d626. Q-011 and extensions remain disabled by default. See [S00 scope](docs/S00_BOOTSTRAP.md).
