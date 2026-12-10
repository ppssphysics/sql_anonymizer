"""Work items ("jobs" in the UI): details, status, lifecycle.

Details are free text (titles, references, servers, notes) that often name real systems, so
they are encrypted like mappings and deleted when the item expires. An item's expiry is pushed
to JOB_RETENTION_DAYS after its last activity.
"""

from __future__ import annotations

import math
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import Depends, Request

from .config import Config
from .crypto import Cipher, CryptoError
from .db import Job, WorkItem
from .deps import DbSession, get_config
from .errors import ApiError
from .jobs import JobStorage, get_storage
from .repositories import WorkItemRepository
from .schemas import WorkItemDetail, WorkItemIn, WorkItemList, WorkItemPatch, WorkItemSummary

FIELDS = ("title", "reference", "target", "notes")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _clean(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


def status_of(item: WorkItem, runs: list[Job]) -> str:
    if _aware(item.expires_at) <= _now() and runs:
        return "expired"
    anon = [r for r in runs if r.kind == "anonymize"]
    if not anon:
        restores = [r for r in runs if r.kind == "restore"]
        if restores:  # a restore from an uploaded mapping, with no anonymize run in this job
            last = restores[-1]
            return "needs_review" if (last.report_counts or {}).get("near_misses", 0) else "restored"
        return "draft"
    last_anon = anon[-1]
    if not last_anon.leak_ok:
        return "blocked"
    restores = [r for r in runs if r.kind == "restore" and _aware(r.created_at) >= _aware(last_anon.created_at)]
    if not restores:
        return "anonymized"
    return "needs_review" if (restores[-1].report_counts or {}).get("near_misses", 0) else "restored"


@dataclass
class WorkItemService:
    repo: WorkItemRepository
    cfg: Config
    cipher: Cipher
    storage: JobStorage

    # ------------------------------------------------------------------ fields
    def _enc(self, value: str | None) -> bytes | None:
        value = _clean(value)
        return None if value is None else self.cipher.encrypt_text(value)

    def _dec(self, blob: bytes | None) -> str | None:
        if blob is None:
            return None
        try:
            return self.cipher.decrypt_text(blob)
        except CryptoError:
            return None  # key changed: shown as not stored

    def info(self, item: WorkItem) -> dict[str, str | None]:
        return {f: self._dec(getattr(item, f"{f}_enc")) for f in FIELDS}

    # ------------------------------------------------------------------ lifecycle
    def create(self, user_id: uuid.UUID, data: WorkItemIn | None) -> WorkItem:
        now = _now()
        item = WorkItem(
            user_id=user_id, purpose=data.purpose if data else "other", created_at=now, updated_at=now,
            expires_at=now + timedelta(days=self.cfg.JOB_RETENTION_DAYS),
        )
        if data is not None:
            for f in FIELDS:
                setattr(item, f"{f}_enc", self._enc(getattr(data, f)))
        return self.repo.add(item)

    def update(self, item: WorkItem, patch: WorkItemPatch) -> list[str]:
        changed = []
        for f in patch.model_fields_set:
            if f == "purpose":
                if patch.purpose is not None and patch.purpose != item.purpose:
                    item.purpose = patch.purpose
                    changed.append(f)
            elif f in FIELDS:
                value = getattr(patch, f)
                if f == "title" and _clean(value) is None:
                    raise ApiError(400, "title_required", "A job needs a title.")
                if _clean(value) != self.info(item)[f]:
                    setattr(item, f"{f}_enc", self._enc(value))
                    changed.append(f)
        if changed:
            self.touch(item)
        return changed

    def touch(self, item: WorkItem) -> None:
        now = _now()
        item.updated_at = now
        item.expires_at = max(_aware(item.expires_at), now + timedelta(days=self.cfg.JOB_RETENTION_DAYS))

    def delete(self, item: WorkItem) -> int:
        """The user deletes a job: its details and its runs' content go now; metadata stays."""
        for f in FIELDS:
            setattr(item, f"{f}_enc", None)
        item.deleted_at = _now()
        runs = self.repo.runs([item.id])[item.id]
        for run in runs:
            run.mapping_enc = None
            run.anonymized_sql_enc = None
            run.label_enc = None
        return len(runs)

    def get(self, user_id: uuid.UUID, raw_id: str) -> WorkItem:
        try:
            item_id = uuid.UUID(raw_id)
        except (ValueError, AttributeError, TypeError):
            item_id = None
        item = self.repo.get(user_id, item_id) if item_id else None
        if item is None:
            raise ApiError(404, "not_found", "This job does not exist.")
        return item

    def latest_mapping_run(self, item: WorkItem) -> Job | None:
        runs = self.repo.runs([item.id])[item.id]
        for run in reversed(runs):
            if run.kind == "anonymize" and self.storage.has_mapping(run):
                return run
        return None

    # ------------------------------------------------------------------ views
    def summary(self, item: WorkItem, runs: list[Job], info: dict[str, str | None] | None = None) -> WorkItemSummary:
        info = info if info is not None else self.info(item)
        anon = [r for r in runs if r.kind == "anonymize"]
        restores = [r for r in runs if r.kind == "restore"]
        last_anon = anon[-1] if anon else None
        return WorkItemSummary(
            id=str(item.id),
            title=info["title"],
            purpose=item.purpose,  # type: ignore[arg-type]
            reference=info["reference"],
            target=info["target"],
            created_at=_aware(item.created_at),
            updated_at=_aware(item.updated_at),
            expires_at=_aware(item.expires_at),
            status=status_of(item, runs),  # type: ignore[arg-type]
            anonymize_runs=len(anon),
            restore_runs=len(restores),
            placeholders=sum((last_anon.placeholder_counts or {}).values()) if last_anon else None,
            has_mapping=any(self.storage.has_mapping(r) for r in anon),
            latest_anonymize=self.storage.summary(last_anon) if last_anon else None,
            latest_restore=self.storage.summary(restores[-1]) if restores else None,
        )

    def detail(self, item: WorkItem) -> WorkItemDetail:
        runs = self.repo.runs([item.id])[item.id]
        info = self.info(item)
        base = self.summary(item, runs, info).model_dump()
        return WorkItemDetail(**base, notes=info["notes"], runs=[self.storage.summary(r) for r in reversed(runs)])

    def search(self, user_id: uuid.UUID, *, q: str | None, purpose: str | None, page: int, page_size: int) -> WorkItemList:
        items = self.repo.list(user_id)
        if purpose:
            items = [i for i in items if i.purpose == purpose]
        infos = {i.id: self.info(i) for i in items}
        needle = (q or "").strip().casefold()
        if needle:
            # search the decrypted details (per user, in memory: the database only holds ciphertext)
            items = [i for i in items if any(needle in (v or "").casefold() for v in infos[i.id].values())]
        total = len(items)
        chunk = items[(page - 1) * page_size : page * page_size]
        runs = self.repo.runs([i.id for i in chunk])
        return WorkItemList(
            items=[self.summary(i, runs[i.id], infos[i.id]) for i in chunk],
            page=page, pages=max(1, math.ceil(total / page_size)), total=total,
        )


def get_work_items(
    request: Request, db: DbSession, cfg: Annotated[Config, Depends(get_config)],
    storage: Annotated[JobStorage, Depends(get_storage)],
) -> WorkItemService:
    return WorkItemService(WorkItemRepository(db), cfg, request.app.state.cipher, storage)


WorkItems = Annotated[WorkItemService, Depends(get_work_items)]
