from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from extensions.checkpoints.policy import Checkpoint, Observation, compensation_allowed, next_step
from extensions.twin.simulator import Candidate, Snapshot, compare


def snapshot() -> Snapshot:
    return Snapshot("snap", "rev1", "ledger/route", 40, 2, 4, 30, 0.2, 1.0,
                    horizon_seconds=20, seeds=(11, 23))


def candidate(s: Snapshot, value: int = 25) -> Candidate:
    return Candidate(s.digest(), s.target_revision, s.target, "connections", value)


def test_snapshot_binding_and_copy() -> None:
    s = snapshot()
    c = candidate(s)
    assert c.apply(s).connections == 25 and s.connections == 2
    with pytest.raises(ValueError, match="bind"):
        c.apply(replace(s, target_revision="rev2"))
    with pytest.raises(ValueError, match="Positive capacity"):
        candidate(s, 0).apply(s)
    with pytest.raises(ValueError, match="must change"):
        candidate(s, s.connections).apply(s)
    assert candidate(s).digest() != candidate(s, 26).digest()
    with pytest.raises(ValueError, match="disabled"):
        compare(s, c)


def test_same_load_model_and_risk() -> None:
    pytest.importorskip("simpy")
    s = snapshot()
    report = compare(s, candidate(s), enabled=True, max_error_rate=0.1)
    assert report == compare(s, candidate(s), enabled=True, max_error_rate=0.1)
    assert all(b.requests == c.requests and c.failed < b.failed
               for b, c in zip(report.baseline, report.candidate, strict=True))
    assert report.verdict == "PASS"
    risky = replace(s, downstream_capacity=1)
    assert compare(risky, candidate(risky), enabled=True).verdict == "RISK"
    assumed = replace(s, assumptions=("service time guessed",))
    assert compare(assumed, candidate(assumed), enabled=True).verdict == "INCONCLUSIVE"


def test_checkpoint_requires_observed_hold_and_exact_scope() -> None:
    now = datetime.now(UTC)
    cp = Checkpoint("cp", "act", "ledger", "route-a", "v1", "v2", "a", "ref", True,
                    now + timedelta(minutes=5))
    obs = Observation("v2", True, True, True, True, True, True)

    def check(o: Observation, *, kill: bool = False, approval: str | None = "b") -> str:
        return next_step(cp, o, now=now, kill_switch=kill, next_scope="route-b",
                         next_digest="b", approved_digest=approval)

    assert check(obs) == "EXPAND"
    assert check(replace(obs, effect_reconciled=False)) == "RECONCILE"
    assert check(replace(obs, current_revision="human-edit")) == "ESCALATE"
    assert check(replace(obs, hold_complete=False)) == "HOLD"
    assert check(replace(obs, symptom_resolved=False)) == "HOLD"
    assert check(obs, kill=True) == "HOLD"
    assert check(obs, approval=None) == "HOLD"
    assert compensation_allowed(cp, obs, now=now, kill_switch=False, previous_state_safe=True,
                                git_managed=False, authorized_undo=True)
    assert not compensation_allowed(cp, replace(obs, current_revision="human-edit"), now=now,
                                    kill_switch=False, previous_state_safe=True,
                                    git_managed=False, authorized_undo=True)
    assert not compensation_allowed(cp, obs, now=now, kill_switch=False,
                                    previous_state_safe=True, git_managed=True,
                                    authorized_undo=True)
