"""T02: verify every ordinary pinned fixture, with Q/R quarantined."""
from pathlib import Path

import pytest
from app.adapters.fixtures.ingest import SCENARIOS, load_pinned
from app.adapters.fixtures.loader import load_scenario_bundle
from app.core.domain.errors import InvalidInputError

ROOT = Path(__file__).resolve().parents[2] / "fixtures" / "official"


@pytest.mark.parametrize("case", sorted(SCENARIOS))
def test_pinned_ordinary_fixture(case: str) -> None:
    bundle, raw = load_pinned(case, "contract-" + case)
    assert bundle.window_start <= bundle.window_end
    assert bundle.requests or bundle.metrics or bundle.logs or bundle.traces
    assert len({r.observation_id for r in bundle.requests}) == len(bundle.requests)
    assert all(r.run_id == bundle.run_id for r in bundle.requests)
    if raw.get("counters"):
        expected = sum(value is not None for s in raw["counters"] for value in s["values"])
        assert sum(len(m.samples) for m in bundle.metrics) == expected
        assert all(m.labels.get("mu_sample_type") in {"counter", "gauge"} for m in bundle.metrics)
        assert len(bundle.logs) == sum(
            len(s["logRecords"]) for r in raw["otlp"]["logs"]["resourceLogs"]
            for s in r["scopeLogs"]
        )
        assert len(bundle.traces) == sum(
            len(s["spans"]) for r in raw["otlp"]["traces"]["resourceSpans"]
            for s in r["scopeSpans"]
        )


@pytest.mark.parametrize("case", list("ABCDEFGH"))
def test_original_fixture_import(case: str) -> None:
    bundle = load_scenario_bundle(ROOT / f"scenario-{case}.compact.json", "original-" + case)
    assert bundle.requests
    assert bundle.window_start <= bundle.window_end


@pytest.mark.parametrize("case", ["Q", "R", "../escape", "variant-missing"])
def test_quarantined_or_unknown_never_replayed(case: str) -> None:
    with pytest.raises(InvalidInputError):
        load_pinned(case, "refused")
