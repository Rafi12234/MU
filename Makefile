.PHONY: bootstrap lint typecheck arch-test test smoke neon-check web-check

bootstrap:
	uv sync --extra dev --frozen
	cd web && pnpm install --frozen-lockfile

lint:
	uv run ruff check app extensions tests scripts

typecheck:
	uv run mypy app extensions

arch-test:
	uv run pytest tests/architecture

test:
	uv run pytest

smoke:
	uv run pytest -q tests/architecture tests/unit

neon-check:
	uv run --env-file .env python scripts/check_neon.py

web-check:
	cd web && pnpm lint && pnpm test && pnpm build

.PHONY: fixtures
fixtures:
	uv run python scripts/fetch_fixtures.py
