"""Mechanism-specific pinned attribution; no source overflow means no rollback claim."""
from typing import Any

import pytest
from app.adapters.fixtures.ingest import load_pinned
from app.adapters.reasoning.corroboration import rank_pool_candidates, unique_best


def candidates(case: str) -> tuple[Any, list[dict[str, Any]]]:
    bundle, _ = load_pinned(case, "phase42-proof")
    rows = [{
        "id": r.revision_id, "object_kind": r.object_kind, "object_name": r.object_name,
        "field": r.field_path, "source_type": r.source.value,
        "previous_value": r.previous_value, "current_value": r.current_value,
        "effective_at": r.effective_sync_at, "committed_at": r.committed_at, "author": r.author,
    } for r in bundle.revisions]
    return bundle, rows


@pytest.mark.parametrize(("case", "suffix"), [
    ("A", "maxConnections"), ("I", "http1MaxPendingRequests"), ("O", "maxConnections"),
])
def test_pinned_overflow_mechanism(case: str, suffix: str) -> None:
    bundle, rows = candidates(case)
    proof = unique_best(rank_pool_candidates(bundle, "payments-api", rows))
    assert proof is not None
    row = next(r for r in rows if r["id"] == proof.revision_id)
    assert row["object_name"] == "ledger-service" and row["field"].endswith(suffix)
    assert len(proof.evidence_ids) >= 4


@pytest.mark.parametrize("case", ["J", "K", "L", "M", "N", "P"])
def test_no_false_pool_attribution(case: str) -> None:
    bundle, rows = candidates(case)
    assert unique_best(rank_pool_candidates(bundle, "payments-api", rows)) is None
