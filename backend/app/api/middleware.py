"""Request size limit and centralised error responses."""

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.core.errors import AppError

logger = logging.getLogger(__name__)


def error_response(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status_code)


class RequestSizeLimit:
    """Reject bodies that are too large, or that do not declare a length."""

    def __init__(self, app, max_bytes: int):
        self._app = app
        self._max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = dict(scope["headers"])
            length = headers.get(b"content-length", b"0")
            response = None
            if b"transfer-encoding" in headers:
                response = error_response(411, "length_required", "Content-Length is required.")
            elif not length.isdigit() or int(length) > self._max_bytes:
                response = error_response(413, "request_too_large", "The request is too large.")
            if response:
                await response(scope, receive, send)
                return
        await self._app(scope, receive, send)


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError):
        return error_response(exc.status_code, exc.code, exc.message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        first = exc.errors()[0]
        field = ".".join(str(part) for part in first["loc"][1:]) or "request"
        return error_response(422, "validation_error", f"{field}: {first['msg']}")

    @app.exception_handler(HTTPException)
    async def http_error(_: Request, exc: HTTPException):
        return error_response(exc.status_code, "http_error", str(exc.detail))

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        logger.error("unhandled_error", exc_info=exc, extra={"path": request.url.path})
        return error_response(500, "internal_error", "Something went wrong on the server.")
