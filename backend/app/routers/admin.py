"""Admin pages. Metadata only: no route here (or anywhere) decrypts another user's content."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from ..audit import ACTIONS
from ..auth import normalize_username
from ..deps import AdminUser, DbSession, require_admin
from ..errors import ApiError
from ..repositories import AuditRepository
from ..schemas import AuditEventOut, AuditPage, ErrorResponse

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
