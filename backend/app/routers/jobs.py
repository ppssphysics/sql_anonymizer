"""Job listing and the three downloads."""

from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import Response

from ..deps import require_ready_user, get_store, session_jobs
from ..errors import ApiError
from ..schemas import ErrorResponse, JobList, JobSummary
from ..session_store import Job, JobStore

router = APIRouter(tags=["jobs"], dependencies=[Depends(require_ready_user)])
PAGE_SIZE = 50


def _attachment(body: bytes, filename: str, media_type: str) -> Response:
    return Response(
        body,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


def _job_or_404(request: Request, store: JobStore, job_id: str, kind: str) -> Job:
    job = store.get(session_jobs(request), job_id)
    if job is None or job.kind != kind:
        raise ApiError(404, "not_found", "This job does not exist or has expired.")
    return job


@router.get("/jobs", response_model=JobList)
def list_jobs(
    request: Request,
    store: Annotated[JobStore, Depends(get_store)],
    kind: Literal["anonymize", "restore"] | None = None,
    page: Annotated[int, Query(ge=1)] = 1,
) -> JobList:
    jobs = store.list(session_jobs(request), kind=kind)
    pages = max(1, math.ceil(len(jobs) / PAGE_SIZE))
    chunk = jobs[(page - 1) * PAGE_SIZE : page * PAGE_SIZE]
    return JobList(
        items=[
            JobSummary(
                job_id=j.job_id,
                kind=j.kind,  # type: ignore[arg-type]
                created_at=datetime.fromtimestamp(j.created_at, tz=timezone.utc),
                label=j.label,
                leak_ok=j.leak_ok,
                has_mapping=j.mapping is not None,
                has_anonymized_sql=j.kind == "anonymize" and j.leak_ok,
            )
            for j in chunk
        ],
        page=page,
        pages=pages,
    )


_DOWNLOAD = {
    "responses": {
        200: {"content": {"application/octet-stream": {}}},
        403: {"model": ErrorResponse},
        404: {"model": ErrorResponse},
    },
    "response_class": Response,
}


@router.get("/jobs/{job_id}/anonymized.sql", **_DOWNLOAD)
def download_anonymized(
    request: Request, job_id: str, store: Annotated[JobStore, Depends(get_store)]
) -> Response:
    job = _job_or_404(request, store, job_id, "anonymize")
    if not job.leak_ok:
        raise ApiError(403, "leak_blocked", "The leak check failed for this job: download is blocked.")
    return _attachment(job.sql.encode("utf-8"), f"anonymized_{job_id[:8]}.sql", "application/sql")


@router.get("/jobs/{job_id}/mapping.json", **_DOWNLOAD)
def download_mapping(
    request: Request, job_id: str, store: Annotated[JobStore, Depends(get_store)]
) -> Response:
    job = _job_or_404(request, store, job_id, "anonymize")
    assert job.mapping is not None
    return _attachment(job.mapping.to_json().encode("utf-8"), job.mapping.filename(), "application/json")


@router.get("/jobs/{job_id}/restored.sql", **_DOWNLOAD)
def download_restored(
    request: Request, job_id: str, store: Annotated[JobStore, Depends(get_store)]
) -> Response:
    job = _job_or_404(request, store, job_id, "restore")
    codec = (job.mapping.source_encoding if job.mapping else None) or "utf-8"
    try:
        body = job.sql.encode(codec)
    except (UnicodeEncodeError, LookupError):
        codec, body = "utf-8", job.sql.encode("utf-8")
    if codec == "utf-16-le":
        body = b"\xff\xfe" + body
    elif codec == "utf-16-be":
        body = b"\xfe\xff" + body
    return _attachment(body, f"restored_{job_id[:8]}.sql", "application/sql")
