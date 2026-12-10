"""The caller's job list and the three downloads. Another user's job answers 404."""

from __future__ import annotations

import math
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response

from ..audit import AuditLog
from ..deps import DbSession, ReadyUser, record_failure, require_ready_user
from ..errors import ApiError
from ..jobs import JobStorage, Storage, parse_job_id
from ..schemas import ErrorResponse, JobList, JobSummary

router = APIRouter(tags=["jobs"], dependencies=[Depends(require_ready_user)])
PAGE_SIZE = 50


def _attachment(body: bytes, filename: str, media_type: str) -> Response:
    return Response(
        body,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/jobs", response_model=JobList)
def list_jobs(
    user: ReadyUser,
    storage: Storage,
    kind: Literal["anonymize", "restore"] | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
) -> JobList:
    jobs, total = storage.repo.list(user.id, kind=kind, page=page, page_size=PAGE_SIZE)
    return JobList(items=[storage.summary(j) for j in jobs], page=page,
                   pages=max(1, math.ceil(total / PAGE_SIZE)))


_DOWNLOAD = {
    "responses": {
        200: {"content": {"application/octet-stream": {}}},
        **{code: {"model": ErrorResponse} for code in (400, 403, 404, 410)},
    },
    "response_class": Response,
}


def _download(request: Request, db, user, storage: JobStorage, job_id: str, action: str, produce):  # type: ignore[no-untyped-def]
    """Run ``produce`` (which raises ApiError when refused) and audit the outcome."""
    try:
        response, job = produce()
    except ApiError as exc:
        record_failure(request, action, exc, user_id=user.id, job_id=parse_job_id(job_id))
        raise
    AuditLog(db, request).record(action, user_id=user.id, job_id=job.id)
    return response


@router.get("/jobs/{job_id}/anonymized.sql", **_DOWNLOAD)
def download_anonymized(request: Request, job_id: str, user: ReadyUser, storage: Storage, db: DbSession) -> Response:
    def produce():  # type: ignore[no-untyped-def]
        job = storage.get(user.id, job_id, "anonymize")
        sql = storage.anonymized_sql(job)
        return _attachment(sql.encode("utf-8"), f"anonymized_{str(job.id)[:8]}.sql", "application/sql"), job

    return _download(request, db, user, storage, job_id, "download_anonymized", produce)


@router.get("/jobs/{job_id}/mapping.json", **_DOWNLOAD)
def download_mapping(request: Request, job_id: str, user: ReadyUser, storage: Storage, db: DbSession) -> Response:
    def produce():  # type: ignore[no-untyped-def]
        job = storage.get(user.id, job_id, "anonymize")
        mapping = storage.mapping(job)
        return _attachment(mapping.to_json().encode("utf-8"), mapping.filename(), "application/json"), job

    return _download(request, db, user, storage, job_id, "download_mapping", produce)


@router.get("/jobs/{job_id}/restored.sql", **_DOWNLOAD)
def download_restored(request: Request, job_id: str, user: ReadyUser, storage: Storage, db: DbSession) -> Response:
    def produce():  # type: ignore[no-untyped-def]
        job = storage.get(user.id, job_id, "restore")
        sql, source_codec = storage.restored(job)
        codec = source_codec or "utf-8"
        try:
            body = sql.encode(codec)
        except (UnicodeEncodeError, LookupError):
            codec, body = "utf-8", sql.encode("utf-8")
        if codec == "utf-16-le":
            body = b"\xff\xfe" + body
        elif codec == "utf-16-be":
            body = b"\xfe\xff" + body
        return _attachment(body, f"restored_{str(job.id)[:8]}.sql", "application/sql"), job

    return _download(request, db, user, storage, job_id, "download_restored", produce)
