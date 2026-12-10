"""Deletion of the encrypted content of expired jobs (metadata rows are kept)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import Session, sessionmaker

from .audit import AuditLog
from .repositories import JobRepository, WorkItemRepository


def purge_expired(session_factory: sessionmaker[Session], now: datetime | None = None) -> list[uuid.UUID]:
    """Null the encrypted columns of every expired job. Returns the purged job ids."""
    now = now or datetime.now(timezone.utc)
    with session_factory() as db:
        pairs = JobRepository(db).purge_expired(now)
        audit = AuditLog(db)
        for job_id, owner_id in pairs:
            audit.record("job_expired", user_id=owner_id, job_id=job_id, by="purge")
        for item_id, owner_id in WorkItemRepository(db).purge_expired(now):
            audit.record("job_expired", user_id=owner_id, work_item=str(item_id), by="purge")
        db.commit()  # content deletion and its audit events are one transaction
    return [job_id for job_id, _ in pairs]
