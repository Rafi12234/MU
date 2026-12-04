"""FastAPI composition for authenticated reads and configuration commands."""
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.adapters.storage.postgres import Database
from app.adapters.telemetry.self_metrics import install_metrics
from app.api.auth import router as auth_router
from app.api.dependencies import AppState
from app.api.routes.commands import router as command_router
from app.api.routes.extensions import router as extension_router
from app.api.routes.health import router as health_router
from app.api.routes.learning import router as learning_router
from app.api.routes.operations import router as operations_router
from app.api.routes.read import router as read_router
from app.api.routes.replay import router as replay_router
from app.api.routes.verification import router as verification_router
from app.api.validation import install_error_handlers


def create_app(db: Database | None = None) -> FastAPI:
    services = AppState(db)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        yield
        services.close()

    app = FastAPI(title="CHA-BAGAN OPS AI", version="0.1.0", lifespan=lifespan)
    app.state.services = services
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:5170", "http://127.0.0.1:5170"],
        allow_methods=["GET", "POST", "PUT", "PATCH"],
        allow_headers=["Authorization", "Content-Type"],
    )
    install_error_handlers(app)
    install_metrics(app)
    app.include_router(health_router)
    app.include_router(auth_router)
    app.include_router(read_router)
    app.include_router(command_router)
    app.include_router(verification_router)
    app.include_router(learning_router)
    app.include_router(replay_router)
    app.include_router(operations_router)
    app.include_router(extension_router)
    return app


app = create_app()
