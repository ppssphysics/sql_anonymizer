"""/api/work-items: the user's jobs (My List). Every route only sees the caller's own items."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response

from ..audit import AuditLog
from ..deps import DbSession, ReadyUser, require_ready_user
from ..schemas import ErrorResponse, Purpose, WorkItemDetail, WorkItemIn, WorkItemList, WorkItemPatch
from ..work_items import WorkItems

router = APIRouter(tags=["work items"], dependencies=[Depends(require_ready_user)])
PAGE_SIZE = 25
_ERRORS = {code: {"model": ErrorResponse} for code in (400, 404)}


@router.get("/work-items", response_model=WorkItemList)
def list_work_items(
    user: ReadyUser,
    items: WorkItems,
    q: Annotated[str | None, Query(max_length=200)] = None,
    purpose: Purpose | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
) -> WorkItemList:
    return items.search(user.id, q=q, purpose=purpose, page=page, page_size=PAGE_SIZE)


@router.post("/work-items", response_model=WorkItemDetail, status_code=201, responses=_ERRORS)
def create_work_item(request: Request, body: WorkItemIn, user: ReadyUser, items: WorkItems, db: DbSession) -> WorkItemDetail:
    item = items.create(user.id, body)
    AuditLog(db, request).record("job_created", user_id=user.id, work_item=str(item.id), purpose=item.purpose)
    return items.detail(item)


@router.get("/work-items/{item_id}", response_model=WorkItemDetail, responses=_ERRORS)
def get_work_item(item_id: str, user: ReadyUser, items: WorkItems) -> WorkItemDetail:
    return items.detail(items.get(user.id, item_id))


@router.patch("/work-items/{item_id}", response_model=WorkItemDetail, responses=_ERRORS)
def update_work_item(
    request: Request, item_id: str, body: WorkItemPatch, user: ReadyUser, items: WorkItems, db: DbSession
) -> WorkItemDetail:
    item = items.get(user.id, item_id)
    changed = items.update(item, body)
    if changed:
        # which fields changed, never their values
        AuditLog(db, request).record("job_updated", user_id=user.id, work_item=str(item.id),
                                     fields=len(changed), purpose=item.purpose)
    return items.detail(item)


@router.delete("/work-items/{item_id}", status_code=204, response_class=Response, responses=_ERRORS)
def delete_work_item(request: Request, item_id: str, user: ReadyUser, items: WorkItems, db: DbSession) -> Response:
    item = items.get(user.id, item_id)
    runs = items.delete(item)
    AuditLog(db, request).record("job_deleted", user_id=user.id, work_item=str(item.id), runs=runs)
    return Response(status_code=204)
