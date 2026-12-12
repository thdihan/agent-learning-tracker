"""REST for accounts (``/api/auth``) and the middleware that picks the account for every request.

The dashboard signs in with a session cookie (HttpOnly, SameSite=Lax); agents send their own
account's token as ``Authorization: Bearer <token>``. Either way the request then runs in that
account's data space (``auth.acting_as``).
"""

from __future__ import annotations

import hmac
from http.cookies import SimpleCookie
from typing import Any
from urllib.parse import parse_qs, urlparse

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.types import ASGIApp, Receive, Scope, Send

from . import auth, mailer
from .config import base_settings

COOKIE = "lt_session"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


# --- middleware -------------------------------------------------------------------------------


def _query_param(scope: Scope, name: str) -> str | None:
    values = parse_qs(scope.get("query_string", b"").decode()).get(name)
    return values[0] if values else None


def _bearer(headers: dict[bytes, bytes], scope: Scope) -> str | None:
    value = headers.get(b"authorization", b"").decode()
    if value.startswith("Bearer "):
        return value.removeprefix("Bearer ").strip() or None
    return _query_param(scope, "token")  # EventSource cannot send headers


def _cookie(headers: dict[bytes, bytes], name: str) -> str | None:
    raw = headers.get(b"cookie", b"").decode("latin-1")
    if not raw:
        return None
    jar: SimpleCookie = SimpleCookie()
    try:
        jar.load(raw)
    except Exception:  # noqa: BLE001 - a malformed cookie header is just no cookie
        return None
    morsel = jar.get(name)
    return morsel.value if morsel else None


def _same_origin(headers: dict[bytes, bytes]) -> bool:
    """A browser's cross-site write carries an Origin of another host: refuse those."""
    origin = headers.get(b"origin", b"").decode()
    if not origin or origin == "null":
        return not origin
    host = headers.get(b"host", b"").decode()
    return urlparse(origin).netloc == host


