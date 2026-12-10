"""One JSON error shape for every failure: {"error": {"code", "message", "line"?, "col"?}}.

Messages are safe to show to the user. They never echo submitted input, and they are
never written to logs (only the code and status are).
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

_DEFAULT_CODES = {
    400: "bad_request",
    401: "not_authenticated",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    413: "too_large",
    415: "unsupported_media_type",
    429: "too_many_attempts",
    500: "internal_error",
}


class ApiError(Exception):
    """An error whose message is safe and useful to show to the user."""

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        *,
        line: int | None = None,
        col: int | None = None,
    ) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.line = line
        self.col = col


def error_body(code: str, message: str, line: int | None = None, col: int | None = None) -> dict:
    err: dict = {"code": code, "message": message}
    if line is not None:
        err["line"] = line
    if col is not None:
        err["col"] = col
    return {"error": err}


def error_response(status: int, code: str, message: str, **pos: int | None) -> JSONResponse:
    return JSONResponse(error_body(code, message, **pos), status_code=status)


def install_error_handlers(app: FastAPI, max_upload_bytes: int) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_req: Request, exc: ApiError) -> JSONResponse:
        return error_response(exc.status, exc.code, exc.message, line=exc.line, col=exc.col)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_req: Request, exc: StarletteHTTPException) -> JSONResponse:
        status = exc.status_code
        if status == 413:
            mb = max_upload_bytes / (1024 * 1024)
            message = f"The upload is too large (limit {mb:.0f} MB)."
        elif status == 404:
            message = "Not found."
        elif status == 400:
            # e.g. FastAPI's "There was an error parsing the body" (malformed multipart)
            message = "The request could not be read. Check the upload and try again."
        else:
            message = str(exc.detail) if isinstance(exc.detail, str) else "Request failed."
        return error_response(status, _DEFAULT_CODES.get(status, "error"), message)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_req: Request, exc: RequestValidationError) -> JSONResponse:
        # FastAPI's default 422 body includes the submitted value ("input"), which could be
        # SQL. Report only where the problem is and what kind it is.
        fields = []
        for e in exc.errors():
            loc = ".".join(str(p) for p in e.get("loc", ()) if p not in ("body", "query", "path"))
            fields.append(f"{loc or 'request'} ({e.get('type', 'invalid')})")
        message = "Invalid request: " + ", ".join(fields[:10])
        return error_response(400, "invalid_request", message)
