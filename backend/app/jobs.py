"""Job storage: what is written where, encrypted or not.

Database (jobs table): metadata always. Encrypted (crypto.Cipher) when STORE_MAPPINGS=true:
the job label, the mapping and the anonymized SQL (only if the leak check passed).
Memory (restore_cache.MemoryCache): restored SQL, always and only there; and the mapping,
anonymized SQL and label when STORE_MAPPINGS=false.
Never stored anywhere: the original SQL and the AI's SQL.
"""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import Depends, Request

from sqlanon import AnonymizeResult, DeanonymizeResult, Mapping, MappingError

from .config import Config
from .crypto import Cipher, CryptoError
from .db import Job
from .deps import DbSession, get_config
from .errors import ApiError
from .repositories import JobRepository
from .schemas import JobSummary
from .restore_cache import RESTORED_TTL_SECONDS, MemoryCache

LABEL_NOT_STORED = "(label not stored)"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)  # SQLite is naive


def label_for(sql: str) -> str:
    first = next((ln.strip() for ln in sql.splitlines() if ln.strip()), "(empty)")
    return first[:70] + ("…" if len(first) > 70 else "")


def parse_job_id(raw: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(raw)
    except (ValueError, AttributeError, TypeError):
        return None


@dataclass
class JobStorage:
    repo: JobRepository
    cfg: Config
    cipher: Cipher | None
    cache: MemoryCache

    # ------------------------------------------------------------------ helpers
    @property
    def _persist(self) -> bool:
        return self.cfg.STORE_MAPPINGS and self.cipher is not None

    def _memory_ttl(self) -> float:
        return self.cfg.SESSION_TTL_HOURS * 3600

    def _encrypt(self, text: str) -> bytes | None:
        return self.cipher.encrypt_text(text) if self._persist and self.cipher else None

    def _decrypt(self, blob: bytes) -> str:
        assert self.cipher is not None
        try:
            return self.cipher.decrypt_text(blob)
        except CryptoError:
            raise ApiError(
                400, "job_unreadable",
                "This job can no longer be read (the encryption key changed). Upload the mapping JSON instead.",
            ) from None

    def expired(self, job: Job) -> bool:
        return _aware(job.expires_at) <= _now()

    # ------------------------------------------------------------------ writes
    def save_anonymize(
        self, user_id: uuid.UUID, res: AnonymizeResult, *, source_codec: str | None,
        options: dict, parent_job_id: uuid.UUID | None, work_item_id: uuid.UUID | None = None,
    ) -> Job:
        job_id = uuid.UUID(res.mapping.job_id)
        label = label_for(res.stripped_sql)
        job = Job(
            id=job_id, user_id=user_id, kind="anonymize", parent_job_id=parent_job_id, work_item_id=work_item_id,
            created_at=_now(), expires_at=_now() + timedelta(days=self.cfg.JOB_RETENTION_DAYS),
            source_sha256=hashlib.sha256(res.stripped_sql.encode("utf-8")).hexdigest(),
            source_encoding=source_codec,
            original_chars=res.stats.original_chars, stripped_chars=res.stats.stripped_chars,
            output_chars=res.stats.anonymized_chars,
            placeholder_counts=dict(res.stats.placeholders_by_prefix), options=options,
            leak_ok=res.leak_report.ok,
            label_enc=self._encrypt(label),
            mapping_enc=self._encrypt(res.mapping.to_json()),
            # fail closed: output that failed the leak check is not kept anywhere
            anonymized_sql_enc=self._encrypt(res.anonymized_sql) if res.leak_report.ok else None,
        )
        self.repo.add(job)
        if not self._persist:
            ttl = self._memory_ttl()
            self.cache.put(user_id, job_id, "label", label, ttl)
            self.cache.put(user_id, job_id, "mapping", res.mapping.to_json(), ttl)
            if res.leak_report.ok:
                self.cache.put(user_id, job_id, "anonymized_sql", res.anonymized_sql, ttl)
        return job

    def save_restore(
        self, user_id: uuid.UUID, res: DeanonymizeResult, *, source_text: str, source_codec: str | None,
        mapping: Mapping, parent_job_id: uuid.UUID | None, work_item_id: uuid.UUID | None = None,
    ) -> Job:
        r = res.report
        job = Job(
            id=uuid.uuid4(), user_id=user_id, kind="restore", parent_job_id=parent_job_id, work_item_id=work_item_id,
            created_at=_now(), expires_at=_now() + timedelta(days=self.cfg.JOB_RETENTION_DAYS),
            source_sha256=hashlib.sha256(source_text.encode("utf-8")).hexdigest(),
            source_encoding=source_codec,
            original_chars=len(source_text), stripped_chars=len(source_text),
            output_chars=len(res.restored_sql), placeholder_counts={}, options={}, leak_ok=True,
            report_counts={
                "restored": r.restored_count, "near_misses": len(r.near_misses),
                "unknown_identifiers": len(r.unknown_identifiers),
                "unused_placeholders": len(r.unused_placeholders), "ai_comments": len(r.ai_comments),
                "warnings": len(r.warnings),
            },
            # the label of a restore job would contain real names: it is kept in memory only
        )
        self.repo.add(job)
        # Restored SQL: memory only, never the database.
        self.cache.put(user_id, job.id, "restored", (res.restored_sql, mapping.source_encoding),
                       RESTORED_TTL_SECONDS)
        self.cache.put(user_id, job.id, "label", label_for(res.restored_sql), RESTORED_TTL_SECONDS)
        return job

    # ------------------------------------------------------------------ reads
    def get(self, user_id: uuid.UUID, raw_job_id: str, kind: str) -> Job:
        job_id = parse_job_id(raw_job_id)
        job = self.repo.get(user_id, job_id, kind) if job_id is not None else None
        if job is None:
            raise ApiError(404, "not_found", "This job does not exist.")
        return job

    def mapping(self, job: Job) -> Mapping:
        text = self._content(job, "mapping", job.mapping_enc)
        try:
            return Mapping.from_json(text)
        except MappingError:
            raise ApiError(400, "job_unreadable", "This job's mapping can no longer be read. Upload the mapping JSON instead.") from None

    def anonymized_sql(self, job: Job) -> str:
        if not job.leak_ok:
            raise ApiError(403, "leak_blocked", "The leak check failed for this job: download is blocked.")
        return self._content(job, "anonymized_sql", job.anonymized_sql_enc)

    def restored(self, job: Job) -> tuple[str, str | None]:
        value = self.cache.get(job.user_id, job.id, "restored")
        if value is None:
            raise ApiError(404, "restored_gone",
                           "The restored SQL is kept for one hour only and is gone. Run the restore again.")
        return value

    def label(self, job: Job) -> str:
        if job.label_enc is not None and self.cipher is not None:
            try:
                return self.cipher.decrypt_text(job.label_enc)
            except CryptoError:
                return LABEL_NOT_STORED
        cached = self.cache.get(job.user_id, job.id, "label")
        return cached if cached is not None else LABEL_NOT_STORED

    def summary(self, job: Job) -> JobSummary:
        return JobSummary(
            job_id=str(job.id),
            kind=job.kind,  # type: ignore[arg-type]
            work_item_id=None if job.work_item_id is None else str(job.work_item_id),
            created_at=_aware(job.created_at),
            expires_at=_aware(job.expires_at),
            label=self.label(job),
            leak_ok=job.leak_ok,
            original_chars=job.original_chars,
            output_chars=job.output_chars,
            placeholder_counts={str(k): int(v) for k, v in (job.placeholder_counts or {}).items()},
            report_counts=None if job.report_counts is None else {str(k): int(v) for k, v in job.report_counts.items()},
            parent_job_id=None if job.parent_job_id is None else str(job.parent_job_id),
            has_mapping=self.has_mapping(job),
            has_anonymized_sql=self.has_anonymized_sql(job),
            has_restored_sql=self.has_restored_sql(job),
        )

    def has_mapping(self, job: Job) -> bool:
        return job.kind == "anonymize" and self._available(job, "mapping", job.mapping_enc)

    def has_anonymized_sql(self, job: Job) -> bool:
        return job.kind == "anonymize" and job.leak_ok and self._available(job, "anonymized_sql", job.anonymized_sql_enc)

    def has_restored_sql(self, job: Job) -> bool:
        return job.kind == "restore" and self.cache.has(job.user_id, job.id, "restored")

    def _available(self, job: Job, item: str, blob: bytes | None) -> bool:
        if self.expired(job):
            return False
        return blob is not None or self.cache.has(job.user_id, job.id, item)

    def _content(self, job: Job, item: str, blob: bytes | None) -> str:
        if self.expired(job):
            raise ApiError(410, "job_expired", "This job has expired and its content was deleted. Upload the mapping JSON instead.")
        if blob is not None and self.cipher is not None:
            return self._decrypt(blob)
        cached = self.cache.get(job.user_id, job.id, item)
        if cached is None:
            raise ApiError(410, "job_content_gone",
                           "This job's content is not stored (or no longer in memory). Upload the mapping JSON instead.")
        return cached


def get_storage(request: Request, db: DbSession, cfg: Annotated[Config, Depends(get_config)]) -> JobStorage:
    return JobStorage(JobRepository(db), cfg, request.app.state.cipher, request.app.state.memory_cache)


Storage = Annotated[JobStorage, Depends(get_storage)]
