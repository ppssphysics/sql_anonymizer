"""FastAPI dependencies shared by the routers."""

from __future__ import annotations

import hmac
import secrets
import time
import uuid
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from .config import Config
from .db import User, get_db
from .errors import ApiError
from .repositories import UserRepository

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def get_config(request: Request) -> Config:
    return request.app.state.config


def csrf_token(request: Request) -> str:
    """The session's CSRF token, created on first use."""
    tok = request.session.get("csrf")
    if not isinstance(tok, str):
        tok = secrets.token_urlsafe(32)
        request.session["csrf"] = tok
    return tok


def csrf_protect(request: Request) -> None:
    """Every state-changing request must echo the session's token in X-CSRF-Token.

    Installed as an application-wide dependency, so a new route cannot forget it.
    """
    if request.method in SAFE_METHODS:
        return
    sent = request.headers.get("x-csrf-token", "")
    expected = request.session.get("csrf")
    if not isinstance(expected, str) or not hmac.compare_digest(sent, expected):
        raise ApiError(403, "csrf_failed", "Invalid or missing CSRF token. Reload the page and try again.")


DbSession = Annotated[Session, Depends(get_db, scope="function")]


def current_user(request: Request, db: DbSession) -> User:
    """The logged-in, active user, or 401. Re-checked on every request, so disabling an
    account takes effect immediately."""
    raw = request.session.get("user_id")
    user = None
    if isinstance(raw, str):
        try:
            user = UserRepository(db).get(uuid.UUID(raw))
        except ValueError:
            user = None
    if user is None or not user.is_active:
        if raw is not None:
            request.session.clear()
        raise ApiError(401, "not_authenticated", "Please log in.")
    _touch(request)
    return user


_SLIDE_SECONDS = 300
_clock = time.time  # patched in tests


def _touch(request: Request) -> None:
    """Sliding expiry: the session cookie is only re-sent when the session changes, so record
    activity in 5-minute steps. The cookie (Max-Age = SESSION_TTL_HOURS) is then renewed at most
    every 5 minutes while the user is active, and expires after SESSION_TTL_HOURS of inactivity."""
    step = int(_clock() // _SLIDE_SECONDS)
    if request.session.get("seen") != step:
        request.session["seen"] = step


def require_ready_user(user: Annotated[User, Depends(current_user)]) -> User:
    """A logged-in user who has no pending forced password change."""
    if user.must_change_password:
        raise ApiError(403, "password_change_required", "Please change your temporary password first.")
    return user


def require_admin(user: Annotated[User, Depends(require_ready_user)]) -> User:
    if user.role != "admin":
        raise ApiError(403, "forbidden", "Administrators only.")
    return user


CurrentUser = Annotated[User, Depends(current_user)]
ReadyUser = Annotated[User, Depends(require_ready_user)]
AdminUser = Annotated[User, Depends(require_admin)]


def record_failure(request: Request, action: str, exc: ApiError, *, user_id: uuid.UUID | None,
                   job_id: uuid.UUID | None = None, **details: object) -> None:
    """Audit a refused or failed action in its own transaction (the request's is rolled back)."""
    from .audit import record_now

    outcome = "denied" if exc.status in (401, 403, 404) else "error"
    record_now(request.app.state.session_factory, request, action, outcome, user_id=user_id,
               job_id=job_id, error_code=exc.code, **details)
