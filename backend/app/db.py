"""Database engine, per-request sessions and the ORM models.

Portable column types only, so unit tests can run on SQLite while production uses PostgreSQL.
Schema changes go through Alembic migrations (migrations/); create_all() is for tests only.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import datetime, timezone
from typing import Any

from fastapi import Request
from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Uuid,
    create_engine,
    event,
)
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker
from sqlalchemy.pool import StaticPool


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('user', 'admin')", name="ck_users_role"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    username: Mapped[str] = mapped_column(String(150), unique=True)  # stored lower-cased
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(10), default="user")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False)
    failed_logins: Mapped[int] = mapped_column(Integer, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)


PURPOSES = ("optimization", "data_modeling", "debugging", "review", "documentation", "migration", "other")


class WorkItem(Base):
    """What the UI calls a *job*: one piece of work (anonymize, ask the AI, restore), with the
    details the user gave when starting it. Its runs are rows of the ``jobs`` table.

    Title, reference, target and notes are free text that often names real systems or objects:
    they are stored encrypted, and deleted with the job's content at expiry.
    """

    __tablename__ = "work_items"
    __table_args__ = (
        CheckConstraint(
            "purpose IN ('optimization', 'data_modeling', 'debugging', 'review', 'documentation', "
            "'migration', 'other')",
            name="ck_work_items_purpose",
        ),
        Index("ix_work_items_user_updated", "user_id", "updated_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    purpose: Mapped[str] = mapped_column(String(20), default="other")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)  # last activity
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)
    title_enc: Mapped[bytes | None] = mapped_column(LargeBinary, default=None)
    reference_enc: Mapped[bytes | None] = mapped_column(LargeBinary, default=None)
    target_enc: Mapped[bytes | None] = mapped_column(LargeBinary, default=None)
    notes_enc: Mapped[bytes | None] = mapped_column(LargeBinary, default=None)


class Job(Base):
    """One *run* inside a work item: an anonymization or a restore (historical table name)."""

    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint("kind IN ('anonymize', 'restore')", name="ck_jobs_kind"),
        Index("ix_jobs_user_created", "user_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True)  # == the mapping's job_id
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))
    work_item_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("work_items.id", ondelete="SET NULL"), default=None, index=True
    )
    parent_job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL"), default=None
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    source_sha256: Mapped[str] = mapped_column(String(64))
    source_encoding: Mapped[str | None] = mapped_column(String(32), default=None)
    original_chars: Mapped[int] = mapped_column(Integer)
    stripped_chars: Mapped[int] = mapped_column(Integer)
    output_chars: Mapped[int] = mapped_column(Integer)
    placeholder_counts: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    options: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)
    leak_ok: Mapped[bool] = mapped_column(Boolean, default=True)
    report_counts: Mapped[dict[str, Any] | None] = mapped_column(JSON, default=None)
    # Encrypted (crypto.Cipher). Null when STORE_MAPPINGS=false or after expiry.
    label_enc: Mapped[bytes | None] = mapped_column(LargeBinary, default=None)
    mapping_enc: Mapped[bytes | None] = mapped_column(LargeBinary, default=None)
    anonymized_sql_enc: Mapped[bytes | None] = mapped_column(LargeBinary, default=None)


class AuditEvent(Base):
    """Append-only: the application only inserts. Details hold counts, flags and IDs only."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(
        BigInteger().with_variant(Integer, "sqlite"), primary_key=True, autoincrement=True
    )
    ts: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    # RESTRICT: users are disabled, never deleted, so their audit trail stays attributable.
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="RESTRICT"), default=None, index=True
    )
    action: Mapped[str] = mapped_column(String(40), index=True)
    outcome: Mapped[str] = mapped_column(String(10))
    job_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, default=None, index=True)
    ip: Mapped[str | None] = mapped_column(String(64), default=None)
    details: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)


def make_engine(url: str) -> Engine:
    if url.startswith("sqlite"):
        kwargs: dict[str, Any] = {"connect_args": {"check_same_thread": False}}
        if ":memory:" in url or url.rstrip("/").endswith("sqlite+pysqlite:"):
            kwargs["poolclass"] = StaticPool  # one shared in-memory database for all threads
        engine = create_engine(url, hide_parameters=True, **kwargs)

        @event.listens_for(engine, "connect")
        def _fk_on(dbapi_conn, _record):  # type: ignore[no-untyped-def]
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.close()

        return engine
    # hide_parameters: SQL parameters (which could hold sensitive values) never reach logs or
    # exception messages.
    return create_engine(url, pool_pre_ping=True, hide_parameters=True)


def get_db(request: Request) -> Iterator[Session]:
    """One session per request: commit on success, rollback on error, always closed.

    Used with ``Depends(get_db, scope="function")`` so the commit happens BEFORE the response is
    sent: a failed commit becomes an error response instead of a silently lost write.
    """
    factory: sessionmaker[Session] = request.app.state.session_factory
    db = factory()
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()
