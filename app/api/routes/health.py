"""Separate process liveness from shared dependency readiness."""
import os
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.api.dependencies import AppState, state
from app.core.domain.errors import DomainError

router = APIRouter(prefix="/health")
State = Annotated[AppState, Depends(state)]


@router.get("/live")
def liveness() -> dict[str, str]:
    return {"status": "alive", "instance_id": os.getenv("API_INSTANCE_ID", "api-local")}


@router.get("/ready")
def readiness(services: State) -> JSONResponse:
    database_ok = worker_ok = False
    try:
        db = services.database()
        database_ok = db.ping()
        if database_ok:
            with db.engine.connect() as conn:
                worker_ok = bool(conn.execute(text("""
                    SELECT EXISTS(SELECT 1 FROM worker_heartbeats
                                  WHERE last_seen_at>now()-interval '30 seconds')
                """)).scalar_one())
    except (SQLAlchemyError, DomainError):
        pass
    require_worker = os.getenv("REQUIRE_WORKER", "false").lower() == "true"
    ready = database_ok and (worker_ok or not require_worker)
    return JSONResponse({
        "status": "ready" if ready else "not_ready",
        "instance_id": os.getenv("API_INSTANCE_ID", "api-local"),
        "postgres": database_ok, "worker": worker_ok,
        "worker_required": require_worker,
    }, status_code=200 if ready else 503)
