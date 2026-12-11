"""Pydantic models for every API response: the API contract.

The frontend's TypeScript types are generated from the OpenAPI schema built from these
models (``python -m app.cli openapi``), so change them here and regenerate.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from sqlanon import AnonymizeResult, DeanonymizeResult
from sqlanon.deanonymize import Location as CoreLocation


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ------------------------------------------------------------------ errors
class ErrorDetail(_Model):
    code: str
    message: str
    line: int | None = None
    col: int | None = None


class ErrorResponse(_Model):
    error: ErrorDetail


# ------------------------------------------------------------------ session / config
class UserInfo(_Model):
    username: str
    role: Literal["user", "admin"]
    must_change_password: bool


class LoginRequest(_Model):
    username: str = Field(min_length=1, max_length=150)
    password: str = Field(min_length=1, max_length=1024)


class PasswordChangeRequest(_Model):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=1, max_length=1024)


class SessionInfo(_Model):
    authenticated: bool
    user: UserInfo | None
    csrf_token: str


class SemanticNamingInfo(_Model):
    """Upcoming feature. The UI shows the option, enabled only when ``available``."""

    available: bool
    reason: Literal["not_implemented", "disabled", "not_configured", "ready"]


class AppConfig(_Model):
    allowlist: list[str]
    anonymize_numbers: bool
    anonymize_aliases: bool
    max_upload_bytes: int
    ai_instructions: str
    store_mappings: bool
    retention_days: int | None
    semantic_naming: SemanticNamingInfo


class Health(_Model):
    status: Literal["ok"]


# ------------------------------------------------------------------ anonymize
class LeakFinding(_Model):
    line: int
    col: int
    placeholder: str
    original: str
    reason: str


class LeakReport(_Model):
    ok: bool
    findings: list[LeakFinding]


class Stats(_Model):
    placeholders_by_prefix: dict[str, int]
    original_chars: int
    stripped_chars: int
    anonymized_chars: int
    lossy_case_variants: int


class KeptWord(_Model):
    word: str
    reason: str
    count: int


class MappingEntryOut(_Model):
    placeholder: str
    original: str
    original_token: str
    kinds: list[str]
    occurrences: int


class AnonymizeResponse(_Model):
    job_id: str
    encoding: str
    source_text: str
    leak_report: LeakReport
    anonymized_sql: str | None  # null when the leak check failed
    prompt_text: str | None  # null when the leak check failed
    warnings: list[str]
    stats: Stats
    kept_words: list[KeptWord]
    mapping_entries: list[MappingEntryOut]
    mapping_filename: str

    @classmethod
    def from_result(
        cls, job_id: str, encoding: str, source_text: str, res: AnonymizeResult, prompt_text: str
    ) -> "AnonymizeResponse":
        ok = res.leak_report.ok
        return cls(
            job_id=job_id,
            encoding=encoding,
            source_text=source_text,
            leak_report=LeakReport(
                ok=ok,
                findings=[
                    LeakFinding(line=f.line, col=f.col, placeholder=f.placeholder,
                                original=f.original, reason=f.reason)
                    for f in res.leak_report.findings
                ],
            ),
            anonymized_sql=res.anonymized_sql if ok else None,
            prompt_text=prompt_text if ok else None,
            warnings=list(res.warnings),
            stats=Stats(
                placeholders_by_prefix=dict(res.stats.placeholders_by_prefix),
                original_chars=res.stats.original_chars,
                stripped_chars=res.stats.stripped_chars,
                anonymized_chars=res.stats.anonymized_chars,
                lossy_case_variants=res.stats.lossy_case_variants,
            ),
            kept_words=[KeptWord(word=k.word, reason=k.reason, count=k.count) for k in res.kept_words],
            mapping_entries=[
                MappingEntryOut(placeholder=e.placeholder, original=e.original,
                                original_token=e.original_token, kinds=list(e.kinds),
                                occurrences=e.occurrences)
                for e in res.mapping.entries
            ],
            mapping_filename=res.mapping.filename(),
        )


# ------------------------------------------------------------------ deanonymize
class Location(_Model):
    line: int
    col: int
    text: str

    @classmethod
    def of(cls, loc: CoreLocation) -> "Location":
        return cls(line=loc.line, col=loc.col, text=loc.text)


class DeanonymizeReportOut(_Model):
    near_misses: list[Location]
    warnings: list[str]
    unknown_identifiers: list[str]
    unused_placeholders: list[str]
    ai_comments: list[Location]
    restored_count: int


class DeanonymizeResponse(_Model):
    job_id: str
    encoding: str
    source_text: str
    restored_sql: str
    report: DeanonymizeReportOut

    @classmethod
    def from_result(
        cls, job_id: str, encoding: str, source_text: str, res: DeanonymizeResult
    ) -> "DeanonymizeResponse":
        r = res.report
        return cls(
            job_id=job_id,
            encoding=encoding,
            source_text=source_text,
            restored_sql=res.restored_sql,
            report=DeanonymizeReportOut(
                near_misses=[Location.of(x) for x in r.near_misses],
                warnings=list(r.warnings),
                unknown_identifiers=list(r.unknown_identifiers),
                unused_placeholders=list(r.unused_placeholders),
                ai_comments=[Location.of(x) for x in r.ai_comments],
                restored_count=r.restored_count,
            ),
        )


# ------------------------------------------------------------------ jobs
class JobSummary(_Model):
    """One run (anonymize or restore) inside a work item."""

    job_id: str
    kind: Literal["anonymize", "restore"]
    work_item_id: str | None
    created_at: datetime
    expires_at: datetime
    label: str
    leak_ok: bool
    original_chars: int
    output_chars: int
    placeholder_counts: dict[str, int]
    report_counts: dict[str, int] | None
    parent_job_id: str | None
    has_mapping: bool
    has_anonymized_sql: bool
    has_restored_sql: bool


class JobList(_Model):
    items: list[JobSummary]
    page: int
    pages: int


# ------------------------------------------------------------------ admin
class AuditEventOut(_Model):
    id: int
    ts: datetime
    username: str | None
    action: str
    outcome: Literal["ok", "denied", "error"]
    job_id: str | None
    ip: str | None
    details: dict[str, Any]


class AuditPage(_Model):
    items: list[AuditEventOut]
    page: int
    pages: int
    actions: list[str]


class AdminUserOut(_Model):
    id: str
    username: str
    role: Literal["user", "admin"]
    is_active: bool
    locked: bool
    locked_until: datetime | None
    must_change_password: bool
    created_at: datetime
    last_login_at: datetime | None


class AdminUserList(_Model):
    items: list[AdminUserOut]


class CreateUserRequest(_Model):
    username: str = Field(min_length=1, max_length=64)
    role: Literal["user", "admin"] = "user"


class UpdateUserRequest(_Model):
    is_active: bool | None = None
    role: Literal["user", "admin"] | None = None


class TemporaryPassword(_Model):
    """Returned once, right after creation or reset. Never stored in clear, never logged."""

    user: AdminUserOut
    temporary_password: str


# ------------------------------------------------------------------ work items ("jobs" in the UI)
Purpose = Literal["optimization", "data_modeling", "debugging", "review", "documentation", "migration", "other"]
WorkItemStatus = Literal["draft", "anonymized", "blocked", "restored", "needs_review", "expired"]


class WorkItemIn(_Model):
    title: str = Field(min_length=1, max_length=200)
    purpose: Purpose
    reference: str | None = Field(default=None, max_length=100)
    target: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=5000)


class WorkItemPatch(_Model):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    purpose: Purpose | None = None
    reference: str | None = Field(default=None, max_length=100)
    target: str | None = Field(default=None, max_length=200)
    notes: str | None = Field(default=None, max_length=5000)


class WorkItemSummary(_Model):
    id: str
    title: str | None  # null: untitled (created before work items existed) or expired
    purpose: Purpose
    reference: str | None
    target: str | None
    created_at: datetime
    updated_at: datetime
    expires_at: datetime
    status: WorkItemStatus
    anonymize_runs: int
    restore_runs: int
    placeholders: int | None
    has_mapping: bool
    latest_anonymize: JobSummary | None
    latest_restore: JobSummary | None


class WorkItemList(_Model):
    items: list[WorkItemSummary]
    page: int
    pages: int
    total: int


class WorkItemDetail(WorkItemSummary):
    notes: str | None
    runs: list[JobSummary]  # newest first
