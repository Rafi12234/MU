"""Internal typed SQLAlchemy table access. Do not expose generic writes as API routes."""
from __future__ import annotations

from typing import Any

from sqlalchemy import MetaData, Table, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from app.adapters.storage.postgres import Database
from app.core.domain.errors import InvalidStateTransitionError, NotFoundError

# All names are application-owned constants, not caller SQL identifiers.
CORE_TABLES = (
    "services", "service_dependencies", "demo_actors", "slo_configs", "slo_config_history",
    "fixture_runs", "request_observations", "metric_series", "log_lines", "trace_spans",
    "config_revisions", "query_records", "incidents", "incident_observations", "attributions",
    "remediation_plans", "remediation_actions", "approvals", "verifications",
    "agent_trajectories", "operator_corrections", "self_alerts", "worker_heartbeats",
    "notifications", "security_events", "restricted_payloads", "global_agent_control",
)
APPEND_ONLY = frozenset({"approvals", "slo_config_history", "operator_corrections"})


class Repositories:
    def __init__(self, db: Database) -> None:
        self.db = db
        metadata = MetaData()
        metadata.reflect(bind=db.engine, schema="public", only=CORE_TABLES)
        self._tables = {name: metadata.tables[f"public.{name}"] for name in CORE_TABLES}

    def table(self, name: str) -> Table:
        if name not in self._tables:
            raise ValueError("Unknown repository table")
        return self._tables[name]

    def list_on(
        self, conn: Connection, name: str, filters: dict[str, Any] | None = None,
        *, limit: int = 1000,
    ) -> list[dict[str, Any]]:
        if not 1 <= limit <= 5000:
            raise ValueError("Invalid row limit")
        table = self.table(name)
        stmt = select(table)
        for key, value in (filters or {}).items():
            stmt = stmt.where(table.c[key] == value)
        stmt = stmt.order_by(*table.primary_key.columns).limit(limit)
        return [dict(row) for row in conn.execute(stmt).mappings()]

    def list(
        self, name: str, filters: dict[str, Any] | None = None, *, limit: int = 1000
    ) -> list[dict[str, Any]]:
        with self.db.engine.connect() as conn:
            return self.list_on(conn, name, filters, limit=limit)

    def insert_on(
        self, conn: Connection, name: str, values: dict[str, Any]
    ) -> dict[str, Any]:
        table = self.table(name)
        row = conn.execute(insert(table).values(**values).returning(*table.c)).mappings().one()
        return dict(row)

    def get_on(self, conn: Connection, name: str, **filters: Any) -> dict[str, Any]:
        if not filters:
            raise ValueError("Exact filters required")
        rows = self.list_on(conn, name, filters, limit=2)
        if not rows:
            raise NotFoundError("Record not found", f"No matching {name} record")
        if len(rows) != 1:
            raise ValueError("Expected unique record")
        return rows[0]

    def update_incident_on(
        self, conn: Connection, incident_id: str, version: int, values: dict[str, Any]
    ) -> dict[str, Any]:
        table = self.table("incidents")
        allowed = {"status", "severity", "severity_reason", "decision_state", "autonomy_level",
                   "attributed_cause", "blast_radius", "error_budget_consumed",
                   "error_budget_remaining", "kill_switch_active", "updated_at"}
        if not values or not set(values) <= allowed:
            raise ValueError("Unsupported incident update")
        row = conn.execute(update(table).where(
            table.c.id == incident_id, table.c.version == version
        ).values(**values, version=version+1).returning(*table.c)).mappings().one_or_none()
        if row is None:
            self.get_on(conn, "incidents", id=incident_id)
            raise InvalidStateTransitionError("Stale incident version", "Reload before retry")
        return dict(row)

    def update_slo_on(
        self, conn: Connection, service: str, version: int, values: dict[str, Any], actor: str
    ) -> dict[str, Any]:
        table = self.table("slo_configs")
        allowed = {"objective", "window_days", "exclusions", "page_burn_rate", "page_windows",
                   "latency_target_ms", "low_traffic_min_requests", "strategy", "updated_at"}
        if not values or not set(values) <= allowed:
            raise ValueError("Unsupported SLO update")
        row = conn.execute(update(table).where(
            table.c.service == service, table.c.config_version == version
        ).values(**values, config_version=version+1).returning(*table.c)).mappings().one_or_none()
        if row is None:
            self.get_on(conn, "slo_configs", service=service)
            raise InvalidStateTransitionError("Stale SLO version", "Reload configuration")
        from sqlalchemy import text

        conn.execute(text("""
            INSERT INTO slo_config_history(slo_id,config_version,config_snapshot,changed_by)
            SELECT id,config_version,to_jsonb(s),:actor FROM slo_configs s WHERE id=:id
        """), {"actor": actor, "id": row["id"]})
        return dict(row)

    def insert_action_on(
        self, conn: Connection, values: dict[str, Any]
    ) -> tuple[dict[str, Any], bool]:
        table = self.table("remediation_actions")
        row = conn.execute(insert(table).values(**values).on_conflict_do_nothing(
            index_elements=[table.c.idempotency_key]
        ).returning(*table.c)).mappings().one_or_none()
        if row is not None:
            return dict(row), False
        previous = self.get_on(
            conn, "remediation_actions", idempotency_key=values["idempotency_key"]
        )
        for key in ("incident_id", "plan_id", "id", "args_digest", "action", "target"):
            if previous[key] != values[key]:
                raise InvalidStateTransitionError(
                    "Idempotency conflict", "Key belongs to other action"
                )
        return previous, True
