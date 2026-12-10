"""FastAPI dependencies shared by the routers."""

from __future__ import annotations

import hmac
import secrets

from fastapi import Request

from .config import Config
from .errors import ApiError
from .session_store import JobStore

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def get_config(request: Request) -> Config:
    return request.app.state.config


def get_store(request: Request) -> JobStore:
    return request.app.state.job_store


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


def session_jobs(request: Request) -> list[str]:
    ids = request.session.get("jobs", [])
    return [i for i in ids if isinstance(i, str)] if isinstance(ids, list) else []


def set_session_jobs(request: Request, ids: list[str]) -> None:
    request.session["jobs"] = ids
