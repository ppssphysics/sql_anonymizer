"""POST /api/anonymize and POST /api/deanonymize.

Plain ``def`` endpoints on purpose: the core library is synchronous CPU work, so FastAPI runs
these in its thread pool instead of blocking the event loop.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, UploadFile

from sqlanon import (
    AdjacentTokenError,
    AnonymizeOptions,
    Mapping,
    PlaceholderCollisionError,
    SqlLexError,
    anonymize,
    deanonymize,
    with_instructions,
)

from ..config import Config
from ..deps import ReadyUser, get_config, require_ready_user
from ..errors import ApiError
from ..inputs import read_mapping, read_sql
from ..jobs import Storage, parse_job_id
from ..schemas import AnonymizeResponse, DeanonymizeResponse, ErrorResponse

router = APIRouter(tags=["anonymize"], dependencies=[Depends(require_ready_user)])

_ERRORS = {code: {"model": ErrorResponse} for code in (400, 403, 404, 410, 413)}


def _sql_error(exc: Exception) -> ApiError:
    code = {
        SqlLexError: "sql_lex_error",
        PlaceholderCollisionError: "placeholder_collision",
        AdjacentTokenError: "adjacent_tokens",
    }[type(exc)]
    return ApiError(400, code, str(exc), line=getattr(exc, "line", None), col=getattr(exc, "col", None))


def _mapping_loader(storage: Storage, user: ReadyUser):  # type: ignore[no-untyped-def]
    def load(raw_job_id: str) -> Mapping:
        return storage.mapping(storage.get(user.id, raw_job_id, "anonymize"))

    return load


@router.post("/anonymize", response_model=AnonymizeResponse, responses=_ERRORS)
def anonymize_route(
    user: ReadyUser,
    storage: Storage,
    cfg: Annotated[Config, Depends(get_config)],
    sql: Annotated[str | None, Form()] = None,
    sql_file: Annotated[UploadFile | None, File()] = None,
    anonymize_numbers: Annotated[bool | None, Form()] = None,
    anonymize_aliases: Annotated[bool | None, Form()] = None,
    extra_allowlist: Annotated[str | None, Form()] = None,
    extend_job: Annotated[str | None, Form()] = None,
    extend_file: Annotated[UploadFile | None, File()] = None,
) -> AnonymizeResponse:
    src = read_sql(sql, sql_file, "Paste a T-SQL script or upload a .sql file.")
    existing = read_mapping(extend_job, extend_file, from_job=_mapping_loader(storage, user), required=False)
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
    parent = None
    if existing is not None:
        # An extended mapping is a new mapping: it gets its own id (the core keeps the parent's).
        res.mapping.job_id = str(uuid.uuid4())
        parent = parse_job_id(extend_job) if extend_job and not (extend_file and extend_file.filename) else None
    if res.mapping.source_encoding is None:
        res.mapping.source_encoding = src.codec
    # Options are recorded without the extra allowlist entries themselves (they can be real names).
    options = {"anonymize_numbers": opts.anonymize_numbers, "anonymize_aliases": opts.anonymize_aliases,
               "extra_allowlist_entries": len(extra)}
    job = storage.save_anonymize(user.id, res, source_codec=src.codec, options=options, parent_job_id=parent)
    return AnonymizeResponse.from_result(str(job.id), src.encoding, src.text, res,
                                         with_instructions(res.anonymized_sql))


@router.post("/deanonymize", response_model=DeanonymizeResponse, responses=_ERRORS)
def deanonymize_route(
    user: ReadyUser,
    storage: Storage,
    sql: Annotated[str | None, Form()] = None,
    sql_file: Annotated[UploadFile | None, File()] = None,
    mapping_job: Annotated[str | None, Form()] = None,
    mapping_file: Annotated[UploadFile | None, File()] = None,
) -> DeanonymizeResponse:
    src = read_sql(sql, sql_file, "Paste the SQL returned by the AI or upload it as a file.")
    mapping = read_mapping(mapping_job, mapping_file, from_job=_mapping_loader(storage, user), required=True)
    assert mapping is not None
    try:
        res = deanonymize(src.text, mapping)
    except SqlLexError as exc:
        raise _sql_error(exc) from None
    from_file = mapping_file is not None and bool(mapping_file.filename)
    parent = None if from_file else parse_job_id(mapping_job or "")
    job = storage.save_restore(user.id, res, source_text=src.text, source_codec=src.codec,
                               mapping=mapping, parent_job_id=parent)
    return DeanonymizeResponse.from_result(str(job.id), src.encoding, src.text, res)
