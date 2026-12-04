"""Small, allowlisted incident evidence projection for hosted reasoning."""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

from sqlalchemy import select
from sqlalchemy.engine import Connection

from app.adapters.storage.privacy_sanitizer import Denied, sanitize_for_purpose
from app.adapters.storage.repositories import Repositories
from app.core.domain.enums import Role

LOG_PATTERNS = {
    "connection_pool": r"connection.?pool|pool.?exhaust|upstream_cx|pool.?saturat",
    "pending_overflow": r"pending|overflow|overflowed|circuit.break",
    "timeout": r"timeout|timed.out|deadline",
    "upstream_failure": r"upstream|\b503\b|\b502\b",
    "retry": r"retry|retried",
    "rate_limit": r"rate.limit|\b429\b|local_rate",
    "database": r"database|postgres|sql",
    "latency": r"latency|slow",
}
SAFE_VALUE = re.compile(r"^(?:-?\d{1,9}(?:\.\d{1,6})?|true|false|enabled|disabled)$", re.I)


def safe_item(item: dict[str, Any]) -> bool:
    return not isinstance(
        sanitize_for_purpose({"metrics": item}, Role.SRE, "hosted_llm", "incident evidence"),
        Denied,
    )


def diff_value(value: Any) -> str:
    value = str(value)
    return value if SAFE_VALUE.fullmatch(value) else "[non-numeric value withheld]"


def observed_context(
    conn: Connection, repo: Repositories, incident: dict[str, Any],
    links: list[dict[str, Any]],
) -> dict[str, Any]:
    """Only persisted run-scoped linked rows; no raw messages, trace IDs or merchant data."""
    evidence: list[dict[str, Any]] = []
    for kind, table_name, limit in (
        ("log", "log_lines", 4), ("span", "trace_spans", 4), ("metric", "metric_series", 4),
    ):
        ids = [link["observation_id"] for link in links if link["observation_kind"] == kind]
        if not ids:
            continue
        table = repo.table(table_name)
        rows = conn.execute(select(table).where(
            table.c.run_id == incident["run_id"], table.c.id.in_(ids),
        ).order_by(table.c.id)).mappings()
        counts: Counter[tuple[str, str]] = Counter()
        chosen: list[dict[str, Any]] = []
        for row in rows:
            if kind == "log":
                categories = [name for name, pattern in LOG_PATTERNS.items()
                              if re.search(pattern, str(row["message"]), re.I)]
                if not categories:
                    continue
                service = str(row["service"])
                label = ",".join(categories)
                item = {"id": row["id"], "kind": kind, "service": service,
                        "categories": categories, "level": row["level"],
                        "time": row["timestamp"].isoformat()}
            elif kind == "span":
                attrs = row["attributes"] or {}
                status = str(attrs.get("otel_status", ""))
                code = row["status_code"]
                if not (status in {"ERROR", "STATUS_CODE_ERROR"}
                        or (isinstance(code, int) and code >= 400)):
                    continue
                service = str(row["service"])
                label = str(attrs.get("operation", ""))[:100]
                if not re.fullmatch(r"[A-Za-z0-9_. /:-]{1,100}", label):
                    label = "[operation withheld]"
                item = {"id": row["id"], "kind": kind, "service": service,
                        "operation": label, "http_status": code, "span_status": status,
                        "duration_ms": round(float(row["duration_ns"]) / 1_000_000, 2),
                        "time": row["started_at"].isoformat()}
            else:
                service = str((row["labels"] or {}).get("service", "unknown"))
                label = str(row["name"])
                item = {"id": row["id"], "kind": kind, "service": service,
                        "metric": label, "value": float(row["value"]),
                        "time": row["window_end"].isoformat()}
            if not safe_item(item):
                continue
            key = (service, label)
            counts[key] += 1
            if counts[key] == 1:
                chosen.append(item)
            elif kind == "metric":
                # Maximum observed sample per series; not an inferred rate.
                for i, old in enumerate(chosen):
                    if old["service"] == service and old["metric"] == label:
                        if float(item["value"]) > float(old["value"]):
                            chosen[i] = item
                        break
        evidence.extend(chosen[:limit])
    return {"source": "persisted linked fixture observations", "observations": evidence}