class AuthMiddleware:
    """Guards /api and /mcp and runs each request in its account's data space.

    With ``LT_AUTH=off`` it only checks the optional shared ``LT_API_TOKEN``, as before accounts."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        if path == "/mcp":  # clients are configured with .../mcp; the mount lives at /mcp/
            scope = {**scope, "path": "/mcp/", "raw_path": b"/mcp/"}
        guarded = path.startswith("/mcp") or (path.startswith("/api") and path != "/api/health")
        settings = base_settings()
        headers = dict(scope.get("headers") or [])

        if settings.auth == "off":
            token = settings.api_token
            supplied = _bearer(headers, scope)
            if token and guarded and (not supplied or not hmac.compare_digest(supplied, token)):
                if path.startswith("/mcp"):
                    await _deny_agent(scope, receive, send, bool(supplied))
                else:
                    await _deny(scope, receive, send, 401, "Missing or invalid token")
                return
            await self.app(scope, receive, send)
            return

        if not guarded:
            await self.app(scope, receive, send)
            return
        user = None
        session = _cookie(headers, COOKIE)
        if session:
            user = auth.user_for_session(session)
            if user is not None and scope.get("method") not in SAFE_METHODS and not _same_origin(headers):
                await _deny(scope, receive, send, 403, "Cross-site request refused.")
                return
        supplied = _bearer(headers, scope)
        if user is None and supplied:
            user = auth.user_for_token(supplied)
        if user is None and path.startswith("/mcp"):
            await _deny_agent(scope, receive, send, bool(supplied))
            return
        if user is None and not path.startswith("/api/auth/"):
            await _deny(scope, receive, send, 401, "Sign in to continue.", "auth_required")
            return
        with auth.acting_as(user):
            await self.app(scope, receive, send)


async def _deny(
    scope: Scope, receive: Receive, send: Send, status: int, detail: str, code: str = "", **headers: str
) -> None:
    body: dict[str, str] = {"detail": detail}
    if code:
        body["code"] = code
    await JSONResponse(body, status_code=status, headers=headers or None)(scope, receive, send)


AGENT_TOKEN_HELP = (
    "Create an agent token in the dashboard (Settings > Agent tokens) and add it to your MCP client "
    "as the header 'Authorization: Bearer <token>'."
)


async def _deny_agent(scope: Scope, receive: Receive, send: Send, supplied: bool) -> None:
    """Refuse an MCP request with a reason the agent's client can show.

    The ``WWW-Authenticate`` header follows RFC 6750, so clients report that the server wants a
    bearer token instead of failing with a bare connection error."""
    if supplied:
        detail = "This agent token is not valid: it was revoked or mistyped. " + AGENT_TOKEN_HELP
        error = "invalid_token"
        challenge = 'Bearer realm="learning-tracker", error="invalid_token", error_description="Agent token not valid"'
    else:
        detail, error = "The tracker now needs an agent token. " + AGENT_TOKEN_HELP, "token_required"
        challenge = 'Bearer realm="learning-tracker"'
    await _deny(scope, receive, send, 401, detail, error, **{"WWW-Authenticate": challenge})


# --- routes -----------------------------------------------------------------------------------


class Register(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=1024)
    name: str = Field(default="", max_length=120)


class Login(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=1024)


class Forgot(BaseModel):
    email: str = Field(max_length=254)


class Reset(BaseModel):
    email: str = Field(max_length=254)
    code: str = Field(max_length=12)
    password: str = Field(max_length=1024)


class PasswordChange(BaseModel):
    current_password: str = Field(max_length=1024)
    new_password: str = Field(max_length=1024)


class Profile(BaseModel):
    name: str = Field(max_length=120)


class TokenNew(BaseModel):
    name: str = Field(default="Agent", max_length=80)


def _refuse(exc: auth.AuthError) -> HTTPException:
    return HTTPException(exc.status, str(exc))


def _signed_in(response: Response, request: Request, user: auth.User) -> dict[str, Any]:
    token = auth.start_session(user)
    response.set_cookie(
        COOKIE,
        token,
        max_age=base_settings().session_days * 86400,
        httponly=True,
        samesite="lax",
        secure=request.url.scheme == "https",
        path="/",
    )
    return _session(user)


def _session(user: auth.User | None) -> dict[str, Any]:
    settings = base_settings()
    if settings.auth == "off":
        return {"mode": "off", "user": None, "registration_open": False, "email_enabled": False}
    return {
        "mode": "accounts",
        "user": auth.user_dict(user) if user else None,
        "registration_open": auth.registration_open(),
        "has_accounts": auth.count_users() > 0,
        "email_enabled": mailer.enabled(settings),
    }


def _require_user() -> auth.User:
    user = auth.current_user()
    if user is None:
        raise HTTPException(401, "Sign in to continue.")
    return user


def _require_accounts() -> None:
    if base_settings().auth == "off":
        raise HTTPException(404, "Accounts are turned off on this tracker (LT_AUTH=off).")


def router() -> APIRouter:
    api = APIRouter(prefix="/api/auth")

    @api.get("/session")
    def session() -> dict[str, Any]:
        """Who is signed in (user is null when nobody is), and what this tracker offers."""
        return _session(auth.current_user())

    @api.post("/register")
    def register(body: Register, request: Request, response: Response) -> dict[str, Any]:
        _require_accounts()
        try:
            user = auth.register(body.email, body.password, body.name)
        except auth.AuthError as exc:
            raise _refuse(exc) from exc
        return _signed_in(response, request, user)

    @api.post("/login")
    def login(body: Login, request: Request, response: Response) -> dict[str, Any]:
        _require_accounts()
        try:
            user = auth.authenticate(body.email, body.password)
        except auth.AuthError as exc:
            raise _refuse(exc) from exc
        return _signed_in(response, request, user)

    @api.post("/logout")
    def logout(request: Request, response: Response) -> dict[str, Any]:
        token = request.cookies.get(COOKIE)
        if token:
            auth.end_session(token)
        response.delete_cookie(COOKIE, path="/")
        return _session(None)

    @api.post("/forgot")
    def forgot(body: Forgot) -> dict[str, Any]:
        """Email a reset code. The answer is the same whether or not the account exists."""
        _require_accounts()
        found = auth.request_reset(body.email)
        if found is not None:
            user, code = found
            subject, text = mailer.reset_code_message(user.name, code, auth.RESET_MINUTES)
            try:
                mailer.send(user.email, subject, text)
            except mailer.MailError as exc:
                raise HTTPException(502, str(exc)) from exc
        return {"sent": True, "email_enabled": mailer.enabled(), "minutes": auth.RESET_MINUTES}

    @api.post("/reset")
    def reset(body: Reset, request: Request, response: Response) -> dict[str, Any]:
        _require_accounts()
        try:
            user = auth.reset_password(body.email, body.code, body.password)
        except auth.AuthError as exc:
            raise _refuse(exc) from exc
        return _signed_in(response, request, user)

    @api.post("/password")
    def change_password(body: PasswordChange, request: Request, response: Response) -> dict[str, Any]:
        """Change the password. Every other sign-in ends; this browser stays signed in."""
        user = _require_user()
        try:
            auth.change_password(user, body.current_password, body.new_password)
        except auth.AuthError as exc:
            raise _refuse(exc) from exc
        return _signed_in(response, request, user)

    @api.patch("/me")
    def update_me(body: Profile) -> dict[str, Any]:
        user = _require_user()
        try:
            return _session(auth.rename(user, body.name))
        except auth.AuthError as exc:
            raise _refuse(exc) from exc

    @api.get("/tokens")
    def tokens() -> list[dict[str, Any]]:
        return [auth.token_dict(t) for t in auth.list_tokens(_require_user())]

    @api.post("/tokens")
    def new_token(body: TokenNew) -> dict[str, Any]:
        """A new agent token. Its value is shown this once."""
        row, value = auth.create_token(_require_user(), body.name)
        return {**auth.token_dict(row), "token": value}

    @api.delete("/tokens/{token_id}")
    def revoke(token_id: int) -> dict[str, Any]:
        try:
            auth.revoke_token(_require_user(), token_id)
        except auth.AuthError as exc:
            raise _refuse(exc) from exc
        return {"revoked": token_id}

    return api
