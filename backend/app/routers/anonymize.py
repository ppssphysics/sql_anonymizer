"""POST /api/anonymize and POST /api/deanonymize.

Plain ``def`` endpoints on purpose: the core library is synchronous CPU work, so FastAPI runs
these in its thread pool instead of blocking the event loop.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile

from sqlanon import (
    AdjacentTokenError,
    AnonymizeOptions,
    PlaceholderCollisionError,
    SqlLexError,
    anonymize,
    deanonymize,
    with_instructions,
)

from ..config import Config
from ..deps import require_ready_user, get_config, get_store, session_jobs, set_session_jobs
from ..errors import ApiError
from ..inputs import label_for, read_mapping, read_sql
from ..schemas import AnonymizeResponse, DeanonymizeResponse, ErrorResponse
from ..session_store import Job, JobStore

router = APIRouter(tags=["anonymize"], dependencies=[Depends(require_ready_user)])

_ERRORS = {400: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 413: {"model": ErrorResponse}}


def _sql_error(exc: Exception) -> ApiError:
    code = {
        SqlLexError: "sql_lex_error",
        PlaceholderCollisionError: "placeholder_collision",
        AdjacentTokenError: "adjacent_tokens",
    }[type(exc)]
    return ApiError(400, code, str(exc), line=getattr(exc, "line", None), col=getattr(exc, "col", None))


@router.post("/anonymize", response_model=AnonymizeResponse, responses=_ERRORS)
def anonymize_route(
    request: Request,
    cfg: Annotated[Config, Depends(get_config)],
    store: Annotated[JobStore, Depends(get_store)],
    sql: Annotated[str | None, Form()] = None,
    sql_file: Annotated[UploadFile | None, File()] = None,
    anonymize_numbers: Annotated[bool | None, Form()] = None,
    anonymize_aliases: Annotated[bool | None, Form()] = None,
    extra_allowlist: Annotated[str | None, Form()] = None,
    extend_job: Annotated[str | None, Form()] = None,
    extend_file: Annotated[UploadFile | None, File()] = None,
) -> AnonymizeResponse:
    src = read_sql(sql, sql_file, "Paste a T-SQL script or upload a .sql file.")
    ids = session_jobs(request)
    existing = read_mapping(extend_job, extend_file, store=store, session_ids=ids, required=False)
    extra = [a.strip() for a in (extra_allowlist or "").split(",") if a.strip()]
    opts = AnonymizeOptions(
        anonymize_numbers=cfg.ANONYMIZE_NUMBERS if anonymize_numbers is None else anonymize_numbers,
        anonymize_aliases=cfg.ANONYMIZE_ALIASES if anonymize_aliases is None else anonymize_aliases,
        allowlist=tuple(cfg.ALLOWLIST) + tuple(extra),
        sqlglot_check=cfg.ENABLE_SQLGLOT_CHECK and len(src.text) <= cfg.SQLGLOT_MAX_CHARS,
    )
    try:
        res = anonymize(src.text, existing_mapping=existing, options=opts)
    except (SqlLexError, PlaceholderCollisionError, AdjacentTokenError) as exc:
        raise _sql_error(exc) from None
    if res.mapping.source_encoding is None:
        res.mapping.source_encoding = src.codec
    job = Job(kind="anonymize", sql=res.anonymized_sql, mapping=res.mapping,
              label=label_for(res.stripped_sql), leak_ok=res.leak_report.ok)
    set_session_jobs(request, store.add(ids, job))
    return AnonymizeResponse.from_result(
        job.job_id, src.encoding, src.text, res, with_instructions(res.anonymized_sql)
    )


@router.post("/deanonymize", response_model=DeanonymizeResponse, responses=_ERRORS)
def deanonymize_route(
    request: Request,
    store: Annotated[JobStore, Depends(get_store)],
    sql: Annotated[str | None, Form()] = None,
    sql_file: Annotated[UploadFile | None, File()] = None,
    mapping_job: Annotated[str | None, Form()] = None,
    mapping_file: Annotated[UploadFile | None, File()] = None,
) -> DeanonymizeResponse:
    src = read_sql(sql, sql_file, "Paste the SQL returned by the AI or upload it as a file.")
    ids = session_jobs(request)
    mapping = read_mapping(mapping_job, mapping_file, store=store, session_ids=ids, required=True)
    assert mapping is not None
    try:
        res = deanonymize(src.text, mapping)
    except SqlLexError as exc:
        raise _sql_error(exc) from None
    job = Job(kind="restore", sql=res.restored_sql, mapping=mapping, label=label_for(res.restored_sql))
    set_session_jobs(request, store.add(ids, job))
    return DeanonymizeResponse.from_result(job.job_id, src.encoding, src.text, res)
