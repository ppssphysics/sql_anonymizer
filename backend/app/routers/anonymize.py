"""POST /api/anonymize and POST /api/deanonymize.

Plain ``def`` endpoints on purpose: the core library is synchronous CPU work, so FastAPI runs
these in its thread pool instead of blocking the event loop.
"""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Request, UploadFile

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

from ..audit import AuditLog
from ..config import Config
from ..deps import DbSession, ReadyUser, get_config, record_failure, require_ready_user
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


def _has_file(upload: UploadFile | None) -> bool:
    return upload is not None and bool(upload.filename)


@router.post("/anonymize", response_model=AnonymizeResponse, responses=_ERRORS)
def anonymize_route(
    request: Request,
    user: ReadyUser,
    storage: Storage,
    db: DbSession,
    cfg: Annotated[Config, Depends(get_config)],
    sql: Annotated[str | None, Form()] = None,
    sql_file: Annotated[UploadFile | None, File()] = None,
    anonymize_numbers: Annotated[bool | None, Form()] = None,
    anonymize_aliases: Annotated[bool | None, Form()] = None,
    extra_allowlist: Annotated[str | None, Form()] = None,
    extend_job: Annotated[str | None, Form()] = None,
    extend_file: Annotated[UploadFile | None, File()] = None,
) -> AnonymizeResponse:
    try:
        return _anonymize(request, user, storage, db, cfg, sql, sql_file, anonymize_numbers,
                          anonymize_aliases, extra_allowlist, extend_job, extend_file)
    except ApiError as exc:
        record_failure(request, "anonymize_rejected", exc, user_id=user.id,
                       source="upload" if _has_file(sql_file) else "paste")
        raise


def _anonymize(request, user, storage, db, cfg, sql, sql_file, anonymize_numbers, anonymize_aliases,  # type: ignore[no-untyped-def]
               extra_allowlist, extend_job, extend_file) -> AnonymizeResponse:
    src = read_sql(sql, sql_file, "Paste a T-SQL script or upload a .sql file.")
    existing = read_mapping(extend_job, extend_file, from_job=_mapping_loader(storage, user), required=False)
    audit = AuditLog(db, request)
    if existing is not None and _has_file(extend_file):
        audit.record("mapping_uploaded", user_id=user.id, entries=len(existing.entries), purpose="extend")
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
    details = {
        "source": "upload" if src.codec else "paste", "encoding": src.encoding,
        "original_chars": res.stats.original_chars, "stripped_chars": res.stats.stripped_chars,
        "output_chars": res.stats.anonymized_chars, "placeholders": len(res.mapping.entries),
        "by_prefix": dict(res.stats.placeholders_by_prefix), "kept_words": len(res.kept_words),
        "warnings": len(res.warnings), "extended": existing is not None,
    }
    if res.leak_report.ok:
        audit.record("anonymize", user_id=user.id, job_id=job.id, **details)
    else:
        audit.record("leak_blocked", "denied", user_id=user.id, job_id=job.id,
                     findings=len(res.leak_report.findings), **details)
    return AnonymizeResponse.from_result(str(job.id), src.encoding, src.text, res,
                                         with_instructions(res.anonymized_sql))


@router.post("/deanonymize", response_model=DeanonymizeResponse, responses=_ERRORS)
def deanonymize_route(
    request: Request,
    user: ReadyUser,
    storage: Storage,
    db: DbSession,
    sql: Annotated[str | None, Form()] = None,
    sql_file: Annotated[UploadFile | None, File()] = None,
    mapping_job: Annotated[str | None, Form()] = None,
    mapping_file: Annotated[UploadFile | None, File()] = None,
) -> DeanonymizeResponse:
    from_file = _has_file(mapping_file)
    try:
        return _deanonymize(request, user, storage, db, sql, sql_file, mapping_job, mapping_file, from_file)
    except ApiError as exc:
        record_failure(request, "deanonymize", exc, user_id=user.id,
                       job_id=None if from_file else parse_job_id(mapping_job or ""),
                       mapping_source="file" if from_file else "job")
        raise


def _deanonymize(request, user, storage, db, sql, sql_file, mapping_job, mapping_file, from_file):  # type: ignore[no-untyped-def]
    src = read_sql(sql, sql_file, "Paste the SQL returned by the AI or upload it as a file.")
    mapping = read_mapping(mapping_job, mapping_file, from_job=_mapping_loader(storage, user), required=True)
    assert mapping is not None
    try:
        res = deanonymize(src.text, mapping)
    except SqlLexError as exc:
        raise _sql_error(exc) from None
    parent = None if from_file else parse_job_id(mapping_job or "")
    job = storage.save_restore(user.id, res, source_text=src.text, source_codec=src.codec,
                               mapping=mapping, parent_job_id=parent)
    audit = AuditLog(db, request)
    if from_file:
        audit.record("mapping_uploaded", user_id=user.id, entries=len(mapping.entries), purpose="restore")
    audit.record("deanonymize", user_id=user.id, job_id=job.id,
                 mapping_source="file" if from_file else "job", source="upload" if src.codec else "paste",
                 **(job.report_counts or {}))
    return DeanonymizeResponse.from_result(str(job.id), src.encoding, src.text, res)
