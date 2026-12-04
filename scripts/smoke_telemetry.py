"""Send synthetic OTLP metric/log/trace and verify all actual backends receive them."""

import json
import time
from collections.abc import Callable

import httpx


def wait_for(description: str, probe: Callable[[], bool], seconds: int = 120) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        try:
            if probe():
                print(f"PASS: {description}", flush=True)
                return
        except (httpx.HTTPError, ValueError):
            pass
        time.sleep(2)
    raise RuntimeError(f"Timed out: {description}")


def main() -> None:
    with httpx.Client(timeout=5) as client:
        for name, url in (
            ("Prometheus", "http://localhost:9090/-/ready"),
            ("Loki", "http://localhost:3100/ready"),
            ("Tempo", "http://localhost:3200/ready"),
        ):
            wait_for(f"{name} ready", lambda url=url: client.get(url).status_code == 200)

        now = time.time_ns()
        stamp = str(now)
        trace_id = "ab" * 16
        span_id = "cd" * 8
        resource = {
            "attributes": [
                {"key": "service.name", "value": {"stringValue": "cha-bagan-smoke"}}
            ]
        }
        payloads = {
            "metrics": {
                "resourceMetrics": [{
                    "resource": resource,
                    "scopeMetrics": [{"metrics": [{
                        "name": "cha_bagan_smoke_gauge",
                        "gauge": {"dataPoints": [{"timeUnixNano": stamp, "asDouble": 7}]},
                    }]}],
                }],
            },
            "logs": {
                "resourceLogs": [{
                    "resource": resource,
                    "scopeLogs": [{"logRecords": [{
                        "timeUnixNano": stamp,
                        "severityText": "ERROR",
                        "body": {"stringValue": "cha-bagan-smoke-log"},
                        "traceId": trace_id,
                        "spanId": span_id,
                    }]}],
                }],
            },
            "traces": {
                "resourceSpans": [{
                    "resource": resource,
                    "scopeSpans": [{"spans": [{
                        "traceId": trace_id,
                        "spanId": span_id,
                        "name": "cha-bagan-smoke-span",
                        "kind": "SPAN_KIND_SERVER",
                        "startTimeUnixNano": str(now - 1_000_000_000),
                        "endTimeUnixNano": stamp,
                        "status": {"code": "STATUS_CODE_ERROR"},
                    }]}],
                }],
            },
        }
        for signal, payload in payloads.items():
            def send(signal: str = signal, payload: dict = payload) -> bool:
                response = client.post(
                    f"http://localhost:4318/v1/{signal}", json=payload
                )
                if response.status_code != 200:
                    return False
                assert not response.json().get("partialSuccess", {}).get(
                    {"metrics": "rejectedDataPoints", "logs": "rejectedLogRecords",
                     "traces": "rejectedSpans"}[signal], 0
                )
                return True

            wait_for(f"Collector accepted {signal}", send)

        def metric_received() -> bool:
            result = client.get(
                "http://localhost:9090/api/v1/query",
                params={"query": "cha_bagan_smoke_gauge"},
            ).raise_for_status().json()
            return any(float(row["value"][1]) == 7 for row in result["data"]["result"])

        def log_received() -> bool:
            result = client.get(
                "http://localhost:3100/loki/api/v1/query_range",
                params={
                    "query": '{service_name="cha-bagan-smoke"} |= "cha-bagan-smoke-log"',
                    "start": str(now - 60_000_000_000),
                    "end": str(time.time_ns()),
                    "limit": 20,
                },
            ).raise_for_status().json()
            return "cha-bagan-smoke-log" in json.dumps(result["data"]["result"])

        def trace_received() -> bool:
            response = client.get(f"http://localhost:3200/api/traces/{trace_id}")
            return response.status_code == 200 and "cha-bagan-smoke-span" in response.text

        wait_for("metric retrieved from Prometheus", metric_received)
        wait_for("log retrieved from Loki", log_received)
        wait_for("trace retrieved from Tempo", trace_received)


if __name__ == "__main__":
    main()
