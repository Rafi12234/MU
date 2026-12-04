"""Neon-compatible PostgreSQL engine, explicit connection configuration."""
from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Connection, Engine, make_url
from sqlalchemy.exc import SQLAlchemyError


class Database:
    def __init__(self, url: str) -> None:
        parsed = make_url(url)
        if parsed.get_backend_name() != "postgresql":
            raise ValueError("A PostgreSQL connection URL is required")
        parsed = parsed.set(drivername="postgresql+psycopg")
        local = parsed.host in {"localhost", "127.0.0.1", "::1"}
        tls = str(parsed.query.get("sslmode", "disable" if local else "require"))
        if not local and tls not in {"require", "verify-ca", "verify-full"}:
            raise ValueError("Remote PostgreSQL requires TLS")
        self.engine: Engine = create_engine(
            parsed,
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=5,
            pool_timeout=10,
            connect_args={"connect_timeout": 5, "sslmode": tls},
            hide_parameters=True,
        )

    @classmethod
    def from_env(cls) -> Database:
        url = os.getenv("POSTGRES_URL")
        if not url:
            raise ValueError("POSTGRES_URL must be configured outside Git")
        return cls(url)

    @contextmanager
    def transaction(self) -> Iterator[Connection]:
        with self.engine.begin() as conn:
            yield conn

    def ping(self) -> bool:
        try:
            with self.engine.connect() as conn:
                return bool(conn.execute(text("SELECT 1")).scalar_one() == 1)
        except SQLAlchemyError:
            return False

    def close(self) -> None:
        self.engine.dispose()
