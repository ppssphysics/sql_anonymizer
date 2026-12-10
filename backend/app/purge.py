"""Deletion of the encrypted content of expired jobs (metadata rows are kept)."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy.orm import Session, sessionmaker

from .repositories import JobRepository


def purge_expired(session_factory: sessionmaker[Session], now: datetime | None = None) -> list[uuid.UUID]:
    """Null the encrypted columns of every expired job. Returns the purged job ids."""
    now = now or datetime.now(timezone.utc)
    with session_factory() as db:
        ids = JobRepository(db).purge_expired(now)
        db.commit()
    return ids
