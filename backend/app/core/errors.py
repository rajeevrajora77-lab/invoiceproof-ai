"""Domain exceptions and the handlers that turn them into the standard error envelope."""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pymongo.errors import PyMongoError
from starlette.exceptions import HTTPException

logger = logging.getLogger("invoiceproof.errors")


class AppError(Exception):
    status_code = 400

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details


class BusinessRuleError(AppError):
    status_code = 400


class AuthenticationError(AppError):
    status_code = 401


class NotFoundError(AppError):
    status_code = 404


class ConflictError(AppError):
    status_code = 409


class LengthRequiredError(AppError):
    status_code = 411


class PayloadTooLargeError(AppError):
    status_code = 413


class StorageError(AppError):
    status_code = 500


class ServiceUnavailableError(AppError):
    status_code = 503


def _envelope(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None)
    body = {
        "error": {
            "code": code,
            "message": message,
            "details": details or {},
            "request_id": request_id,
        }
    }
    return JSONResponse(body, status_code=status_code, headers=headers)


def app_error_response(request: Request, exc: AppError) -> JSONResponse:
    headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
    return _envelope(request, exc.status_code, exc.code, exc.message, exc.details, headers)


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return app_error_response(request, exc)

    @app.exception_handler(RequestValidationError)
    def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Only the field and the reason are returned. The submitted value is left out
        # because it can be a password.
        fields = [
            {"field": ".".join(str(part) for part in error["loc"]), "message": error["msg"]}
            for error in exc.errors()
        ]
        return _envelope(
            request, 422, "VALIDATION_ERROR", "Some fields are invalid.", {"fields": fields}
        )

    @app.exception_handler(HTTPException)
    def handle_http_exception(request: Request, exc: HTTPException) -> JSONResponse:
        codes = {404: "ROUTE_NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}
        code = codes.get(exc.status_code, "HTTP_ERROR")
        return _envelope(request, exc.status_code, code, str(exc.detail), headers=exc.headers)

    @app.exception_handler(PyMongoError)
    def handle_database_error(request: Request, exc: PyMongoError) -> JSONResponse:
        # The driver's message can quote stored data, so only its type is logged.
        logger.error(
            "database_error request_id=%s type=%s",
            getattr(request.state, "request_id", None),
            type(exc).__name__,
        )
        return _envelope(
            request, 500, "DATABASE_ERROR", "The service could not complete the request. Try again."
        )

    @app.exception_handler(Exception)
    def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
        return _envelope(request, 500, "INTERNAL_ERROR", "Something went wrong. Try again.")
