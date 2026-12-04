"""Release evidence cannot promote failed, stale or missing CI."""
from __future__ import annotations

import httpx
import pytest
from scripts.release_evidence import REQUIRED, collect, summarize
from scripts.smoke_telegram_app import check

SHA = "a" * 40


def runs() -> list[dict]:
    return [{"name": name, "head_sha": SHA, "event": "push", "head_branch": "main",
             "status": "completed", "conclusion": "success", "run_number": i,
             "run_attempt": 1} for i, name in enumerate(REQUIRED)]


def test_exact_head_only() -> None:
    records = runs()
    result = summarize(SHA, records)
    assert result["all_required_ci_green"] and not result["frozen"]
    assert result["human_approval"] == "PENDING"
    assert not summarize(SHA, records[:-1])["all_required_ci_green"]
    records[0]["head_sha"] = "b" * 40
    assert not summarize(SHA, records)["all_required_ci_green"]


def test_failed_latest_attempt_blocks_release() -> None:
    records = runs()
    records.append({**records[0], "run_attempt": 2, "conclusion": "failure"})
    assert not summarize(SHA, records)["all_required_ci_green"]
    records[-1]["event"] = "pull_request"
    assert summarize(SHA, records)["all_required_ci_green"]


def test_application_delivery_status_is_not_human_receipt() -> None:
    def handle(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/health/ready":
            return httpx.Response(200, json={"postgres": True})
        if path == "/auth/switch-role":
            role = "viewer" if b"viewer" in request.content else "operator"
            return httpx.Response(200, json={"token": role})
        if path == "/notifications/test":
            if request.headers["Authorization"] == "Bearer viewer":
                return httpx.Response(403)
            return httpx.Response(200, json={"event_id": "exact"})
        return httpx.Response(200, json=[
            {"event_id": "other", "channel": "telegram", "state": "SENT", "attempts": 1},
            {"event_id": "exact", "channel": "telegram", "state": "SENT", "attempts": 2},
        ])

    with httpx.Client(base_url="http://127.0.0.1:8000",
                      transport=httpx.MockTransport(handle)) as client:
        result = check(client)
    assert result["status"] == "SENT" and result["attempts"] == 2
    assert not result["human_receipt_confirmed"]


def test_collect_refuses_changed_main() -> None:
    reads = 0

    def handle(request: httpx.Request) -> httpx.Response:
        nonlocal reads
        if request.url.path.endswith("/git/ref/heads/main"):
            reads += 1
            return httpx.Response(200, json={"object": {"sha": SHA if reads == 1 else "b"*40}})
        assert request.url.params["head_sha"] == SHA
        return httpx.Response(200, json={"workflow_runs": runs()})

    with httpx.Client(base_url="https://api.github.com",
                      transport=httpx.MockTransport(handle)) as client, pytest.raises(
        ValueError, match="Main changed",
    ):
        collect(client, SHA)
