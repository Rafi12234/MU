"""Read-only Neon connection probe. Never creates, updates or drops tables."""

import os
import sys

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import SQLAlchemyError


def main() -> int:
    raw_url = os.getenv("POSTGRES_URL", "")
    if not raw_url:
        print("POSTGRES_URL is not set.", file=sys.stderr)
        return 2
    try:
        url = make_url(raw_url)
        if url.get_backend_name() != "postgresql":
            print("Expected a PostgreSQL URL.", file=sys.stderr)
            return 2
        url = url.set(drivername="postgresql+psycopg")
        tls = str(url.query.get("sslmode", "require"))
        if tls not in {"require", "verify-ca", "verify-full"}:
            print("TLS is required for the database probe.", file=sys.stderr)
            return 2
        engine = create_engine(url, connect_args={"connect_timeout": 5, "sslmode": tls})
        try:
            with engine.connect() as connection:
                result = connection.execute(text("SELECT 1")).scalar_one()
            if result != 1:
                print("Unexpected database probe result.", file=sys.stderr)
                return 1
        finally:
            engine.dispose()
    except (SQLAlchemyError, ValueError, ImportError):
        print("Database probe failed; check configuration and connectivity.", file=sys.stderr)
        return 1
    print("PostgreSQL connectivity verified (read-only SELECT 1).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
