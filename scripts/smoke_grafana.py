"""Provisioned Grafana smoke against the real Compose telemetry stack."""
import httpx

from scripts.smoke_telemetry import wait_for


def main() -> None:
    with httpx.Client(
        base_url="http://localhost:3000", auth=("admin", "local-demo-change-me"), timeout=5,
    ) as client:
        wait_for("Grafana ready", lambda: client.get("/api/health").status_code == 200)
        for uid, kind in (("mu-prom", "prometheus"), ("mu-loki", "loki"), ("mu-tempo", "tempo")):
            data = client.get(f"/api/datasources/uid/{uid}").raise_for_status().json()
            assert data["type"] == kind
        dashboard = client.get("/api/dashboards/uid/mu-platform").raise_for_status().json()
        assert len(dashboard["dashboard"]["panels"]) == 8
        data = client.get("/api/datasources/proxy/uid/mu-prom/api/v1/query",
                          params={"query": "cha_bagan_smoke_gauge"}).raise_for_status().json()
        assert any(float(x["value"][1]) == 7 for x in data["data"]["result"])
        print("PASS: Grafana dashboard and three provisioned sources; real Prometheus proxy")


if __name__ == "__main__":
    main()
