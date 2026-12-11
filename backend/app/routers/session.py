"""Session, login, logout, password change and UI configuration."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response

from sqlanon.prompt import AI_INSTRUCTIONS

from ..auth import (
    LOGIN_FAILED_MESSAGE,
    PasswordPolicyError,
    attempt_login,
    check_password_policy,
    hash_password,
    verify_password,
)
from ..audit import AuditLog
from ..config import Config
from ..db import User
from ..deps import CurrentUser, DbSession, ReadyUser, csrf_token, current_user, get_config, record_failure
from ..errors import ApiError
from ..schemas import (
    AppConfig,
    ErrorResponse,
    LoginRequest,
    PasswordChangeRequest,
    SemanticNamingInfo,
    SessionInfo,
    UserInfo,
)
from ..semantic import availability

router = APIRouter(tags=["session"])


def _session_info(request: Request, user: User | None) -> SessionInfo:
    return SessionInfo(
        authenticated=user is not None,
        user=None if user is None else UserInfo(
            username=user.username, role=user.role,  # type: ignore[arg-type]
            must_change_password=user.must_change_password,
        ),
        csrf_token=csrf_token(request),
    )


@router.get("/session", response_model=SessionInfo)
def get_session(request: Request, db: DbSession) -> SessionInfo:
    """Who am I. Open to everyone: it is how the frontend gets its CSRF token."""
    try:
        user: User | None = current_user(request, db)
    except ApiError:
        user = None
    return _session_info(request, user)


@router.post("/login", response_model=SessionInfo, responses={401: {"model": ErrorResponse}})
def login(
    request: Request, body: LoginRequest, db: DbSession, cfg: Annotated[Config, Depends(get_config)]
) -> SessionInfo:
    result = attempt_login(
        db, body.username, body.password,
        max_failures=cfg.LOGIN_MAX_FAILURES, lock_minutes=cfg.LOGIN_LOCK_MINUTES,
    )
    audit = AuditLog(db, request)
    if result.user is None:
        # The typed username is never recorded: only the id of an existing account it matched.
        audit.record("login_failed", "denied", user_id=result.known_user_id)
        # Failed-attempt counters (and the event) must be saved even though the request fails.
        db.commit()
        raise ApiError(401, "login_failed", LOGIN_FAILED_MESSAGE)
    audit.record("login", user_id=result.user.id, role=result.user.role)
    # New session on login (prevents session fixation): only the user id and a fresh CSRF token.
    request.session.clear()
    request.session["user_id"] = str(result.user.id)
    return _session_info(request, result.user)


@router.post("/logout", status_code=204, response_class=Response)
def logout(request: Request, db: DbSession) -> Response:
    raw = request.session.get("user_id")
    if isinstance(raw, str):
        try:
            AuditLog(db, request).record("logout", user_id=current_user(request, db).id)
        except ApiError:
            pass  # the session was already invalid: nothing to record
    request.session.clear()
    return Response(status_code=204)


@router.post(
    "/account/password",
    status_code=204,
    response_class=Response,
    responses={400: {"model": ErrorResponse}, 401: {"model": ErrorResponse}},
)
def change_password(request: Request, body: PasswordChangeRequest, user: CurrentUser, db: DbSession) -> Response:
    try:
        if not verify_password(user.password_hash, body.current_password):
            raise ApiError(400, "wrong_password", "The current password is not correct.")
        if body.new_password == body.current_password:
            raise ApiError(400, "password_policy", "The new password must differ from the current one.")
        try:
            check_password_policy(body.new_password)
        except PasswordPolicyError as exc:
            raise ApiError(400, "password_policy", str(exc)) from None
    except ApiError as exc:
        record_failure(request, "password_changed", exc, user_id=user.id)
        raise
    AuditLog(db, request).record("password_changed", user_id=user.id, forced=user.must_change_password)
    user.password_hash = hash_password(body.new_password)
    user.must_change_password = False
    user.failed_logins = 0
    # Keep this browser logged in, with a fresh session.
    request.session.clear()
    request.session["user_id"] = str(user.id)
    return Response(status_code=204)


@router.get("/config", response_model=AppConfig)
def get_app_config(_user: ReadyUser, cfg: Annotated[Config, Depends(get_config)]) -> AppConfig:
    return AppConfig(
        allowlist=list(cfg.ALLOWLIST),
        anonymize_numbers=cfg.ANONYMIZE_NUMBERS,
        anonymize_aliases=cfg.ANONYMIZE_ALIASES,
        max_upload_bytes=cfg.MAX_CONTENT_LENGTH,
        ai_instructions=AI_INSTRUCTIONS,
        store_mappings=cfg.STORE_MAPPINGS,
        retention_days=cfg.JOB_RETENTION_DAYS if cfg.STORE_MAPPINGS else None,
        semantic_naming=SemanticNamingInfo(**availability(cfg).__dict__),
    )
