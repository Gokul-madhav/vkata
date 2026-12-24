"""Consistent error envelope: {"error": {"code", "message", "details"?, "request_id"}}.

See docs/api-contract.md "Conventions". Unhandled exceptions never leak internals to clients.
"""

from __future__ import annotations

import logging
from http import HTTPStatus
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from shared_schemas.logging import get_request_id

log = logging.getLogger(__name__)

_CODES = {
    400: "bad_request",
    401: "unauthorized",
    403: "forbidden",
    404: "not_found",
    405: "method_not_allowed",
    409: "conflict",
    413: "payload_too_large",
    422: "validation_error",
    429: "rate_limited",
    503: "service_unavailable",
}


class AppError(Exception):
    """Raise from services and routes for an expected, client-visible error."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: Any | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details
        self.headers = headers


def error_body(code: str, message: str, details: Any | None = None) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message, "request_id": get_request_id()}
    if details is not None:
        error["details"] = details
    return {"error": error}


async def _app_error(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, AppError):  # pragma: no cover - registered for AppError only
        raise exc
    body = error_body(exc.code, exc.message, exc.details)
    return JSONResponse(body, exc.status_code, headers=exc.headers)


async def _http_error(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, StarletteHTTPException):  # pragma: no cover
        raise exc
    code = _CODES.get(exc.status_code, "http_error")
    message = exc.detail if isinstance(exc.detail, str) else HTTPStatus(exc.status_code).phrase
    return JSONResponse(error_body(code, message), exc.status_code, headers=exc.headers)


async def _validation_error(_: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, RequestValidationError):  # pragma: no cover
        raise exc
    details = [
        {
            "loc": list(e.get("loc", ())),
            "msg": str(e.get("msg", "")).removeprefix("Value error, "),  # pydantic's own words
            "type": e.get("type", ""),
        }
        for e in exc.errors()
    ]
    return JSONResponse(error_body("validation_error", "Request is invalid", details), 422)


# Postgres can't store these: a NUL character (text, JSON), half an emoji, a number too large.
_BAD_TEXT = ("22021", "22P05")
UNREADABLE = (
    "The text has a character that can't be saved. Type it again, or paste it as plain text."
)


def _unstorable(exc: DBAPIError) -> str | None:
    """What to tell the sender when the database refused a value they sent, else None."""
    state = getattr(exc.orig, "sqlstate", None)
    half_emoji = state == "22P02" and "type json" in str(exc.orig)
    if state in _BAD_TEXT or half_emoji or "surrogates not allowed" in str(exc.orig):
        return UNREADABLE
    if state == "22003" or "out of int" in str(exc.orig):
        return "A number is too large."
    return None


async def _database_error(request: Request, exc: Exception) -> JSONResponse:
    """The one place every text input ends at: a value that can't be stored is the sender's
    mistake (422), not a crash."""
    if isinstance(exc, DBAPIError) and (message := _unstorable(exc)):
        log.warning("value refused by the database", extra={"path": request.url.path})
        return JSONResponse(error_body("invalid_text", message), 422)
    return await _unhandled(request, exc)


async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
    log.error("unhandled error", exc_info=exc)
    return JSONResponse(error_body("internal_error", "Something went wrong"), 500)


class CrashMiddleware:
    """Answers a crash inside the CORS layer. The framework's own handler runs outside it, and
    a browser hides such an answer: the web app would say "check your internet"."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def watched(message: Message) -> None:
            nonlocal started
            started = started or message["type"] == "http.response.start"
            await send(message)

        try:
            await self.app(scope, receive, watched)
        except Exception as exc:
            if started:
                raise
            response = await _unhandled(Request(scope), exc)
            await response(scope, receive, send)


def install_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(DBAPIError, _database_error)
    app.add_exception_handler(Exception, _unhandled)
