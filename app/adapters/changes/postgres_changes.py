"""Search normalized events in a single persisted run; report missing sources."""
from __future__ import annotations

import asyncio
from datetime import datetime

from sqlalchemy import func, select

from app.adapters.storage.repositories import Repositories
from app.core.domain.enums import ChangeSource
from app.core.domain.models import ConfigRevision
from app.core.ports.changes import ChangeBatch


class PostgresChanges:
    def __init__(
        self, repo: Repositories, run_id: str,
        ingested_sources: frozenset[ChangeSource] = frozenset(),
    ) -> None:
        self.repo = repo
        self.run_id = run_id
        self.ingested_sources = ingested_sources

    async def list_changes(
        self, *, repository: str | None = None, path: str | None = None,
        sources: tuple[ChangeSource, ...] | None = None,
        window_start: datetime | None = None, window_end: datetime | None = None,
    ) -> ChangeBatch:
        return await asyncio.to_thread(
            self._list, repository, path, sources, window_start, window_end,
        )

    def _list(
        self, repository: str | None, path: str | None,
        sources: tuple[ChangeSource, ...] | None,
        start: datetime | None, end: datetime | None,
    ) -> ChangeBatch:
        searched = tuple(ChangeSource) if sources is None else sources
        table = self.repo.table("config_revisions")
        event_time = func.coalesce(table.c.effective_at, table.c.synced_at,
                                   table.c.source_event_at, table.c.committed_at)
        stmt = select(table).where(
            table.c.run_id == self.run_id, table.c.source_type.in_(searched),
        )
        if repository is not None:
            stmt = stmt.where(table.c.repository == repository)
        if path is not None:
            stmt = stmt.where(table.c.path == path)
        if start is not None:
            stmt = stmt.where(event_time >= start)
        if end is not None:
            stmt = stmt.where(event_time <= end)
        with self.repo.db.engine.connect() as conn:
            rows = conn.execute(stmt.order_by(event_time, table.c.id).limit(5001)).mappings().all()
        unavailable = {
            source.value: "No ingestion coverage proof" for source in searched
            if source not in self.ingested_sources
        }
        if len(rows) > 5000:
            unavailable["limit"] = "Results truncated; use a smaller time window"
        revisions = []
        for row in rows[:5000]:
            occurred = row["committed_at"] or row["source_event_at"] or row["effective_at"]
            if occurred is None:
                unavailable[row["source_type"]] = "Missing event timestamp"
                continue
            revisions.append(ConfigRevision(
                revision_id=row["id"], source=ChangeSource(row["source_type"]),
                object_kind=row["object_kind"], object_name=row["object_name"],
                field_path=row["field"], previous_value=row["previous_value"] or "",
                current_value=row["current_value"],
                author=row["author"] or row["source_actor"] or "",
                merger=row["merger"], service_account=row["service_account"],
                committed_at=occurred, effective_sync_at=row["effective_at"] or row["synced_at"],
                is_emergency=row["is_emergency"], emergency_id=row["emergency_change_id"],
                self_heal_managed=row["self_heal_enabled"],
            ))
        return ChangeBatch(tuple(revisions), searched, unavailable)
