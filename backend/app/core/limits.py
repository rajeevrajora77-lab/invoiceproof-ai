"""Reject oversized requests before their body is read."""

from fastapi import FastAPI, Request

from app.core.errors import LengthRequiredError, PayloadTooLargeError, app_error_response

# Room for the multipart boundaries and form fields around a file of the maximum size.
FORM_OVERHEAD_BYTES = 64 * 1024


def file_too_large(max_bytes: int) -> PayloadTooLargeError:
    limit = max_bytes // (1024 * 1024)
    return PayloadTooLargeError(
        "FILE_TOO_LARGE", f"The file is larger than {limit} MB.", {"max_size_mb": limit}
    )


def register_body_limit(app: FastAPI, max_upload_bytes: int) -> None:
    @app.middleware("http")
    async def limit_body(request: Request, call_next):
        # The server checks that the body really has the declared length. A chunked body
        # declares none, so it could be any size.
        if "transfer-encoding" in request.headers:
            error = LengthRequiredError("LENGTH_REQUIRED", "Send a Content-Length header.")
            return app_error_response(request, error)
        length = request.headers.get("content-length", "0")
        if not length.isdigit() or int(length) > max_upload_bytes + FORM_OVERHEAD_BYTES:
            return app_error_response(request, file_too_large(max_upload_bytes))
        return await call_next(request)
