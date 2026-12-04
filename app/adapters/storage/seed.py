"""Idempotent reference seeding. Never fabricates incidents or model results."""
from pathlib import Path

from app.adapters.storage.postgres import Database


def seed(db: Database) -> None:
    path = Path(__file__).resolve().parents[3] / "migrations" / "seed.sql"
    with db.transaction() as conn:
        conn.exec_driver_sql(
            path.read_text(encoding="utf-8"), execution_options={"no_parameters": True}
        )


def main() -> None:
    db = Database.from_env()
    try:
        seed(db)
    finally:
        db.close()


if __name__ == "__main__":
    main()
