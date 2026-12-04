"""Lazy DB injection keeps liveness available during dependency outages."""
from __future__ import annotations

import threading

from fastapi import Request

from app.adapters.storage.postgres import Database
from app.adapters.storage.repositories import Repositories
from app.core.domain.errors import DependencyUnavailableError


class AppState:
    def __init__(self, db: Database | None = None) -> None:
        self.db = db
        self._repo: Repositories | None = None
        self._lock = threading.Lock()

    def database(self) -> Database:
        with self._lock:
            if self.db is None:
                try:
                    self.db = Database.from_env()
                except ValueError as exc:
                    raise DependencyUnavailableError(
                        "Database not configured", "Set private POSTGRES_URL"
                    ) from exc
            return self.db

    def repositories(self) -> Repositories:
        db = self.database()
        with self._lock:
            if self._repo is None:
                self._repo = Repositories(db)
            return self._repo

    def close(self) -> None:
        if self.db is not None:
            self.db.close()


def state(request: Request) -> AppState:
    instance = request.app.state.services
    if not isinstance(instance, AppState):
        raise RuntimeError("App state not configured")
    return instance
