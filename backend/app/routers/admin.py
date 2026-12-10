"""Admin API: audit log and user management. Administrators only (router-level dependency).

Metadata only: no route here (or anywhere) decrypts another user's content.
"""

from __future__ import annotations

import math
import uuid
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request

from ..audit import ACTIONS, AuditLog
from ..auth import generate_temporary_password, hash_password, normalize_username, validate_username
from ..db import User
from ..deps import AdminUser, DbSession, require_admin
from ..errors import ApiError
from ..repositories import AuditRepository, UserRepository
from ..schemas import (
    AdminUserList,
    AdminUserOut,
    AuditEventOut,
    AuditPage,
    CreateUserRequest,
    ErrorResponse,
    TemporaryPassword,
    UpdateUserRequest,
)

router = APIRouter(tags=["admin"], dependencies=[Depends(require_admin)])
PAGE_SIZE = 100


def _utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


@router.get("/admin/audit", response_model=AuditPage, responses={400: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def audit_events(
    _admin: AdminUser,
    db: DbSession,
    user: Annotated[str | None, Query(max_length=150)] = None,
    action: Annotated[str | None, Query(max_length=40)] = None,
    since: Annotated[datetime | None, Query(alias="from")] = None,
    until: Annotated[datetime | None, Query(alias="to", description="exclusive")] = None,
    page: Annotated[int, Query(ge=1)] = 1,
) -> AuditPage:
    if action and action not in ACTIONS:
        raise ApiError(400, "bad_filter", "Unknown action.")
    rows, total = AuditRepository(db).search(
        username=normalize_username(user) if user else None, action=action or None,
        since=_utc(since), until=_utc(until), page=page, page_size=PAGE_SIZE,
    )
    return AuditPage(
        items=[
            AuditEventOut(
                id=e.id, ts=_utc(e.ts), username=username, action=e.action,  # type: ignore[arg-type]
                outcome=e.outcome, job_id=None if e.job_id is None else str(e.job_id),  # type: ignore[arg-type]
                ip=e.ip, details=dict(e.details or {}),
            )
            for e, username in rows
        ],
        page=page,
        pages=max(1, math.ceil(total / PAGE_SIZE)),
        actions=list(ACTIONS),
    )


# ------------------------------------------------------------------ user management
def _user_out(u: User) -> AdminUserOut:
    locked_until = _utc(u.locked_until)
    return AdminUserOut(
        id=str(u.id),
        username=u.username,
        role=u.role,  # type: ignore[arg-type]
        is_active=u.is_active,
        locked=locked_until is not None and locked_until > datetime.now(timezone.utc),
        locked_until=locked_until,
        must_change_password=u.must_change_password,
        created_at=_utc(u.created_at),  # type: ignore[arg-type]
        last_login_at=_utc(u.last_login_at),
    )


def _target(db: DbSession, user_id: str) -> User:
    try:
        user = UserRepository(db).get(uuid.UUID(user_id))
    except ValueError:
        user = None
    if user is None:
        raise ApiError(404, "not_found", "This user does not exist.")
    return user


_USER_ERRORS = {code: {"model": ErrorResponse} for code in (400, 403, 404, 409)}


@router.get("/admin/users", response_model=AdminUserList, responses=_USER_ERRORS)
def list_users(_admin: AdminUser, db: DbSession) -> AdminUserList:
    return AdminUserList(items=[_user_out(u) for u in UserRepository(db).list_all()])


@router.post("/admin/users", response_model=TemporaryPassword, status_code=201, responses=_USER_ERRORS)
def create_user(request: Request, body: CreateUserRequest, admin: AdminUser, db: DbSession) -> TemporaryPassword:
    try:
        username = validate_username(body.username)
    except ValueError as exc:
        raise ApiError(400, "invalid_username", str(exc)) from None
    repo = UserRepository(db)
    if repo.get_by_username(username) is not None:
        raise ApiError(409, "username_taken", f"A user named {username} already exists.")
    password = generate_temporary_password()
    user = repo.create(username, hash_password(password), role=body.role, must_change_password=True)
    AuditLog(db, request).record("user_created", user_id=user.id, role=user.role, by="admin", admin=admin.username)
    return TemporaryPassword(user=_user_out(user), temporary_password=password)


@router.post("/admin/users/{user_id}/reset-password", response_model=TemporaryPassword, responses=_USER_ERRORS)
def reset_password(request: Request, user_id: str, admin: AdminUser, db: DbSession) -> TemporaryPassword:
    user = _target(db, user_id)
    password = generate_temporary_password()
    user.password_hash = hash_password(password)
    user.must_change_password = True
    user.failed_logins = 0
    user.locked_until = None
    AuditLog(db, request).record("password_reset", user_id=user.id, by="admin", admin=admin.username)
    return TemporaryPassword(user=_user_out(user), temporary_password=password)


@router.patch("/admin/users/{user_id}", response_model=AdminUserOut, responses=_USER_ERRORS)
def update_user(request: Request, user_id: str, body: UpdateUserRequest, admin: AdminUser, db: DbSession) -> AdminUserOut:
    user = _target(db, user_id)
    if user.id == admin.id and (body.is_active is False or body.role == "user"):
        # Prevents an administrator from locking themselves (and possibly everyone) out.
        raise ApiError(400, "cannot_modify_self", "You cannot disable or demote your own account.")
    audit = AuditLog(db, request)
    if body.role is not None and body.role != user.role:
        user.role = body.role
        audit.record("role_changed", user_id=user.id, role=body.role, by="admin", admin=admin.username)
    if body.is_active is not None and body.is_active != user.is_active:
        user.is_active = body.is_active
        if body.is_active:
            user.failed_logins = 0
            user.locked_until = None
        audit.record("user_enabled" if body.is_active else "user_disabled", user_id=user.id,
                     by="admin", admin=admin.username)
    elif body.is_active is True and user.locked_until is not None:
        # "Enable" on an active but locked account: unlock it.
        user.failed_logins = 0
        user.locked_until = None
        audit.record("user_enabled", user_id=user.id, by="admin", admin=admin.username)
    return _user_out(user)
