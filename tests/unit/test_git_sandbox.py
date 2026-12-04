"""Actual local Git commits; no network or production repository."""
from pathlib import Path

import pytest
from app.adapters.git_remediation.sandbox import GitSandbox, replace_scalar

MANIFEST = """kind: Deployment
metadata:
  name: payments
spec:
  replicas: 1 # concurrent setting stays
  strategy: RollingUpdate
"""


def test_exact_scalar_and_concurrent_edit_refusal() -> None:
    result = replace_scalar(MANIFEST, "spec.replicas", "1", "3", "Deployment/payments")
    assert result == MANIFEST.replace("replicas: 1", "replicas: 3")
    with pytest.raises(ValueError, match="Concurrent"):
        replace_scalar(MANIFEST, "spec.replicas", "2", "3", "Deployment/payments")


def test_real_git_proposal_gate(tmp_path: Path) -> None:
    repo = GitSandbox.create(tmp_path / "repo")
    path = repo.root / "deployment.yaml"
    path.write_text(MANIFEST)
    repo.git("add", "deployment.yaml")
    repo.git("commit", "-m", "initial")
    base = repo.git("rev-parse", "HEAD").strip()
    proposal = repo.prepare(
        key="test", path="deployment.yaml", field="spec.replicas",
        current="1", previous="3", target="Deployment/payments", expected_base=base,
    )
    assert path.read_text() == MANIFEST
    with pytest.raises(ValueError, match="CI"):
        repo.merge(proposal, approved_digest=proposal.digest, ci_commit=proposal.commit,
                   ci_passed=False, sync_window_open=True)
    with pytest.raises(ValueError, match="digest"):
        repo.merge(proposal, approved_digest="wrong", ci_commit=proposal.commit,
                   ci_passed=True, sync_window_open=True)
    assert repo.merge(
        proposal, approved_digest=proposal.digest, ci_commit=proposal.commit,
        ci_passed=True, sync_window_open=True,
    ) == proposal.commit
    assert path.read_text() == MANIFEST.replace("replicas: 1", "replicas: 3")
