from dataclasses import replace
from pathlib import Path

import pytest
from extensions.federation.coordinator import run_round
from extensions.federation.model import SCHEMA, TEAMS, Model, Update, aggregate
from extensions.learning.q_policy import Policy, State, Transition


def test_reward_changes_ranking_and_mask() -> None:
    state = State("pool_overflow", "high", "complete", "low", "single")
    permitted = ("circuit_break", "roll_back")
    policy = Policy()
    failed = Transition(state, "circuit_break", "failed", state, True, "sim-1",
                        permitted, permitted, verified=True)
    assert policy.rank(state, permitted)[0] == "circuit_break"
    assert policy.update(failed) == -4
    assert policy.update(replace(failed, action="roll_back", outcome="recovery")) == 4
    assert policy.rank(state, permitted)[0] == "roll_back"
    assert policy.rank(state, ("circuit_break",)) == ("escalate", "circuit_break")
    assert policy.rank(replace(state, evidence="incomplete"), permitted) == ("escalate",)
    assert policy.update(replace(failed, source="observed", human_adjudicated=False)) is None
    with pytest.raises(ValueError, match="blocked"):
        policy.update(replace(failed, permitted=()))


def test_fedavg_weighting_and_quorum() -> None:
    base = Model.initial()
    models = [Model(tuple(tuple(float(i) for _ in row) for row in base.coef),
                    tuple(float(i) for _ in base.intercept)) for i in (1, 2, 3)]
    updates = tuple(Update(team, 1, SCHEMA, base.digest(), n, model)
                    for team, n, model in zip(TEAMS, (100, 200, 300), models, strict=True))
    result = aggregate(base, 1, updates)
    assert all(x == pytest.approx(14 / 6) for x in result.flat())
    for invalid in (updates[:2], (updates[0], updates[0], updates[2]),
                    (replace(updates[0], round_number=2), *updates[1:]),
                    (replace(updates[0], samples=0), *updates[1:])):
        with pytest.raises(ValueError):
            aggregate(base, 1, invalid)


def test_real_three_client_round() -> None:
    pytest.importorskip("sklearn")
    pytest.importorskip("numpy")
    base = Model.initial()
    candidate, report = run_round(base, 1)
    assert candidate.digest() != base.digest()
    assert report["federated"]["samples"] == 180
    assert all(t["training_samples"] == 300 for t in report["teams"])
    assert report["promoted"] is False


def test_twin_training_holdout() -> None:
    pytest.importorskip("simpy")
    from extensions.learning.environment import train_and_evaluate

    policy, report = train_and_evaluate()
    assert policy.q
    assert not set(report["training_seeds"]) & set(report["holdout_seeds"])
    assert report["baseline"]["episodes"] == report["learned"]["episodes"] == 6
    assert report["promoted"] is False


def test_candidate_artifact_integrity(tmp_path: Path) -> None:
    from extensions.learning.artifacts import read_candidate, save_candidate

    report = {"synthetic_only": True, "promoted": False, "eligible_for_review": False}
    digest = save_candidate(tmp_path, "rl", {"state": {"escalate": 1.0}}, report)
    assert read_candidate(tmp_path, digest)["evaluation"] == report
    assert save_candidate(tmp_path, "rl", {"state": {"escalate": 1.0}}, report) == digest
    (tmp_path / (digest + ".json")).write_text("{}")
    with pytest.raises(ValueError, match="digest mismatch"):
        read_candidate(tmp_path, digest)
