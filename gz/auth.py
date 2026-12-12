"""Who may talk to the server. Changes asked for by other websites are refused. A shared token is optional on
localhost and required when the server binds beyond it; without one, only requests addressed to a
local name are answered.

The token is accepted as `Authorization: Bearer <token>` (scripts, command-line clients) or as the
`gz_token` cookie, which a browser gets by submitting the sign-in form. Without a token configured
the server refuses to bind to a non-loopback address.
"""
from __future__ import annotations

import hmac
import ipaddress
from urllib.parse import parse_qs, urlsplit

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

COOKIE = "gz_token"
OPEN_PATHS = {"/api/healthz"}
READING = {"GET", "HEAD", "OPTIONS"}  # no route changes anything on these
LOGIN_PAGE = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Groundzero</title><body style="font:16px system-ui;background:#000;color:#ddd;display:grid;place-items:center;height:100vh">
<form method="post" action="/login"><p>This Groundzero server needs its access token.</p>
<input name="token" type="password" autofocus style="font:inherit;padding:8px;width:20em"> <button>Open</button></form>"""


def is_loopback(host: str) -> bool:
    if host in ("localhost", ""):
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_bind(host: str, token: str | None) -> None:
    if not is_loopback(host) and not token:
        raise SystemExit(f"refusing to bind to {host} without server.auth_token (set GZ_SERVER__AUTH_TOKEN)")


def _ok(given: str | None, token: str) -> bool:
    return bool(given) and hmac.compare_digest(given.encode(), token.encode())


def from_another_site(request: Request) -> bool:
    """Whether a browser says a page that isn't this app's sent the request. Such a page can post here without
    asking first, from another port on this machine too. Clients that send neither header aren't browsers."""
    site = request.headers.get("sec-fetch-site")
    if site is not None:  # the browser's own verdict, right even behind a proxy that rewrites Host
        return site not in ("same-origin", "none")
    # Over plain HTTP to anything but localhost only Origin is sent. The scheme is left out: behind an HTTPS proxy
    # the app sees HTTP.
    origin = request.headers.get("origin")
    return origin is not None and urlsplit(origin).netloc.lower() != request.headers.get("host", "").lower()


async def refuse_other_sites(request: Request, call_next) -> Response:
    if request.method not in READING and from_another_site(request):
        return JSONResponse({"detail": "refused: this request came from another website"}, status_code=403)
    return await call_next(request)


async def local_names_only(request: Request, call_next) -> Response:
    """For use without a token. A site can point its own domain name at this machine (DNS rebinding), and its page
    then passes for the app's own, free to read and change everything. The name it asked for gives it away. A token
    needs no such check: the browser doesn't send the app's cookie to another name."""
    try:
        name = urlsplit("//" + request.headers.get("host", "")).hostname
    except ValueError:
        name = None
    if not name or not is_loopback(name):
        return JSONResponse({"detail": "refused: without an access token, Groundzero answers only to localhost, "
                                       "127.0.0.1 or [::1]. To use another name, set GZ_SERVER__AUTH_TOKEN."},
                            status_code=403)
    return await call_next(request)


def middleware(token: str):
    async def mw(request: Request, call_next) -> Response:
        path = request.url.path
        if path in OPEN_PATHS:
            return await call_next(request)
        if path == "/login" and request.method == "POST":
            if from_another_site(request):
                return Response(status_code=403)
            if request.headers.get("content-type", "").split(";")[0] != "application/x-www-form-urlencoded":
                return Response(status_code=415)
            form = bytearray()
            async for chunk in request.stream():
                if len(form) + len(chunk) > 16384:
                    return Response(status_code=413)
                form.extend(chunk)
            given = parse_qs(form.decode("utf-8", "replace")).get("token", [None])[0]
            if _ok(given, token):
                resp = RedirectResponse("/", status_code=303, headers={"Cache-Control": "no-store"})
                resp.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=request.url.scheme == "https",
                                max_age=400 * 86400)
                return resp
            return HTMLResponse(LOGIN_PAGE, status_code=401, headers={"Cache-Control": "no-store"})
        auth = request.headers.get("authorization", "")
        bearer = auth[7:] if auth.lower().startswith("bearer ") else None
        if _ok(bearer, token) or _ok(request.cookies.get(COOKIE), token):
            return await call_next(request)
        if path.startswith("/api/"):
            return JSONResponse({"detail": "token required"}, status_code=401)
        return HTMLResponse(LOGIN_PAGE, status_code=401)
    return mw
