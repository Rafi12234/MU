"""Explicit synthetic local notification smoke; never print bearer tokens or chat IDs."""
from __future__ import annotations

import argparse
import json
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx


def check(client: httpx.Client, *, timeout: int = 90) -> dict[str, Any]:
    ready = client.get("/health/ready")
    if ready.status_code != 200 or ready.json().get("postgres") is not True:
        raise ValueError("Local API not ready")
    viewer = client.post("/auth/switch-role", json={"role": "viewer"})
    viewer.raise_for_status()
    viewer_headers = {"Authorization": "Bearer " + viewer.json()["token"]}
    if client.post("/notifications/test", headers=viewer_headers).status_code != 403:
        raise ValueError("Viewer notification permission check failed")
    login = client.post("/auth/switch-role", json={"role": "platform_engineer"})
    login.raise_for_status()
    headers = {"Authorization": "Bearer " + login.json()["token"]}
    response = client.post("/notifications/test", headers=headers)
    response.raise_for_status()
    identifier = response.json()["event_id"]
    deadline = time.monotonic() + timeout
    state = "NOT_OBSERVED"
    while time.monotonic() < deadline:
        inbox = client.get("/notifications", headers=headers)
        inbox.raise_for_status()
        rows = [row for row in inbox.json() if row["event_id"] == identifier
                and row["channel"] == "telegram"]
        if len(rows) > 1:
            raise ValueError("Duplicate notification records")
        if rows:
            row = rows[0]
            state = row["state"]
            if state in {"SENT", "FAILED", "BLOCKED"}:
                return {"mode": "explicit_test", "status": state,
                        "attempts": int(row["attempts"]), "viewer_refused": True,
                        "event_id": identifier, "human_receipt_confirmed": False}
        time.sleep(2)
    return {"mode": "explicit_test", "status": state, "event_id": identifier,
            "viewer_refused": True, "human_receipt_confirmed": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--send-test", action="store_true", required=True,
                        help="Queue one synthetic message to the configured demo chat")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--timeout", type=int, default=90, choices=range(10, 301))
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Invalid port")
    try:
        with httpx.Client(base_url=f"http://127.0.0.1:{args.port}", timeout=10,
                          trust_env=False, follow_redirects=False) as client:
            result = check(client, timeout=args.timeout)
        result["checked_at"] = datetime.now(UTC).isoformat()
        result["local_checkout_sha"] = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True, timeout=5,
        ).strip()
        result["deployment_sha_verified"] = False
        directory = Path("release-evidence")
        directory.mkdir(exist_ok=True)
        path = directory / "telegram-smoke.json"
        path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        print("Telegram smoke:", result["status"])
        print("Local evidence:", path)
        print("SENT means Bot API accepted; confirm receipt in Telegram yourself.")
        return 0 if result["status"] == "SENT" else 1
    except (httpx.HTTPError, ValueError, OSError, subprocess.SubprocessError,
            KeyError, TypeError):
        print("Smoke failed. Check local readiness, role, flag and notification worker.")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
