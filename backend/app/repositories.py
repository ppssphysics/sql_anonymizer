"""Database access. Routers never query the database directly; they go through these classes.

Repositories never commit: the per-request session (db.get_db) commits once, before the
response is sent.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from .db import AuditEvent, Job, User, WorkItem


class UserRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, user_id: uuid.UUID) -> User | None:
        return self.db.get(User, user_id)

    def get_by_username(self, username: str) -> User | None:
        return self.db.scalar(select(User).where(User.username == username))

    def list_all(self) -> list[User]:
        return list(self.db.scalars(select(User).order_by(User.username)).all())

    def create(self, username: str, password_hash: str, *, role: str = "user",
               must_change_password: bool = True) -> User:
        user = User(username=username, password_hash=password_hash, role=role,
                    must_change_password=must_change_password)
        self.db.add(user)
        self.db.flush()
        return user


class JobRepository:
    """Jobs of one user. Every read filters on the owner: another user's job does not exist."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, job: Job) -> Job:
        self.db.add(job)
        self.db.flush()
        return job

    def get(self, user_id: uuid.UUID, job_id: uuid.UUID, kind: str | None = None) -> Job | None:
        stmt = select(Job).where(Job.id == job_id, Job.user_id == user_id)
        if kind is not None:
            stmt = stmt.where(Job.kind == kind)
        return self.db.scalar(stmt)

    def list(self, user_id: uuid.UUID, *, kind: str | None, page: int, page_size: int) -> tuple[list[Job], int]:
        base = select(Job).where(Job.user_id == user_id)
        if kind is not None:
            base = base.where(Job.kind == kind)
        total = self.db.scalar(select(func.count()).select_from(base.subquery())) or 0
        rows = self.db.scalars(
            base.order_by(Job.created_at.desc(), Job.id).offset((page - 1) * page_size).limit(page_size)
        ).all()
        return list(rows), total

    def purge_expired(self, now: datetime) -> list[tuple[uuid.UUID, uuid.UUID]]:
        """Delete the encrypted content of expired jobs; keep the metadata rows.
        Returns (job_id, owner_id) pairs."""
        stmt = select(Job.id, Job.user_id).where(
            Job.expires_at <= now,
            or_(Job.mapping_enc.is_not(None), Job.anonymized_sql_enc.is_not(None), Job.label_enc.is_not(None)),
        )
        pairs = [(job_id, user_id) for job_id, user_id in self.db.execute(stmt).all()]
        if pairs:
            self.db.execute(
                update(Job).where(Job.id.in_([p[0] for p in pairs]))
                .values(mapping_enc=None, anonymized_sql_enc=None, label_enc=None)
            )
        return pairs


class AuditRepository:
    """Read side of the audit trail (admin page). The app never updates or deletes events."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def search(
        self, *, username: str | None, action: str | None, since: datetime | None,
        until: datetime | None, page: int, page_size: int,
    ) -> tuple[list[tuple[AuditEvent, str | None]], int]:
        stmt = select(AuditEvent, User.username).outerjoin(User, User.id == AuditEvent.user_id)
        if username:
            stmt = stmt.where(User.username == username)
        if action:
            stmt = stmt.where(AuditEvent.action == action)
        if since is not None:
            stmt = stmt.where(AuditEvent.ts >= since)
        if until is not None:
            stmt = stmt.where(AuditEvent.ts < until)
        total = self.db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        rows = self.db.execute(
            stmt.order_by(AuditEvent.ts.desc(), AuditEvent.id.desc()).offset((page - 1) * page_size).limit(page_size)
        ).all()
        return [(e, u) for e, u in rows], total


class WorkItemRepository:
    """Work items ("jobs" in the UI) of one user. Deleted items are invisible."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def add(self, item: WorkItem) -> WorkItem:
        self.db.add(item)
        self.db.flush()
        return item

    def get(self, user_id: uuid.UUID, item_id: uuid.UUID) -> WorkItem | None:
        return self.db.scalar(
            select(WorkItem).where(WorkItem.id == item_id, WorkItem.user_id == user_id, WorkItem.deleted_at.is_(None))
        )

    def list(self, user_id: uuid.UUID) -> list[WorkItem]:
        return list(self.db.scalars(
            select(WorkItem).where(WorkItem.user_id == user_id, WorkItem.deleted_at.is_(None))
            .order_by(WorkItem.updated_at.desc(), WorkItem.id)
        ).all())

    def runs(self, item_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[Job]]:
        """Runs per item, oldest first."""
        out: dict[uuid.UUID, list[Job]] = {i: [] for i in item_ids}
        if item_ids:
            for run in self.db.scalars(
                select(Job).where(Job.work_item_id.in_(item_ids)).order_by(Job.created_at, Job.id)
            ):
                out[run.work_item_id].append(run)  # type: ignore[index]
        return out

    def purge_expired(self, now: datetime) -> list[tuple[uuid.UUID, uuid.UUID]]:
        """Delete the encrypted details of expired items. Returns (item_id, owner_id) pairs."""
        stmt = select(WorkItem.id, WorkItem.user_id).where(
            WorkItem.expires_at <= now,
            or_(WorkItem.title_enc.is_not(None), WorkItem.reference_enc.is_not(None),
                WorkItem.target_enc.is_not(None), WorkItem.notes_enc.is_not(None)),
        )
        pairs = [(i, u) for i, u in self.db.execute(stmt).all()]
        if pairs:
            self.db.execute(
                update(WorkItem).where(WorkItem.id.in_([p[0] for p in pairs]))
                .values(title_enc=None, reference_enc=None, target_enc=None, notes_enc=None)
            )
        return pairs
