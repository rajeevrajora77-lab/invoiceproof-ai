"""Structured request logging. Bodies, passwords and tokens are never logged."""

import logging
import time
import uuid

from fastapi import FastAPI, Request

logger = logging.getLogger("invoiceproof.request")


def configure_logging() -> None:
    formatter = logging.Formatter(
        "%(asctime)sZ level=%(levelname)s logger=%(name)s %(message)s", "%Y-%m-%dT%H:%M:%S"
    )
    formatter.converter = time.gmtime
    handler = logging.StreamHandler()
    handler.setFormatter(formatter)
    root = logging.getLogger("invoiceproof")
    root.handlers = [handler]
    root.setLevel(logging.INFO)


def register_request_logging(app: FastAPI) -> None:
    @app.middleware("http")
    async def log_request(request: Request, call_next):
        request.state.request_id = f"req_{uuid.uuid4().hex[:12]}"
        started = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            response.headers["X-Request-ID"] = request.state.request_id
            return response
        finally:
            logger.info(
                "request_id=%s organisation_id=%s method=%s path=%s status=%s duration_ms=%.0f",
                request.state.request_id,
                getattr(request.state, "organisation_id", None),
                request.method,
                request.url.path,
                status_code,
                (time.perf_counter() - started) * 1000,
            )
