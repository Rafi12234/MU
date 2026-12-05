"""Pinned advanced scenario measurements; not a claim of end-to-end acceptance."""
import pytest
from app.adapters.fixtures.ingest import load_pinned
from app.core.stages.advanced_evidence import diagnostics


@pytest.mark.parametrize(("case", "overflow", "genuine"), [
    ("I", True, False),
    ("J", False, False),
    ("K", False, True),
    ("L", False, True),
    ("M", True, True),
    ("N", False, False),
    ("O", True, False),
    ("P", True, False),
])
def test_pinned_advanced_measurements(case: str, overflow: bool, genuine: bool) -> None:
    bundle, _ = load_pinned(case, "phase40-" + case)
    report = diagnostics(bundle.metrics, bundle.window_end)
    pair = next(s for s in report["signals"]
                if s["source"] == "payments-api" and s["destination"] == "ledger-service")
    assert (pair["source_overflow_503"] > 0) is overflow
    assert (pair["matched_genuine_503"] > 0) is genuine
    assert pair["paired_minutes"] > 0
    assert report["gap_intervals"] > 0
    assert all(not row["eligibility_proven"] for row in report["availability_observed"])
    if case == "N":
        row = next(r for r in report["latency_observed"]
                   if r["service"] == "payments-api" and r["bound_ms"] == 300)
        assert row["covered_minutes"] == 5
        assert row["slow_fraction"] > 0.05
