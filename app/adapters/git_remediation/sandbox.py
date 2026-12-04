"""Field-level Git recovery in an explicitly initialized, remote-free sandbox."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import yaml
from yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode

SAFE_PATH = re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*")


@dataclass(frozen=True)
class RevertProposal:
    base: str
    branch: str
    commit: str
    digest: str
    path: str
    field: str
    target: str


def replace_scalar(
    content: str, field: str, current: str, previous: str, target: str,
) -> str:
    """Replace exactly one scalar in a uniquely identified YAML resource."""
    if len(content) > 200_000 or len(previous) > 500 or "\n" in previous:
        raise ValueError("Unsupported YAML size or scalar")
    documents = list(yaml.compose_all(content, Loader=yaml.SafeLoader))
    kind, name = target.split("/", 1)
    matches: list[MappingNode] = []
    for doc in documents:
        if not isinstance(doc, MappingNode):
            continue
        values = {k.value: v for k, v in doc.value if isinstance(k, ScalarNode)}
        meta = values.get("metadata")
        if not isinstance(meta, MappingNode):
            continue
        names = [v.value for k, v in meta.value
                 if isinstance(k, ScalarNode) and k.value == "name" and isinstance(v, ScalarNode)]
        knd = values.get("kind")
        if isinstance(knd, ScalarNode) and knd.value == kind and names == [name]:
            matches.append(doc)
    if len(matches) != 1:
        raise ValueError("Target resource missing or ambiguous")
    node: Node = matches[0]
    for part in field.split("."):
        if isinstance(node, MappingNode):
            found = [v for k, v in node.value if isinstance(k, ScalarNode) and k.value == part]
            if len(found) != 1:
                raise ValueError("Field missing or ambiguous")
            node = found[0]
        elif isinstance(node, SequenceNode) and part.isdecimal():
            node = node.value[int(part)]
        else:
            raise ValueError("Unsupported field path")
    if not isinstance(node, ScalarNode) or node.value != current:
        raise ValueError("Concurrent edit or non-scalar field; refuse revert")
    # Keep original scalar type and preserve all unrelated source bytes.
    if node.tag.endswith(":str"):
        replacement = json.dumps(previous, ensure_ascii=False)
    else:
        parsed = yaml.compose(previous, Loader=yaml.SafeLoader)
        if not isinstance(parsed, ScalarNode) or parsed.tag != node.tag:
            raise ValueError("Previous value has a different YAML type")
        replacement = previous
    return content[:node.start_mark.index] + replacement + content[node.end_mark.index:]


class GitSandbox:
    """Actual local commits/refs; no network, production repository or auto-approval."""

    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        if not (self.root / ".git" / "mu-sandbox").is_file():
            raise ValueError("Explicit isolated sandbox marker required")
        if self.git("remote").strip():
            raise ValueError("Sandbox must have no remotes")

    @classmethod
    def create(cls, root: Path) -> GitSandbox:
        root.mkdir(parents=True, exist_ok=False)
        subprocess.run(["git", "init", "-b", "main", str(root)], check=True,
                       capture_output=True, timeout=15)
        (root / ".git" / "mu-sandbox").touch()
        return cls(root)

    def git(self, *args: str, cwd: Path | None = None) -> str:
        result = subprocess.run(
            ["git", "-c", "user.name=MU sandbox", "-c", "user.email=mu@example.invalid",
             "-c", "core.hooksPath=/dev/null", *args],
            cwd=cwd or self.root, check=True, capture_output=True, text=True, timeout=30,
        )
        return result.stdout

    @staticmethod
    def _path(path: str) -> None:
        if not SAFE_PATH.fullmatch(path) or any(p in {".", "..", ".git"} for p in path.split("/")):
            raise ValueError("Unsafe repository path")
        if not path.endswith((".yaml", ".yml")):
            raise ValueError("Only YAML manifests are permitted")

    def prepare(
        self, *, key: str, path: str, field: str, current: str, previous: str,
        target: str, expected_base: str,
    ) -> RevertProposal:
        self._path(path)
        base = self.git("rev-parse", "refs/heads/main").strip()
        if base != expected_base:
            raise ValueError("Base changed; require a new proposal")
        original = self.git("show", f"{base}:{path}")
        updated = replace_scalar(original, field, current, previous, target)
        if original == updated:
            raise ValueError("No change")
        digest = hashlib.sha256(json.dumps(
            [base, path, field, target, updated], separators=(",", ":"),
        ).encode()).hexdigest()
        branch = "mu/revert-" + hashlib.sha256(key.encode()).hexdigest()[:20]
        ref = "refs/heads/" + branch
        existing = self.git("for-each-ref", "--format=%(objectname)", ref).strip()
        if existing:
            if self.git("show", f"{existing}:{path}") != updated:
                raise ValueError("Idempotency conflict")
            return RevertProposal(base, branch, existing, digest, path, field, target)
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp) / "work"
            self.git("worktree", "add", "--detach", str(work), base)
            try:
                file = work / path
                if file.is_symlink() or not file.resolve().is_relative_to(work.resolve()):
                    raise ValueError("Unsafe manifest location")
                file.write_text(updated, encoding="utf-8")
                self.git("add", "--", path, cwd=work)
                self.git("commit", "-m", "MU scoped recovery proposal", cwd=work)
                commit = self.git("rev-parse", "HEAD", cwd=work).strip()
                self.git("update-ref", ref, commit, "0" * 40)
            finally:
                self.git("worktree", "remove", "--force", str(work))
        return RevertProposal(base, branch, commit, digest, path, field, target)

    def merge(
        self, proposal: RevertProposal, *, approved_digest: str,
        ci_commit: str, ci_passed: bool, sync_window_open: bool,
    ) -> str:
        if not ci_passed or ci_commit != proposal.commit or not sync_window_open:
            raise ValueError("CI or sync window gate refused")
        if approved_digest != proposal.digest:
            raise ValueError("Approval digest mismatch")
        self._path(proposal.path)
        branch_commit = self.git("rev-parse", "refs/heads/" + proposal.branch).strip()
        if branch_commit != proposal.commit:
            raise ValueError("Proposal branch changed; reapproval required")
        parent = self.git("rev-parse", proposal.commit + "^").strip()
        if parent != proposal.base:
            raise ValueError("Unexpected proposal ancestry")
        changed = self.git("diff", "--name-only", proposal.base, proposal.commit).splitlines()
        content = self.git("show", f"{proposal.commit}:{proposal.path}")
        digest = hashlib.sha256(json.dumps(
            [proposal.base, proposal.path, proposal.field, proposal.target, content],
            separators=(",", ":"),
        ).encode()).hexdigest()
        if changed != [proposal.path] or digest != approved_digest:
            raise ValueError("Proposal content changed")
        head = self.git("rev-parse", "refs/heads/main").strip()
        if head == proposal.commit:
            return head
        if head != proposal.base:
            raise ValueError("Concurrent change; reapproval required")
        # Sandbox must have a clean checked-out main before fast-forward.
        if self.git("status", "--porcelain").strip():
            raise ValueError("Sandbox has uncommitted changes")
        self.git("merge", "--ff-only", proposal.commit)
        return proposal.commit

    def cancel(self, proposal: RevertProposal) -> None:
        if self.git("rev-parse", "refs/heads/main").strip() == proposal.commit:
            raise ValueError("Already merged; a separately approved compensation is required")
        self.git("update-ref", "-d", "refs/heads/" + proposal.branch, proposal.commit)
