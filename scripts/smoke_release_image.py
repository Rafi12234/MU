"""Release smoke for a fresh core-only container; no hosted services."""
from __future__ import annotations

import os
import subprocess
import time

import httpx
from sqlalchemy.engine import make_url


def main() -> None:
    url = os.environ["POSTGRES_TEST_URL"]
    parsed = make_url(url)
    if parsed.host not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("Use isolated local PostgreSQL")
    if parsed.database != "cha_bagan_test":
        raise ValueError("Use disposable cha_bagan_test")
    name = "mu-r03-release-smoke"
    subprocess.run(
        ["docker", "build", "--build-arg", "B15_INSTALL_EXTENSIONS=false",
         "-f", "infra/compose/Dockerfile.api", "-t", name, "."],
        check=True, timeout=600,
    )
    container = ""
    try:
        env = {
            **os.environ, "POSTGRES_URL": url, "AUTH_DEMO_ENABLED": "true",
            "AUTH_SIGNING_SECRET": "release-smoke-test-only-not-a-real-secret",
            "REASONING_ADAPTER": "rules", "REQUIRE_WORKER": "false",
            "TELEGRAM_ENABLED": "false",
        }
        container = subprocess.check_output(
            ["docker", "run", "-d", "--rm", "--network", "host",
             "-e", "POSTGRES_URL", "-e", "AUTH_DEMO_ENABLED", "-e", "AUTH_SIGNING_SECRET",
             "-e", "REASONING_ADAPTER", "-e", "REQUIRE_WORKER",
             "-e", "TELEGRAM_ENABLED", name,
             "/srv/app/.venv/bin/uvicorn", "app.api.main:app",
             "--host", "127.0.0.1", "--port", "18080"],
            text=True, env=env, timeout=30,
        ).strip()
        with httpx.Client(base_url="http://127.0.0.1:18080", timeout=5) as client:
            for _ in range(60):
                try:
                    ready = client.get("/health/ready")
                    if ready.status_code == 200:
                        assert ready.json()["postgres"] is True
                        break
                except httpx.HTTPError:
                    pass
                time.sleep(1)
            else:
                raise RuntimeError("Clean image not ready")
            assert client.get("/health/live").status_code == 200
            assert client.get("/services").status_code == 401
            login = client.post("/auth/switch-role", json={"role": "viewer"})
            login.raise_for_status()
            headers = {"Authorization": "Bearer " + login.json()["token"]}
            services = client.get("/services", headers=headers)
            services.raise_for_status()
            assert len(services.json()) == 8
            scenarios = client.get("/scenarios", headers=headers)
            scenarios.raise_for_status()
            assert scenarios.json()["quarantined"] == ["Q", "R"]
            assert len(scenarios.json()["scenarios"]) == 26
            assert client.post("/notifications/test", headers=headers).status_code == 403
            operator = client.post("/auth/switch-role", json={"role": "platform_engineer"})
            operator.raise_for_status()
            operator_headers = {"Authorization": "Bearer " + operator.json()["token"]}
            assert client.post("/notifications/test", headers=operator_headers).status_code == 422
            print("PASS: clean core image, PostgreSQL readiness, auth and scenario inventory")
            print("PASS: disabled Telegram refuses authorized test; viewer cannot send")
        subprocess.run(
            ["docker", "exec", container, "/srv/app/.venv/bin/python", "-c",
             "from app.extension_flags import B15Flags, load_b15_flags, offline_feature_flags; "
             "assert load_b15_flags() == B15Flags(); "
             "assert not any(offline_feature_flags().values()); "
             "from app.extension_flags import telegram_enabled; "
             "assert not telegram_enabled(); "
             "print('PASS: all optional flags off in built image')"],
            check=True, timeout=30,
        )
    finally:
        if container:
            subprocess.run(["docker", "rm", "-f", container], check=False, timeout=30)


if __name__ == "__main__":
    main()
