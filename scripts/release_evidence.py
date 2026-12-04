"""Read-only release CI evidence for the exact current main SHA; no freeze or tag."""
from __future__ import annotations

import argparse
import json
import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

REPOSITORY = "Rafi12234/MU"
REQUIRED = (
    "CI", "B15 offline foundation", "B16 offline learning",
    "B17 integrity foundation", "T04 extension regression",
    "B18 Telegram notifications", "R03 clean release candidate",
    "Phase 40 GitOps and pinned scenarios",
)


def summarize(sha: str, runs: list[dict[str, Any]]) -> dict[str, Any]:
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("Full lowercase commit SHA required")
    selected: dict[str, dict[str, Any]] = {}
    for name in REQUIRED:
        matches = [run for run in runs if run.get("name") == name
                   and run.get("head_sha") == sha and run.get("event") == "push"
                   and run.get("head_branch") == "main"]
        if not matches:
            selected[name] = {"status": "MISSING", "conclusion": None}
            continue
        latest = max(matches, key=lambda run: (int(run["run_number"]),
                                               int(run.get("run_attempt", 1))))
        selected[name] = {key: latest.get(key) for key in (
            "id", "run_number", "run_attempt", "status", "conclusion", "html_url",
        )}
    green = all(run["status"] == "completed" and run["conclusion"] == "success"
                for run in selected.values())
    return {"repository": REPOSITORY, "sha": sha, "workflows": selected,
            "all_required_ci_green": green, "human_approval": "PENDING",
            "demo_rehearsal": "PENDING", "full_acceptance": "OPEN", "frozen": False}


def collect(client: httpx.Client, sha: str) -> dict[str, Any]:
    if not re.fullmatch(r"[0-9a-f]{40}", sha):
        raise ValueError("Full lowercase commit SHA required")
    base = f"/repos/{REPOSITORY}"
    main = client.get(base + "/git/ref/heads/main").raise_for_status().json()["object"]["sha"]
    if main != sha:
        raise ValueError("Requested commit is not current main")
    runs: list[dict[str, Any]] = []
    for page in range(1, 11):
        response = client.get(base + "/actions/runs", params={
            "head_sha": sha, "event": "push", "branch": "main",
            "per_page": 100, "page": page,
        }).raise_for_status().json()
        batch = response["workflow_runs"]
        runs.extend(batch)
        if len(batch) < 100:
            break
    else:
        raise ValueError("Workflow listing exceeded bound")
    result = summarize(sha, runs)
    current = client.get(base + "/git/ref/heads/main").raise_for_status().json()["object"]["sha"]
    if current != sha:
        raise ValueError("Main changed during evidence collection")
    result["checked_at"] = datetime.now(UTC).isoformat()
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sha")
    args = parser.parse_args()
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    token = os.getenv("GH_TOKEN") or os.getenv("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = "Bearer " + token
    try:
        with httpx.Client(base_url="https://api.github.com", headers=headers,
                          timeout=15, follow_redirects=False, trust_env=False) as client:
            report = collect(client, args.sha)
        path = Path("release-evidence")
        path.mkdir(exist_ok=True)
        (path / "ci-evidence.json").write_text(json.dumps(report, indent=2) + "\n",
                                               encoding="utf-8")
        for name, result in report["workflows"].items():
            print(name, result["status"], result["conclusion"])
        print("Human approval and demo remain pending. No freeze performed.")
        return 0 if report["all_required_ci_green"] else 1
    except (httpx.HTTPError, ValueError, KeyError, TypeError, OSError):
        print("Unable to collect exact-main CI evidence; no approval recorded.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
