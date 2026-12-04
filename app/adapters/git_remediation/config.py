"""Explicit isolated GitHub target and trusted controller configuration."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from app.adapters.git_remediation.sandbox import GitSandbox

SHA = re.compile(r"[0-9a-f]{40}")
REPO = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")
APP = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,100}")
FORBIDDEN = {"rafi12234/mu", "rohan9932/pset_final"}


@dataclass(frozen=True, slots=True)
class GitOpsConfig:
    repository: str
    path: str
    target: str
    workflows: tuple[int, ...]
    controller_url: str
    application: str
    namespace: str

    @classmethod
    def load(cls) -> GitOpsConfig | None:
        if os.getenv("GITOPS_DEMO_ENABLED") != "true":
            return None
        repo = os.environ.get("GITOPS_DEMO_REPOSITORY", "")
        path = os.environ.get("GITOPS_DEMO_PATH", "")
        target = os.environ.get("GITOPS_DEMO_TARGET", "")
        raw_ids = os.environ.get("GITOPS_REQUIRED_WORKFLOW_IDS", "").split(",")
        url = os.environ.get("GITOPS_ARGO_URL", "").rstrip("/")
        application = os.environ.get("GITOPS_ARGO_APPLICATION", "")
        namespace = os.environ.get("GITOPS_DEMO_NAMESPACE", "")
        if (not REPO.fullmatch(repo) or repo.lower() in FORBIDDEN
                or any(x in {".", ".."} for x in repo.split("/"))):
            raise ValueError("An explicitly dedicated demo repository is required")
        GitSandbox._path(path)
        if any(part.startswith(".") for part in path.split("/")):
            raise ValueError("Hidden manifest paths are refused")
        if not REPO.fullmatch(target):
            raise ValueError("Exact demo resource required")
        if not 1 <= len(raw_ids) <= 8 or any(not x.isdecimal() for x in raw_ids):
            raise ValueError("Explicit trusted workflow IDs required")
        ids = tuple(sorted(set(map(int, raw_ids))))
        if min(ids) <= 0:
            raise ValueError("Invalid workflow ID")
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username
                or parsed.password or parsed.query or parsed.fragment or parsed.path):
            raise ValueError("Dedicated HTTPS Argo origin required")
        if not APP.fullmatch(application):
            raise ValueError("Exact Argo application required")
        if not re.fullmatch(r"mu-demo-[a-z0-9-]{1,48}", namespace):
            raise ValueError("Isolated mu-demo-* namespace required")
        return cls(repo, path, target, ids, url, application, namespace)

    def bind(self, revision: dict[str, Any], target: str) -> dict[str, Any]:
        if (revision["source_type"] != "git" or revision["repository"] != self.repository
                or revision["path"] != self.path or target != self.target
                or not SHA.fullmatch(revision["commit_sha"] or "")):
            raise ValueError("Revision does not match the explicitly authorized demo target")
        if revision["controller_type"] not in {None, "argocd"}:
            raise ValueError("Only the configured Argo demo controller is supported")
        return {
            "gitops": {"repository": self.repository, "path": self.path,
                       "base": revision["commit_sha"], "workflows": list(self.workflows),
                       "controller_url": self.controller_url, "application": self.application,
                       "namespace": self.namespace},
        }

    def check(self, revision: dict[str, Any], target: str, args: dict[str, Any]) -> None:
        if self.bind(revision, target)["gitops"] != args.get("gitops"):
            raise ValueError("Approved GitOps scope has changed")
