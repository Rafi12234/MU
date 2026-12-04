"""Exercise the actual HAProxy config against two API processes and a test DB."""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from sqlalchemy.engine import make_url


def main() -> None:
    url = os.environ["POSTGRES_TEST_URL"]
    parsed = make_url(url)
    assert parsed.host in {"localhost", "127.0.0.1", "::1"}
    assert parsed.database == "cha_bagan_test"
    env = {**os.environ, "POSTGRES_URL": url, "AUTH_DEMO_ENABLED": "true",
           "REQUIRE_WORKER": "false",
           "AUTH_SIGNING_SECRET": "test-only-secret-0123456789-abcdef"}
    processes = []
    container = ""
    with tempfile.TemporaryDirectory() as tmp:
        cfg = Path(tmp) / "haproxy.cfg"
        cfg.write_text(Path("infra/haproxy/haproxy.cfg").read_text()
                       .replace("api-1:8000", "127.0.0.1:8001")
                       .replace("api-2:8000", "127.0.0.1:8002"))
        try:
            for i in (1, 2):
                processes.append(subprocess.Popen(
                    [sys.executable, "-m", "uvicorn", "app.api.main:app",
                     "--host", "127.0.0.1", "--port", str(8000 + i)],
                    env={**env, "API_INSTANCE_ID": f"api-{i}"},
                ))
            container = subprocess.check_output(
                ["docker", "run", "-d", "--rm", "--network", "host",
                 "-v", f"{cfg}:/usr/local/etc/haproxy/haproxy.cfg:ro", "haproxy:3.0-alpine"],
                text=True,
            ).strip()
            with httpx.Client(base_url="http://127.0.0.1:8000", timeout=3) as client:
                ids = set()
                for _ in range(60):
                    try:
                        response = client.get("/health/live")
                        if response.status_code == 200:
                            ids.add(response.json()["instance_id"])
                        if ids == {"api-1", "api-2"}:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(1)
                assert ids == {"api-1", "api-2"}, ids
                token = client.post("/auth/switch-role", json={"role": "viewer"})
                token.raise_for_status()
                headers = {"Authorization": "Bearer " + token.json()["token"]}
                for _ in range(4):
                    response = client.get("/services", headers=headers)
                    response.raise_for_status()
                    assert len(response.json()) == 8
                started = time.monotonic()
                processes[0].kill()
                processes[0].wait(timeout=10)
                survived = 0
                while time.monotonic() - started < 40:
                    try:
                        health = client.get("/health/live")
                        services = client.get("/services", headers=headers)
                        if (health.status_code == 200
                                and health.json()["instance_id"] == "api-2"
                                and services.status_code == 200 and len(services.json()) == 8):
                            survived += 1
                            if survived >= 3:
                                break
                        else:
                            survived = 0
                    except httpx.HTTPError:
                        survived = 0
                    time.sleep(1)
                assert survived >= 3, "Replica failover did not converge"
                print(f"PASS: killed API-1; API-2 served shared DB/auth after "
                      f"{time.monotonic()-started:.2f}s", flush=True)
                processes[0] = subprocess.Popen(
                    [sys.executable, "-m", "uvicorn", "app.api.main:app",
                     "--host", "127.0.0.1", "--port", "8001"],
                    env={**env, "API_INSTANCE_ID": "api-1"},
                )
                ids = set()
                for _ in range(60):
                    try:
                        response = client.get("/health/live")
                        if response.status_code == 200:
                            ids.add(response.json()["instance_id"])
                        if ids == {"api-1", "api-2"}:
                            break
                    except httpx.HTTPError:
                        pass
                    time.sleep(1)
                assert ids == {"api-1", "api-2"}, ids
                assert client.get("/services", headers=headers).status_code == 200
            print("PASS: restarted replica; both ready and original token valid")
        finally:
            if container:
                subprocess.run(["docker", "rm", "-f", container], check=False)
            for process in processes:
                if process.poll() is None:
                    process.terminate()
                    process.wait(timeout=10)


if __name__ == "__main__":
    main()
