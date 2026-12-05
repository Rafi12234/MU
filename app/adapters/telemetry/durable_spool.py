"""Durable bounded OTLP queue for a shared local filesystem.

Acknowledged keys are not sent again. Expired leases are reclaimed; an HTTP
response lost after collector acceptance can cause at-least-once duplicates.
"""
from __future__ import annotations

import json
import sqlite3
import time
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any


class DurableSpool:
    def __init__(self, path: Path, capacity: int = 10000) -> None:
        if capacity < 1:
            raise ValueError("Spool capacity must be positive")
        self.path, self.capacity = path, capacity
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        path.touch(mode=0o600, exist_ok=True)
        with self.transaction() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS spool (
                    key TEXT PRIMARY KEY, signal TEXT NOT NULL, payload TEXT,
                    state TEXT NOT NULL, attempts INTEGER NOT NULL DEFAULT 0,
                    lease TEXT, lease_until REAL, created REAL NOT NULL
                )
            """)

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=10)
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def enqueue(self, key: str, signal: str, payload: dict[str, Any]) -> str:
        if signal not in {"metrics", "logs", "traces"}:
            raise ValueError("Unsupported OTLP signal")
        body = json.dumps(payload, allow_nan=False, separators=(",", ":"))
        size = len(body.encode())
        if size > 8 * 1024 * 1024:
            return "FULL"
        with self.transaction() as conn:
            row = conn.execute("SELECT state FROM spool WHERE key=?", (key,)).fetchone()
            if row is not None:
                return str(row[0])
            count, used = conn.execute(
                "SELECT count(*),coalesce(sum(length(CAST(payload AS BLOB))),0) "
                "FROM spool WHERE state <> 'DONE'"
            ).fetchone()
            if count >= self.capacity or used + size > 128 * 1024 * 1024:
                return "FULL"
            conn.execute(
                "INSERT INTO spool(key,signal,payload,state,created) VALUES(?,?,?,'PENDING',?)",
                (key, signal, body, time.time()),
            )
            return "PENDING"

    def claim(self, key: str | None = None) -> tuple[str, str, dict[str, Any], str] | None:
        now = time.time()
        with self.transaction() as conn:
            sql = """SELECT key,signal,payload FROM spool
                     WHERE (state='PENDING' OR (state='LEASED' AND lease_until<=?))"""
            args: tuple[Any, ...] = (now,)
            if key is not None:
                sql += " AND key=?"
                args += (key,)
            row = conn.execute(sql + " ORDER BY created,key LIMIT 1", args).fetchone()
            if row is None:
                return None
            lease = uuid.uuid4().hex
            conn.execute(
                "UPDATE spool SET state='LEASED',lease=?,lease_until=?,attempts=attempts+1 "
                "WHERE key=?", (lease, now + 60, row[0]),
            )
            return str(row[0]), str(row[1]), dict(json.loads(row[2])), lease

    def finish(self, key: str, lease: str, accepted: bool) -> bool:
        with self.transaction() as conn:
            if accepted:
                cursor = conn.execute(
                    "UPDATE spool SET state='DONE',payload=NULL,lease=NULL,lease_until=NULL "
                    "WHERE key=? AND lease=? AND state='LEASED'", (key, lease),
                )
            else:
                cursor = conn.execute(
                    "UPDATE spool SET state='PENDING',lease=NULL,lease_until=NULL "
                    "WHERE key=? AND lease=? AND state='LEASED'", (key, lease),
                )
            return cursor.rowcount == 1
