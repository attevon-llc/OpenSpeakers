"""Keep other websites from driving the API: cross-site writes, DNS rebinding, WebSockets.

Three checks, for HTTP and WebSocket alike:

* Host: a browser must use a name no outside DNS can point here (an IP address, a name without a
  dot such as this machine's, a local-only suffix such as ``.local`` or ``.lan``) or one listed in
  ALLOWED_HOSTS. Starlette's ``TrustedHostMiddleware``
  matches names and ``*.domain`` only (https://starlette.dev/middleware/): it cannot say "any IP
  address" and would refuse server-side callers too.
* Writes: ``Sec-Fetch-Site`` decides; browsers send it only over HTTPS and to localhost, so
  without it ``Origin`` is compared with ``Host``. The fallback is what the OWASP CSRF cheat sheet
  ("Fetch Metadata headers") requires and Go's ``net/http.CrossOriginProtection`` does.
* WebSockets: CORS does not apply to them, so the same ``Origin`` comparison does.
"""

from __future__ import annotations

import ipaddress
import logging
from collections.abc import Callable
from urllib.parse import urlsplit

from starlette.datastructures import Headers
from starlette.requests import Request
from starlette.responses import Response
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import settings

logger = logging.getLogger(__name__)

# How the containers name the API: the compose service and its Open WebUI network alias. The Vite
# dev server also rewrites Host to the first (frontend/vite.config.ts, changeOrigin).
_SERVICE_HOSTS = {"backend", "openspeakers-api"}
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
# localhost (RFC 6761), mDNS (RFC 6762), home networks (RFC 8375), the private-use TLD ICANN
# reserved in 2024, and the defaults of common home routers.
_LOCAL_SUFFIXES = (".localhost", ".local", ".home.arpa", ".internal", ".lan", ".home")


def _hostname(netloc: str) -> str:
    """The name or address in ``host[:port]``, lower case; empty when it cannot be read."""
    try:
        return (urlsplit(f"//{netloc}").hostname or "").rstrip(".")
    except ValueError:
        return ""


def _is_known_host(name: str) -> bool:
    """A name an attacker's DNS cannot point at this server, or one the owner listed.

    A rebinding page is served under a public domain. A name with no dot (a machine or compose
    service name) or under a suffix public DNS does not serve is resolved on the LAN only.
    """
    if "." not in name or name.endswith(_LOCAL_SUFFIXES):
        return True
    if name in settings.allowed_host_list:
        return True
    try:
        ipaddress.ip_address(name)
    except ValueError:
        return False
    return True


def _is_browser(headers: Headers) -> bool:
    """A page reading its own origin over plain HTTP sends neither Origin nor Sec-Fetch-Site,
    so the headers every browser adds count too. A script cannot remove Accept-Language."""
    if "origin" in headers or "sec-fetch-site" in headers:
        return True
    # "*" is what Node's fetch sends.
    language = headers.get("accept-language", "*")
    return language != "*" or headers.get("user-agent", "").startswith("Mozilla/")


def _is_own_origin(origin: str, host: str) -> bool:
    """Whether a page at ``origin`` is the UI or a listed one, given the Host it asked for.

    The port is not compared: nginx forwards ``$host``, which drops it. Behind a service name the
    request came through the dev server's proxy, so the page's own host has to be a known one.
    """
    if origin in settings.cors_origin_list:
        return True
    page, asked = _hostname(urlsplit(origin).netloc), _hostname(host)
    if not page:
        return False
    return page == asked or (asked in _SERVICE_HOSTS and _is_known_host(page))


def _is_cross_site(headers: Headers) -> bool:
    origin = headers.get("origin")
    if origin in settings.cors_origin_list:
        return False
    site = headers.get("sec-fetch-site")
    if site is not None:
        return site not in ("same-origin", "none")
    return origin is not None and not _is_own_origin(origin, headers.get("host", ""))


class OriginGuardMiddleware:
    """``refuse(request, status, message)`` builds the answer in the API's error shape."""

    def __init__(self, app: ASGIApp, refuse: Callable[[Request, int, str], Response]) -> None:
        self.app = app
        self.refuse = refuse

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        refusal = self._refusal(scope)
        if refusal is None:
            await self.app(scope, receive, send)
            return
        status, message = refusal
        logger.warning("Refused %r: %s", scope["path"], message)
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
        else:
            await self.refuse(Request(scope), status, message)(scope, receive, send)

    @staticmethod
    def _refusal(scope: Scope) -> tuple[int, str] | None:
        headers = Headers(scope=scope)
        name = _hostname(headers.get("host", ""))
        if _is_browser(headers) and not _is_known_host(name):
            return 400, f"Host {name!r} is not allowed; add it to ALLOWED_HOSTS"
        if scope["type"] == "websocket":
            origin = headers.get("origin")  # none: not a browser
            foreign = origin is not None and not _is_own_origin(origin, headers.get("host", ""))
        else:
            foreign = scope["method"] not in _SAFE_METHODS and _is_cross_site(headers)
        return (403, "Cross-site requests are not allowed") if foreign else None
