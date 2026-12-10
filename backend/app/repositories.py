"""Database access. Routers never query the database directly; they go through these classes.

Repositories never commit: the per-request session (db.get_db) commits once, before the
response is sent.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from .db import Job, User


class UserRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get(self, user_id: uuid.UUID) -> User | None:
        return self.db.get(User, user_id)

    def get_by_username(self, username: str) -> User | None:
        return self.db.scalar(select(User).where(User.username == username))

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

    def purge_expired(self, now: datetime) -> list[uuid.UUID]:
        """Delete the encrypted content of expired jobs; keep the metadata rows."""
        stmt = select(Job.id).where(
            Job.expires_at <= now,
            or_(Job.mapping_enc.is_not(None), Job.anonymized_sql_enc.is_not(None), Job.label_enc.is_not(None)),
        )
        ids = list(self.db.scalars(stmt).all())
        if ids:
            self.db.execute(
                update(Job).where(Job.id.in_(ids)).values(mapping_enc=None, anonymized_sql_enc=None, label_enc=None)
            )
        return ids
