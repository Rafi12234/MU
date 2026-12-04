"""Read-only baseline check; never stamps or mutates an existing Neon database."""
from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import inspect, text

from app.adapters.storage.postgres import Database


def check_schema(db: Database) -> list[str]:
    manifest = json.loads(
        (Path(__file__).resolve().parents[3] / "migrations" / "manifest.json").read_text()
    )
    missing: list[str] = []
    with db.engine.connect() as conn:
        inspector = inspect(conn)
        tables = set(inspector.get_table_names(schema="public"))
        found = {
            "tables": tables,
            "indexes": set(conn.execute(text(
                "SELECT indexname FROM pg_indexes WHERE schemaname='public'"
            )).scalars()),
            "triggers": set(conn.execute(text(
                "SELECT trigger_name FROM information_schema.triggers WHERE trigger_schema='public'"
            )).scalars()),
            "functions": set(conn.execute(text(
                "SELECT routine_name FROM information_schema.routines WHERE routine_schema='public'"
            )).scalars()),
        }
        for kind, expected in manifest.items():
            missing.extend(f"{kind}: {name}" for name in sorted(set(expected) - found[kind]))
        for table, expected_columns in {
            "incidents": {"version", "status", "decision_state", "run_id"},
            "remediation_actions": {"args_digest", "idempotency_key", "precondition_version"},
            "outbox_jobs": {"lease_token", "lease_owner", "lease_expires_at", "dispatch_key"},
            "domain_events": {"audit_seq", "stream_seq", "entity_id"},
            "verifications": {"verification_status", "hold_completed_at", "evidence_ids"},
            "global_agent_control": {"singleton_id"},
        }.items():
            if table in tables:
                columns = {
                    column["name"] for column in inspector.get_columns(table, schema="public")
                }
                missing.extend(f"{table}.{name}" for name in sorted(expected_columns - columns))
    return missing


def main() -> int:
    db = Database.from_env()
    try:
        missing = check_schema(db)
        for entry in missing:
            print(f"Missing: {entry}")
        if not missing:
            print("Baseline object and critical-column presence verified (read-only).")
            print("Review types, defaults, constraints and ownership before manually stamping.")
        return int(bool(missing))
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
