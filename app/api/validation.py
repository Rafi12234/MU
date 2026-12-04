"""Stable §12 public error envelope; never expose exception internals."""
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from starlette.exceptions import HTTPException

from app.core.domain.enums import ErrorCode
from app.core.domain.errors import DomainError


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def domain_error(_request: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(exc.to_dict(), status_code=exc.http_status)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_request: Request, exc: RequestValidationError) -> JSONResponse:
        fields = ", ".join(".".join(map(str, err["loc"])) for err in exc.errors())
        return JSONResponse({
            "error": ErrorCode.INVALID_INPUT.value, "message": "Invalid request",
            "detail": f"Check required fields/types: {fields}",
        }, status_code=422)

    @app.exception_handler(IntegrityError)
    async def conflict(_request: Request, _exc: IntegrityError) -> JSONResponse:
        return JSONResponse({
            "error": ErrorCode.INVALID_STATE_TRANSITION.value, "message": "Database conflict",
            "detail": "Reload the record and retry after reviewing current state",
        }, status_code=409)

    @app.exception_handler(SQLAlchemyError)
    async def db_error(_request: Request, _exc: SQLAlchemyError) -> JSONResponse:
        return JSONResponse({
            "error": ErrorCode.DEPENDENCY_UNAVAILABLE.value,
            "message": "Database unavailable", "detail": "Review database connection and schema",
        }, status_code=503)

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, exc: HTTPException) -> JSONResponse:
        code = ErrorCode.NOT_FOUND if exc.status_code == 404 else ErrorCode.INVALID_INPUT
        return JSONResponse({
            "error": code.value, "message": "HTTP request failed",
            "detail": "Check route and request method",
        }, status_code=exc.status_code)
