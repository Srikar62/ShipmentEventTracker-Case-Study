from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class AppError(Exception):
    """Domain or validation error converted to a plain-language JSON error response."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _format_validation_error(exc: RequestValidationError) -> str:
    errors = exc.errors()
    if not errors:
        return "The request payload is invalid."

    first = errors[0]
    err_type = first.get("type", "")
    loc = [str(part) for part in first.get("loc", ()) if part not in ("body",)]
    field = loc[-1] if loc else None

    if err_type == "json_invalid":
        return "Request body must be valid JSON."

    if err_type == "missing" and field:
        return f"{field} is required."

    msg = first.get("msg", "Invalid value.")
    if msg.startswith("Value error, "):
        msg = msg[len("Value error, "):]

    if field and not msg.lower().startswith(field.lower()):
        return f"{field}: {msg}"
    if not msg.endswith("."):
        msg += "."
    return msg


def register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers complying with Rule 10 (plain JSON errors)."""

    @app.exception_handler(AppError)
    async def handle_app_error(_request: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content={"error": exc.message})

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(
        _request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return JSONResponse(status_code=400, content={"error": _format_validation_error(exc)})

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        if exc.status_code == 404:
            message = "The requested resource was not found."
        elif exc.status_code == 405:
            message = "This HTTP method is not allowed for this endpoint."
        elif exc.status_code == 400:
            message = str(exc.detail) if exc.detail else "The request could not be processed."
        else:
            message = "The request could not be processed."
        return JSONResponse(status_code=exc.status_code, content={"error": message})

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, _exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content={"error": "An unexpected error occurred while processing the request."},
        )
