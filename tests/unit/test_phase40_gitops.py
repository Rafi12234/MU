"""GitHub/Argo REST contract regression. HTTP doubles only; no external mutations."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from app.adapters.git_remediation.config import GitOpsConfig
from app.adapters.git_remediation.github_saga import GitHubSaga, scoped_change
from app.adapters.storage.postgres import Database
from app.adapters.storage.repositories import Repositories
from app.api.main import create_app
from app.core.domain.enums import IdempotencyClass, LadderLevel, Reversibility
from app.core.domain.models import RemediationAction
from app.worker.runner import Worker
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.engine import make_url

BASE, HEAD, MERGE = "a"*40, "b"*40, "c"*40
PATH = "manifests/demo.yaml"
REPOSITORY = "example-org/isolated-demo"
NAMESPACE = "mu-demo-test"
ORIGINAL = (
    "apiVersion: apps/v1\nkind: Deployment\nmetadata:\n"
    "  name: payments-api\n  namespace: mu-demo-test\n"
    "spec:\n  replicas: 1 # incident\n  revisionHistoryLimit: 10\n"
)
UPDATED = ORIGINAL.replace("replicas: 1", "replicas: 3")
CONFIG = GitOpsConfig(REPOSITORY, PATH, "Deployment/payments-api", (7,),
                      "https://argo.example.invalid", "demo", NAMESPACE)


def action() -> RemediationAction:
    return RemediationAction(
        "ACT-git", LadderLevel.ROLL_BACK, "roll_back", CONFIG.target,
        {"field": "spec.replicas", "current_value": "1", "previous_value": "3",
         "revision_id": "REV-git",
         "gitops": CONFIG.bind({"source_type": "git", "repository": REPOSITORY,
                               "path": PATH, "commit_sha": BASE, "controller_type": "argocd"},
                              CONFIG.target)["gitops"]},
        IdempotencyClass.NON_IDEMPOTENT, Reversibility.PARTIALLY_REVERSIBLE,
        ("payments-api",), idempotency_key="idem-phase40",
    )


class Forge:
    """Strict expected API shape and a durable stand-in for remote refs and PR state."""

    def __init__(self) -> None:
        self.main = BASE
        self.branch: str | None = None
        self.opened = self.merged = self.closed = False
        self.protected = True
        self.ci = "in_progress"
        self.window = True
        self.sync = False
        self.live = ORIGINAL
        self.writes: list[str] = []
        self.proposal = ""
        self.name = "mu/recovery-" + hashlib.sha256(
            b"idem-phase40"
        ).hexdigest()[:24]

    def pr(self) -> dict[str, Any]:
        return {
            "number": 4, "state": "closed" if self.merged or self.closed else "open",
            "merged": self.merged, "merge_commit_sha": MERGE if self.merged else None,
            "mergeable": True, "mergeable_state": "clean",
            "head": {"sha": HEAD, "ref": self.name, "repo": {"full_name": REPOSITORY}},
            "base": {"ref": "main", "repo": {"full_name": REPOSITORY}},
        }

    def github(self, req: httpx.Request) -> httpx.Response:
        assert req.url.host == "api.github.com"
        path = req.url.path.removeprefix("/repos/" + REPOSITORY)
        method = req.method
        body = json.loads(req.content) if req.content else {}
        if method != "GET":
            self.writes.append(method + " " + path)
        if path == "/git/ref/heads/main":
            return httpx.Response(200, json={"object": {"sha": self.main}})
        if path == "/git/ref/heads/" + self.name:
            return (httpx.Response(200, json={"object": {"sha": self.branch}})
                    if self.branch else httpx.Response(404))
        if path == "/branches/main/protection":
            return httpx.Response(200, json={
                "required_status_checks": {"strict": self.protected, "contexts": ["test"]},
                "enforce_admins": {"enabled": True},
                "allow_force_pushes": {"enabled": False},
            })
        if path == "/contents/" + PATH:
            value = ORIGINAL if req.url.params["ref"] == BASE else self.proposal
            return httpx.Response(200, json={"type": "file", "encoding": "base64",
                "size": len(value), "content": base64.b64encode(value.encode()).decode()})
        if path.startswith("/git/commits/"):
            return httpx.Response(200, json={"tree": {"sha": "d"*40}})
        if path.startswith("/git/trees/"):
            return httpx.Response(200, json={"truncated": False,
                "tree": [{"path": PATH, "type": "blob", "mode": "100644"}]})
        if path == "/git/blobs" and method == "POST":
            self.proposal = base64.b64decode(body["content"]).decode()
            assert self.proposal == UPDATED
            return httpx.Response(201, json={"sha": "e"*40})
        if path == "/git/trees" and method == "POST":
            assert len(body["tree"]) == 1 and body["tree"][0]["path"] == PATH
            return httpx.Response(201, json={"sha": "f"*40})
        if path == "/git/commits" and method == "POST":
            assert body["parents"] == [BASE]
            return httpx.Response(201, json={"sha": HEAD})
        if path == "/git/refs" and method == "POST":
            assert body == {"ref": "refs/heads/" + self.name, "sha": HEAD}
            assert self.branch is None
            self.branch = HEAD
            return httpx.Response(201, json={})
        if path == "/commits/" + HEAD:
            return httpx.Response(200, json={"parents": [{"sha": BASE}],
                "files": [{"filename": PATH, "status": "modified"}]})
        if path == "/commits/" + MERGE:
            return httpx.Response(200, json={"parents": [{"sha": BASE}, {"sha": HEAD}]})
        if path == "/pulls":
            if method == "GET":
                return httpx.Response(200, json=[self.pr()] if self.opened else [])
            assert body["head"] == self.name and body["base"] == "main"
            assert not self.opened
            self.opened = True
            return httpx.Response(201, json=self.pr())
        if path == "/pulls/4":
            if method == "PATCH":
                assert body == {"state": "closed"} and not self.merged
                self.closed = True
            return httpx.Response(200, json=self.pr())
        if path == "/actions/workflows/7/runs":
            assert req.url.params["head_sha"] == HEAD
            return httpx.Response(200, json={"workflow_runs": [{
                "head_sha": HEAD, "head_branch": self.name, "event": "push",
                "workflow_id": 7, "run_number": 1, "run_attempt": 1, "id": 27,
                "status": "in_progress" if self.ci == "in_progress" else "completed",
                "conclusion": self.ci,
            }]})
        if path == "/pulls/4/merge":
            assert body == {"sha": HEAD, "merge_method": "merge"}
            assert self.main == BASE and self.ci == "success" and self.window
            self.merged, self.main = True, MERGE
            return httpx.Response(200, json={"merged": True, "sha": MERGE})
        raise AssertionError("Unexpected fake GitHub API path")

    def argo(self, req: httpx.Request) -> httpx.Response:
        assert req.url.host == "argo.example.invalid" and req.method == "GET"
        if req.url.path.endswith("/syncwindows"):
            return httpx.Response(200, json={"canSync": self.window})
        if req.url.path.endswith("/resource"):
            assert req.url.params["namespace"] == NAMESPACE
            return httpx.Response(200, json={"manifest": self.live})
        return httpx.Response(200, json={
            "spec": {"destination": {"namespace": NAMESPACE},
                     "source": {"repoURL": "https://github.com/" + REPOSITORY,
                                "targetRevision": "main", "path": "manifests"}},
            "status": {"sync": {"revision": MERGE if self.sync else BASE,
                               "status": "Synced" if self.sync else "OutOfSync"},
                       "health": {"status": "Healthy"}},
        })

    def adapter(self, github: httpx.Client, argo: httpx.Client) -> GitHubSaga:
        return GitHubSaga(CONFIG, github, argo)


@pytest.fixture
def connected():
    fake = Forge()
    with httpx.Client(base_url="https://api.github.com",
                      transport=httpx.MockTransport(fake.github)) as github, httpx.Client(
        base_url=CONFIG.controller_url, transport=httpx.MockTransport(fake.argo),
    ) as argo:
        yield fake, fake.adapter(github, argo)


def test_exact_pr_ci_merge_sync_and_crash_reconciliation(connected) -> None:
    fake, saga = connected
    a = action()
    assert saga.advance(a, mutate=False).state == "UNSTARTED"
    assert fake.writes == []
    assert saga.advance(a, mutate=True).state == "BRANCH_CREATED"
    assert saga.advance(a, mutate=True).state == "PR_OPEN"
    assert saga.advance(a, mutate=True).state == "CI_PENDING"
    fake.ci, fake.window = "success", False
    assert saga.advance(a, mutate=True).state == "SYNC_WINDOW_HELD"
    assert not fake.merged
    fake.window = True
    assert saga.advance(a, mutate=True).state == "MERGE_SUBMITTED"
    writes = list(fake.writes)
    assert saga.advance(a, mutate=True).state == "SYNC_PENDING"
    fake.sync, fake.live, fake.branch = True, UPDATED, None
    result = saga.advance(a, mutate=False)
    assert result.state == "SYNCED"
    assert result.evidence["merge_commit"] == MERGE
    assert result.evidence["live_field_readback"] is True
    assert result.evidence["symptom_resolved"] is None
    assert fake.writes == writes
    assert writes.count("PUT /pulls/4/merge") == 1


def test_failed_ci_closes_only_exact_unmerged_pr(connected) -> None:
    fake, saga = connected
    a = action()
    saga.advance(a, mutate=True)
    saga.advance(a, mutate=True)
    fake.ci = "failure"
    result = saga.advance(a, mutate=True)
    assert result.state == "CI_REJECTED" and result.evidence["pr_closed"]
    assert fake.closed and not fake.merged and fake.main == BASE


def test_concurrent_base_and_branch_protection_refuse(connected) -> None:
    fake, saga = connected
    a = action()
    fake.protected = False
    with pytest.raises(ValueError):
        saga.advance(a, mutate=True)
    assert not fake.writes
    fake.protected = True
    saga.advance(a, mutate=True)
    saga.advance(a, mutate=True)
    fake.main = "0"*40
    fake.ci = "success"
    with pytest.raises(ValueError):
        saga.advance(a, mutate=True)
    assert not fake.merged


def test_scope_and_live_scalar_validation(connected) -> None:
    fake, saga = connected
    a = action()
    assert scoped_change(ORIGINAL, a) == UPDATED
    with pytest.raises(ValueError):
        scoped_change(ORIGINAL.replace("replicas: 1", "replicas: 2"), a)
    saga.advance(a, mutate=True)
    saga.advance(a, mutate=True)
    fake.ci = "success"
    saga.advance(a, mutate=True)
    fake.sync = True
    with pytest.raises(ValueError):
        saga.advance(a, mutate=False)
    assert fake.writes.count("PUT /pulls/4/merge") == 1


def test_database_approval_worker_and_sync(connected, monkeypatch: pytest.MonkeyPatch,
                                           tmp_path: Path) -> None:
    url = os.getenv("POSTGRES_TEST_URL")
    if not url:
        pytest.skip("isolated PostgreSQL integration job required")
    parsed = make_url(url)
    assert parsed.host in {"localhost", "127.0.0.1", "::1"}
    assert parsed.database == "cha_bagan_test"
    db = Database(url)
    repo = Repositories(db)
    suffix = uuid.uuid4().hex
    now = datetime.now(UTC)
    incident, run, rev = "INC-" + suffix, "RUN-" + suffix, "REV-" + suffix
    with db.transaction() as conn:
        repo.insert_on(conn, "fixture_runs", {
            "run_id": run, "scenario_code": "test", "adapter_mode": "fixture",
            "window_start": now-timedelta(minutes=5), "window_end": now,
            "source_digest": "a"*64,
        })
        repo.insert_on(conn, "incidents", {
            "id": incident, "run_id": run, "service_id": "payments-api",
            "summary": "fixture test", "severity": "SEV-2", "severity_reason": "test",
            "status": "ATTRIBUTING", "autonomy_level": "L2", "error_budget_remaining": 1,
        })
        repo.insert_on(conn, "config_revisions", {
            "id": rev, "run_id": run, "external_id": rev, "source_type": "git",
            "repository": REPOSITORY, "path": PATH, "object_kind": "Deployment",
            "object_name": "payments-api", "field": "spec.replicas", "previous_value": "3",
            "current_value": "1", "commit_sha": "a"*40, "author": "fixture-bot",
            "service_account": "fixture-bot", "committed_at": now-timedelta(hours=1),
            "message": "synthetic change", "self_heal_enabled": True,
        })
        obs = "OBS-" + suffix
        repo.insert_on(conn, "request_observations", {
            "id": obs, "run_id": run, "raw_req_id": obs, "timestamp": now-timedelta(minutes=1),
            "route": "/pay", "service": "payments-api", "outcome": "error",
            "attempt_number": 1, "latency_ms": 1,
        })
        repo.insert_on(conn, "incident_observations", {
            "incident_id": incident, "observation_kind": "request", "observation_id": obs,
        })
    flags = tmp_path / "extensions.yaml"
    flags.write_text("extensions:\n  checkpoints_progressive: false\n", encoding="utf-8")
    monkeypatch.setenv("EXTENSIONS_CONFIG_PATH", str(flags))
    monkeypatch.setenv("AUTH_SIGNING_SECRET", "test-only-secret-0123456789-abcdef")
    monkeypatch.setenv("AUTH_DEMO_ENABLED", "true")
    for key, value in {
        "GITOPS_DEMO_ENABLED": "true", "GITOPS_DEMO_REPOSITORY": REPOSITORY,
        "GITOPS_DEMO_PATH": PATH, "GITOPS_DEMO_TARGET": CONFIG.target,
        "GITOPS_REQUIRED_WORKFLOW_IDS": "7", "GITOPS_ARGO_URL": CONFIG.controller_url,
        "GITOPS_ARGO_APPLICATION": CONFIG.application, "GITOPS_DEMO_NAMESPACE": NAMESPACE,
    }.items():
        monkeypatch.setenv(key, value)
    fake, saga = connected
    with TestClient(create_app(db)) as client:
        token = client.post("/auth/switch-role", json={"role": "platform_engineer"}).json()["token"]
        headers = {"Authorization": "Bearer " + token}
        endpoint = f"/incidents/{incident}"
        actor = {"actor": "platform-demo"}
        response = client.post(endpoint+"/attribution", headers=headers, json={
            **actor, "object_kind": "Deployment", "object_name": "payments-api",
            "field": "spec.replicas", "previous_value": "3", "current_value": "1",
            "change_event": rev,
        })
        assert response.status_code == 200, response.text
        response = client.post(endpoint+"/plans", headers=headers, json={
            **actor, "execution_adapter": "github_demo",
            "actions": [{"action": "roll_back", "target": "Deployment/payments-api"}],
        })
        assert response.status_code == 200, response.text
        plan = response.json()
        a = plan["actions"][0]
        execute = {**actor, "plan_id": plan["plan_id"], "action_id": a["id"],
                   "action": a["action"], "target": a["target"],
                   "idempotency_key": a["idempotency_key"]}
        denied = client.post(endpoint+"/actions", headers=headers, json=execute)
        assert denied.status_code == 409
        assert denied.json()["error"] == "APPROVAL_REQUIRED"
        approval = client.post(endpoint+"/approvals", headers=headers, json={
            **actor, "plan_id": plan["plan_id"], "action_id": a["id"],
            "args_digest": a["args_digest"], "decision": "approved", "rationale": "fixture test",
        })
        assert approval.status_code == 200, approval.text
        queued = client.post(endpoint+"/actions", headers=headers, json=execute)
        assert queued.status_code == 200, queued.text
        fake.name = "mu/recovery-" + hashlib.sha256(a["idempotency_key"].encode()).hexdigest()[:24]
        worker = Worker(db, None, "phase40-worker", saga)
        for phase in ("BRANCH_CREATED", "PR_OPEN", "CI_PENDING", "MERGE_SUBMITTED",
                      "SYNC_PENDING", "SYNCED"):
            if phase == "MERGE_SUBMITTED":
                fake.ci = "success"
            if phase == "SYNCED":
                fake.sync, fake.live = True, UPDATED
            assert worker.run_once()
            with db.transaction() as conn:
                actual = repo.get_on(conn, "remediation_actions", id=a["id"])
                assert actual["outcome_payload"]["saga_state"] == phase
                conn.execute(text("UPDATE outbox_jobs SET available_at=now() "
                                  "WHERE payload->>'action_id'=:id"), {"id": a["id"]})
        assert fake.writes.count("PUT /pulls/4/merge") == 1
        assert not worker.run_once()
        with db.engine.connect() as conn:
            assert repo.get_on(conn, "incidents", id=incident)["status"] == "VERIFYING"
        assert client.post(endpoint+"/closure", headers=headers,
                           json={**actor, "note": "unverified"}).status_code == 409
