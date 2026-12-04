# S00 — bootstrap implementation

Scope: repository structure, locked Python and frontend dependencies from reference dev commit d007dae97530b60ffc41e9258743848d2307d626, local environment template, FastAPI liveness, frontend placeholder, CI, import boundaries, and a two-replica Compose skeleton. Neon is external; optional read-only probe, no migrations. No credential or secret committed. B02 owns database baseline and repositories; B06/B10 own readiness/worker; B07 owns actual telemetry; F01 owns UI shell. Do not claim completion of those chunks.

Run make bootstrap, make lint typecheck test web-check, and docker compose config. CI runs backend and frontend checks on the staging branch before promotion to main. Real Neon connectivity requires the user's private local .env; it is not implied by liveness. Q-011 default-off configuration is present, not implemented.
