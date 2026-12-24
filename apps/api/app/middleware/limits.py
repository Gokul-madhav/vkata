"""Largest request body, and a browser-safety header on every response.

Without a cap, one unauthenticated request could fill the memory (a webhook or form body is read
whole) or the disk (an upload is spooled before a route sees it). Routes keep their own, smaller
limits. Pure ASGI: also counts bodies sent without a length.
"""

from __future__ import annotations

from fastapi import HTTPException
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import error_body
from app.core.settings import ApiSettings

MB = 1024 * 1024
MAX_JSON = 4 * MB  # the largest normal body: a batch of transcript lines
MAX_PICTURE = 8 * MB
TOO_LARGE = "The request is too large."


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp, settings: ApiSettings) -> None:
        self.app = app
        uploads = (settings.knowledge_max_upload_mb * MB, settings.contact_import_max_mb * MB)
        self.max_upload = max(MAX_PICTURE, *uploads) + MB  # room for the form around the file

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = dict(scope.get("headers") or [])
        upload = headers.get(b"content-type", b"").lower().startswith(b"multipart/")
        limit = self.max_upload if upload else MAX_JSON
        seen = 0

        async def counted() -> Message:
            nonlocal seen
            message = await receive()
            seen += len(message.get("body") or b"")
            if seen > limit:
                raise HTTPException(413, TOO_LARGE)
            return message

        async def safe_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                sent = message.get("headers") or []
                if not any(k.lower() == b"x-content-type-options" for k, _ in sent):
                    message["headers"] = [*sent, (b"x-content-type-options", b"nosniff")]
            await send(message)

        length = headers.get(b"content-length", b"")
        if length.isdigit() and int(length) > limit:
            response = JSONResponse(error_body("payload_too_large", TOO_LARGE), 413)
            await response(scope, receive, safe_send)
            return
        await self.app(scope, counted, safe_send)
