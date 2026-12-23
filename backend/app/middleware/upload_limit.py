"""Refuse a request body that cannot hold a file within MAX_UPLOAD_MB.

FastAPI parses a form, spooling its files to disk, before the handler and its dependencies run,
so ``save_upload``'s own limit is too late to keep an oversized body off the disk. Bodies sent
without a length are counted by Starlette's ``RequestBodyLimitMiddleware``
(https://starlette.dev/middleware/).
"""

from __future__ import annotations

from collections.abc import Callable

from starlette.datastructures import Headers
from starlette.middleware.body_limit import RequestBodyLimitMiddleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import settings

_MB = 1024 * 1024


class UploadLimitMiddleware:
    """``refuse(request, status, message)`` builds the answer in the API's error shape."""

    def __init__(self, app: ASGIApp, refuse: Callable[[Request, int, str], Response]) -> None:
        self.app = app
        self.refuse = refuse

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        # One more MB for the multipart envelope and the other form fields.
        limit = (settings.MAX_UPLOAD_MB + 1) * _MB
        declared = Headers(scope=scope).get("content-length", "")
        if declared.isdigit() and int(declared) > limit:
            # Answered here: Starlette's own answer to this is plain text.
            message = f"The file is over {settings.MAX_UPLOAD_MB} MB"
            await self.refuse(Request(scope), 413, message)(scope, receive, send)
            return
        await RequestBodyLimitMiddleware(self.app, max_body_size=limit)(scope, receive, send)
