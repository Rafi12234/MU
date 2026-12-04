"""Exact Revision 3 SQL baseline; existing Neon databases must be verified and stamped."""
from pathlib import Path

from alembic import op
from sqlalchemy import inspect

revision = "0001_neon_baseline"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    conn = op.get_bind()
    existing = set(inspect(conn).get_table_names(schema="public")) - {"alembic_version"}
    if existing:
        raise RuntimeError(
            "Refusing initial migration on nonempty public schema. "
            "Verify existing schema and explicitly baseline it; do not recreate tables."
        )
    root = Path(__file__).resolve().parents[1]
    conn.exec_driver_sql(
        (root / "schema.sql").read_text(encoding="utf-8"),
        execution_options={"no_parameters": True},
    )
    conn.exec_driver_sql(
        (root / "seed.sql").read_text(encoding="utf-8"),
        execution_options={"no_parameters": True},
    )


def downgrade() -> None:
    raise RuntimeError("Destructive downgrade is intentionally unsupported.")
