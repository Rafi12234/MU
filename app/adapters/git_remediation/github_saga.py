"""GitHub demo PR Saga: exact approved base, protected CI, merge and Argo readback.

No provider or client-supplied CI verdict. No production repository, arbitrary URL,
shell command, direct cluster apply, force push, or automatic compensating overwrite.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from yaml import AliasToken, AnchorToken, YAMLError, safe_load_all, scan

from app.adapters.git_remediation.config import SHA, GitOpsConfig
from app.adapters.git_remediation.sandbox import replace_scalar
from app.core.domain.models import RemediationAction
from app.core.policies.safety_types import compute_args_digest


class CIRejectedError(ValueError):
    """Definitive failed exact-head CI, eligible for premerge PR cancellation."""


class PendingError(ValueError):
    """No irreversible action is authorized on a pending external gate."""


@dataclass(frozen=True, slots=True)
class SagaResult:
    state: str
    evidence: dict[str, Any]


def scoped_change(source: str, action: RemediationAction) -> str:
    if any(isinstance(token, AliasToken | AnchorToken) for token in scan(source)):
        raise ValueError("YAML aliases and anchors are not supported")
    args = action.args
    if not all(isinstance(args.get(key), str) and re.fullmatch(
        r"-?\d{1,9}(?:\.\d{1,6})?|true|false", args[key],
    ) for key in ("current_value", "previous_value")):
        raise ValueError("Only bounded numeric or boolean YAML scalar reverts supported")
    changed = replace_scalar(source, args["field"], args["current_value"],
                             args["previous_value"], action.target)
    # Parse both documents without executing custom YAML tags.
    list(safe_load_all(source))
    list(safe_load_all(changed))
    if changed == source:
        raise ValueError("No scoped change")
    return changed


class GitHubSaga:
    def __init__(self, config: GitOpsConfig, github: httpx.Client, argo: httpx.Client) -> None:
        self.config, self.github, self.argo = config, github, argo
        self.prefix = "/repos/" + config.repository

    @staticmethod
    def _object(response: httpx.Response) -> dict[str, Any]:
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError("Unexpected provider object")
        return dict(data)

    def get(self, path: str, **params: Any) -> dict[str, Any]:
        return self._object(self.github.get(self.prefix + path, params=params))

    def post(self, path: str, data: dict[str, Any]) -> dict[str, Any]:
        return self._object(self.github.post(self.prefix + path, json=data))

    def head(self) -> str:
        value = self.get("/git/ref/heads/main")["object"]["sha"]
        if not isinstance(value, str) or not SHA.fullmatch(value):
            raise ValueError("Invalid main SHA")
        return value

    def manifest(self, sha: str) -> str:
        obj = self.get("/contents/" + self.config.path, ref=sha)
        if (obj.get("type") != "file" or obj.get("encoding") != "base64"
                or not isinstance(obj.get("content"), str)
                or obj.get("size", 200001) > 200000 or "target" in obj
                or "submodule_git_url" in obj):
            raise ValueError("Unsupported manifest")
        # Git tree mode is checked separately; Contents can dereference symlinks.
        commit = self.get("/git/commits/" + sha)
        tree = self.get("/git/trees/" + commit["tree"]["sha"], recursive=1)
        entries = [e for e in tree["tree"] if e["path"] == self.config.path]
        if tree.get("truncated") is not False or len(entries) != 1 or (
            entries[0]["mode"] != "100644" or entries[0]["type"] != "blob"
        ):
            raise ValueError("Manifest is not a regular unique Git blob")
        try:
            return base64.b64decode("".join(obj["content"].split()), validate=True).decode("utf-8")
        except (UnicodeError, binascii.Error) as exc:
            raise ValueError("Invalid manifest bytes") from exc

    def protected(self) -> None:
        protection = self.get("/branches/main/protection")
        required = protection.get("required_status_checks") or {}
        if (required.get("strict") is not True
                or not (required.get("contexts") or required.get("checks"))
                or (protection.get("enforce_admins") or {}).get("enabled") is not True
                or (protection.get("allow_force_pushes") or {}).get("enabled") is not False):
            raise ValueError("Require strict, administrator-enforced protected branch CI")

    def branch_name(self, action: RemediationAction) -> str:
        if not action.idempotency_key:
            raise ValueError("Missing idempotency key")
        digest = hashlib.sha256(action.idempotency_key.encode()).hexdigest()
        return "mu/recovery-" + digest[:24]

    def branch(self, name: str) -> str | None:
        response = self.github.get(self.prefix + "/git/ref/heads/" + name)
        if response.status_code == 404:
            return None
        sha = self._object(response)["object"]["sha"]
        if not isinstance(sha, str) or not SHA.fullmatch(sha):
            raise ValueError("Invalid proposal ref")
        return sha

    def verify_proposal(self, base: str, commit: str, content: str) -> None:
        actual = self.get("/commits/" + commit)
        if ([p["sha"] for p in actual["parents"]] != [base]
                or len(actual["files"]) != 1
                or actual["files"][0]["filename"] != self.config.path
                or actual["files"][0]["status"] != "modified"
                or self.manifest(commit) != content):
            raise ValueError("Proposal drift or unauthorized change")

    def create_branch(self, base: str, name: str, content: str) -> str:
        parent = self.get("/git/commits/" + base)
        blob = self.post("/git/blobs", {"content": base64.b64encode(
            content.encode()).decode("ascii"), "encoding": "base64"})["sha"]
        tree = self.post("/git/trees", {"base_tree": parent["tree"]["sha"], "tree": [
            {"path": self.config.path, "mode": "100644", "type": "blob", "sha": blob},
        ]})["sha"]
        commit = self.post("/git/commits", {"message": "MU approved scoped recovery",
                                          "tree": tree, "parents": [base]})["sha"]
        response = self.github.post(self.prefix + "/git/refs", json={
            "ref": "refs/heads/" + name, "sha": commit,
        })
        if response.status_code not in {201, 422}:
            response.raise_for_status()
        # CAS ref creation; a raced ref is accepted only after exact content verification.
        value = self.branch(name)
        if value is None:
            raise ValueError("Proposal ref not established")
        return value

    def pull(self, name: str, commit: str | None, *, create: bool) -> dict[str, Any] | None:
        owner = self.config.repository.split("/")[0]
        response = self.github.get(self.prefix + "/pulls", params={
            "state": "all", "head": owner + ":" + name, "base": "main", "per_page": 10,
        })
        response.raise_for_status()
        rows = response.json()
        if not isinstance(rows, list) or len(rows) > 1:
            raise ValueError("Ambiguous remediation pull request")
        if not rows and not create:
            return None
        if not rows:
            row = self.post("/pulls", {"head": name, "base": "main",
                                      "title": "MU approved scoped recovery",
                                      "body": "Exact approved YAML scalar; CI and sync required."})
        else:
            row = rows[0]
        number = row["number"]
        if type(number) is not int or number <= 0:
            raise ValueError("Invalid PR number")
        pr = self.get(f"/pulls/{number}")
        if ((commit is not None and pr["head"]["sha"] != commit) or pr["head"]["ref"] != name
                or pr["head"]["repo"]["full_name"] != self.config.repository
                or pr["base"]["ref"] != "main"
                or pr["base"]["repo"]["full_name"] != self.config.repository):
            raise ValueError("PR scope mismatch")
        return pr

    def ci(self, commit: str, branch: str) -> list[int]:
        ids: list[int] = []
        for workflow in self.config.workflows:
            data = self.get(f"/actions/workflows/{workflow}/runs",
                            head_sha=commit, branch=branch, event="push", per_page=100)
            rows = [r for r in data["workflow_runs"]
                    if r["head_sha"] == commit and r["head_branch"] == branch
                    and r["event"] == "push" and r["workflow_id"] == workflow]
            if not rows:
                raise PendingError("Trusted CI not yet available")
            run = max(rows, key=lambda r: (r["run_number"], r["run_attempt"]))
            if run["status"] != "completed":
                raise PendingError("Trusted CI running")
            if run["conclusion"] != "success":
                raise CIRejectedError("Trusted CI refused proposal")
            ids.append(int(run["id"]))
        return ids

    def application(self) -> dict[str, Any]:
        response = self.argo.get("/api/v1/applications/" + self.config.application)
        app = self._object(response)
        spec = app["spec"]
        source = spec.get("source") or {}
        if (spec.get("sources") or source.get("repoURL") not in {
            "https://github.com/" + self.config.repository,
            "https://github.com/" + self.config.repository + ".git",
        } or source.get("targetRevision") != "main"):
            raise ValueError("Controller repository scope mismatch")
        namespace = (spec.get("destination") or {}).get("namespace")
        source_path = source.get("path", "")
        if (namespace != self.config.namespace or not isinstance(source_path, str)
                or source_path not in {".", str(Path(self.config.path).parent)}):
            raise ValueError("Controller namespace or source path mismatch")
        return app

    def check_sync_window(self) -> None:
        self.application()
        window = self._object(self.argo.get(
            "/api/v1/applications/" + self.config.application + "/syncwindows",
        ))
        if window.get("canSync") is not True:
            raise PendingError("Argo sync window closed")

    def synced(self, sha: str, action: RemediationAction, content: str) -> bool:
        status = self.application()["status"]
        sync = status.get("sync") or {}
        if not (sync.get("revision") == sha and sync.get("status") == "Synced"
                and (status.get("health") or {}).get("status") == "Healthy"):
            return False
        kind, name = action.target.split("/", 1)
        docs = [d for d in safe_load_all(content) if isinstance(d, dict)
                and d.get("kind") == kind and (d.get("metadata") or {}).get("name") == name]
        if len(docs) != 1:
            raise ValueError("Resource identity ambiguous")
        doc = docs[0]
        if doc["metadata"].get("namespace", self.config.namespace) != self.config.namespace:
            raise ValueError("Resource namespace differs from approved demo namespace")
        api = doc["apiVersion"].split("/", 1)
        group, version = (api[0], api[1]) if len(api) == 2 else ("", api[0])
        response = self._object(self.argo.get(
            "/api/v1/applications/" + self.config.application + "/resource",
            params={"namespace": self.config.namespace, "resourceName": name,
                    "group": group, "version": version, "kind": kind},
        ))
        live = response["manifest"]
        if not isinstance(live, str):
            raise ValueError("Controller resource manifest unavailable")
        # Read back the exact live scalar. This does not prove symptom recovery.
        restored = replace_scalar(live, action.args["field"], action.args["previous_value"],
                                  action.args["current_value"], action.target)
        return restored != live

    def advance(self, action: RemediationAction, *, mutate: bool) -> SagaResult:
        scope = action.args["gitops"]
        base = scope["base"]
        if (action.action != "roll_back" or action.target != self.config.target
                or scope["repository"] != self.config.repository
                or scope["path"] != self.config.path or not SHA.fullmatch(base)
                or scope["workflows"] != list(self.config.workflows)
                or scope["controller_url"] != self.config.controller_url
                or scope["application"] != self.config.application
                or scope["namespace"] != self.config.namespace):
            raise ValueError("GitOps action binding mismatch")
        original = self.manifest(base)
        try:
            content = scoped_change(original, action)
            kind, name = action.target.split("/", 1)
            docs = [d for d in safe_load_all(content) if isinstance(d, dict)
                    and d.get("kind") == kind and (d.get("metadata") or {}).get("name") == name]
            if (len(docs) != 1 or docs[0]["metadata"].get("namespace", self.config.namespace)
                    != self.config.namespace):
                raise ValueError("Manifest not scoped to the approved demo namespace")
        except YAMLError as exc:
            raise ValueError("Invalid scoped YAML") from exc
        name = self.branch_name(action)
        commit = self.branch(name)
        pr = None
        if commit is None:
            # Hosted forges may delete the branch after merge. Recover via immutable PR head.
            pr = self.pull(name, None, create=False)
            if pr is not None:
                if pr.get("merged") is not True:
                    raise ValueError("Existing PR lost proposal branch; human review")
                commit = pr["head"]["sha"]
            elif not mutate:
                return SagaResult("UNSTARTED", {})
            else:
                self.protected()
                self.application()
                if self.head() != base:
                    raise ValueError("Approved base changed")
                commit = self.create_branch(base, name, content)
                return SagaResult("BRANCH_CREATED", {
                    "mode": "github_demo", "proposal_commit": commit, "base": base,
                })
        if not isinstance(commit, str) or not SHA.fullmatch(commit):
            raise ValueError("Invalid proposal commit")
        self.verify_proposal(base, commit, content)
        if pr is None:
            pr = self.pull(name, commit, create=False)
        if pr is None and mutate:
            self.protected()
            if self.head() != base:
                raise ValueError("Approved base changed before PR")
            pr = self.pull(name, commit, create=True)
            if pr is not None:
                return SagaResult("PR_OPEN", {
                    "mode": "github_demo", "proposal_commit": commit, "base": base,
                    "repository": self.config.repository, "pull_request": pr["number"],
                })
        if pr is None:
            return SagaResult("UNSTARTED", {})
        receipt: dict[str, Any] = {
            "mode": "github_demo", "digest": compute_args_digest(action),
            "repository": self.config.repository, "base": base, "proposal_commit": commit,
            "pull_request": pr["number"], "before": action.args["current_value"],
            "after": action.args["previous_value"], "cause_removed": None,
            "symptom_resolved": None,
        }
        if pr.get("merged") is not True:
            if pr.get("state") != "open":
                raise ValueError("PR closed without merge")
            if not mutate:
                return SagaResult("UNSTARTED", receipt)
            self.protected()
            if self.head() != base:
                raise ValueError("Concurrent base change; reapproval required")
            try:
                receipt["ci_run_ids"] = self.ci(commit, name)
            except PendingError:
                return SagaResult("CI_PENDING", receipt)
            except CIRejectedError:
                # Compensate only a still-open exact-head PR; never undo a merged bad state.
                latest = self.get(f"/pulls/{pr['number']}")
                if (latest.get("merged") is not False or latest.get("state") != "open"
                        or latest["head"]["sha"] != commit):
                    raise ValueError("PR changed during cancellation") from None
                self._object(self.github.patch(
                    self.prefix + f"/pulls/{pr['number']}", json={"state": "closed"},
                ))
                closed = self.get(f"/pulls/{pr['number']}")
                if closed.get("state") != "closed" or closed.get("merged") is not False:
                    raise ValueError("PR cancellation not confirmed") from None
                return SagaResult("CI_REJECTED", {**receipt, "pr_closed": True})
            try:
                self.check_sync_window()
            except PendingError:
                return SagaResult("SYNC_WINDOW_HELD", receipt)
            if pr.get("mergeable") is not True or pr.get("mergeable_state") != "clean":
                return SagaResult("CI_PENDING", receipt)
            # Do not use an admin bypass or direct update to main. GitHub enforces
            # the strict branch protection and SHA precondition at merge time.
            if self.head() != base:
                raise ValueError("Concurrent base change; reapproval required")
            response = self.github.put(self.prefix + f"/pulls/{pr['number']}/merge",
                                       json={"sha": commit, "merge_method": "merge"})
            merged = self._object(response)
            if merged.get("merged") is not True:
                raise ValueError("Provider refused protected merge")
            # Persist the merge intent and read back the result on the next tick.
            return SagaResult("MERGE_SUBMITTED", {**receipt, "merge_response_sha": merged["sha"]})
        if pr.get("merged") is not True:
            raise ValueError("Merge receipt not confirmed")
        sha = pr.get("merge_commit_sha")
        if not isinstance(sha, str) or not SHA.fullmatch(sha):
            raise ValueError("Missing merge SHA")
        actual = self.get("/commits/" + sha)
        if ([p["sha"] for p in actual["parents"]] != [base, commit]
                or self.head() != sha or self.manifest(sha) != content):
            raise ValueError("Merged state changed or unexpected ancestry; reconcile manually")
        receipt["merge_commit"] = sha
        # Require current exact-head CI proof even during crash reconciliation.
        try:
            receipt["ci_run_ids"] = self.ci(commit, name)
        except PendingError:
            return SagaResult("SYNC_PENDING", receipt)
        if not self.synced(sha, action, content):
            return SagaResult("SYNC_PENDING", receipt)
        return SagaResult("SYNCED", {**receipt, "controller": "argocd",
                                     "synced_revision": sha, "controller_health": "Healthy",
                                     "live_field_readback": True})


def clients(config: GitOpsConfig, token_path: str, argo_path: str) -> tuple[
    httpx.Client, httpx.Client,
]:
    # Credential paths are deployment-only; never persist either credential.
    for logger in ("httpx", "httpcore"):
        logging.getLogger(logger).setLevel(logging.CRITICAL)
    token = Path(token_path).read_text(encoding="utf-8").strip()
    argo_token = Path(argo_path).read_text(encoding="utf-8").strip()
    if not token or not argo_token or any(c in token + argo_token for c in "\r\n"):
        raise ValueError("Missing demo credentials")
    return (
        httpx.Client(base_url="https://api.github.com", timeout=5, trust_env=False,
                     follow_redirects=False, headers={"Authorization": "Bearer " + token,
                     "Accept": "application/vnd.github+json",
                     "X-GitHub-Api-Version": "2022-11-28"}),
        httpx.Client(base_url=config.controller_url, timeout=5, trust_env=False,
                     follow_redirects=False, headers={"Authorization": "Bearer " + argo_token}),
    )
