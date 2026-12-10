"""Work items ("jobs" in the UI): one piece of work grouping anonymize and restore runs.

Existing runs are grouped into untitled work items: an anonymize run starts an item, and runs
that derive from it (restores, extended mappings) join their parent's item.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-10
"""
from typing import Sequence, Union
import uuid
from datetime import datetime, timezone

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: Union[str, Sequence[str], None] = "0001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "work_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("purpose", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("title_enc", sa.LargeBinary(), nullable=True),
        sa.Column("reference_enc", sa.LargeBinary(), nullable=True),
        sa.Column("target_enc", sa.LargeBinary(), nullable=True),
        sa.Column("notes_enc", sa.LargeBinary(), nullable=True),
        sa.CheckConstraint(
            "purpose IN ('optimization', 'data_modeling', 'debugging', 'review', 'documentation', "
            "'migration', 'other')",
            name="ck_work_items_purpose",
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    with op.batch_alter_table("work_items", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_work_items_expires_at"), ["expires_at"], unique=False)
        batch_op.create_index("ix_work_items_user_updated", ["user_id", "updated_at"], unique=False)

    with op.batch_alter_table("jobs", schema=None) as batch_op:
        batch_op.add_column(sa.Column("work_item_id", sa.Uuid(), nullable=True))
        batch_op.create_index(batch_op.f("ix_jobs_work_item_id"), ["work_item_id"], unique=False)
        batch_op.create_foreign_key("fk_jobs_work_item_id", "work_items", ["work_item_id"], ["id"], ondelete="SET NULL")

    _group_existing_runs()


def _group_existing_runs() -> None:
    """Untitled work items for runs that existed before work items."""
    bind = op.get_bind()
    jobs = sa.table(
        "jobs",
        sa.column("id", sa.Uuid()), sa.column("user_id", sa.Uuid()), sa.column("parent_job_id", sa.Uuid()),
        sa.column("created_at", sa.DateTime(timezone=True)), sa.column("expires_at", sa.DateTime(timezone=True)),
        sa.column("work_item_id", sa.Uuid()),
    )
    items = sa.table(
        "work_items",
        sa.column("id", sa.Uuid()), sa.column("user_id", sa.Uuid()), sa.column("purpose", sa.String()),
        sa.column("created_at", sa.DateTime(timezone=True)), sa.column("updated_at", sa.DateTime(timezone=True)),
        sa.column("expires_at", sa.DateTime(timezone=True)),
    )
    rows = bind.execute(
        sa.select(jobs.c.id, jobs.c.user_id, jobs.c.parent_job_id, jobs.c.created_at, jobs.c.expires_at)
        .order_by(jobs.c.created_at)
    ).all()
    item_of: dict = {}
    span: dict = {}
    for run_id, user_id, parent_id, created, expires in rows:
        item = item_of.get(parent_id) if parent_id is not None else None
        if item is None:
            item = uuid.uuid4()
            span[item] = [user_id, created, created, expires]
        else:
            s = span[item]
            s[2] = max(s[2], created)
            s[3] = max(s[3], expires)
        item_of[run_id] = item
    now = datetime.now(timezone.utc)
    for item, (user_id, created, updated, expires) in span.items():
        bind.execute(items.insert().values(
            id=item, user_id=user_id, purpose="other", created_at=created or now,
            updated_at=updated or now, expires_at=expires or now,
        ))
    for run_id, item in item_of.items():
        bind.execute(jobs.update().where(jobs.c.id == run_id).values(work_item_id=item))


def downgrade() -> None:
    with op.batch_alter_table("jobs", schema=None) as batch_op:
        batch_op.drop_constraint("fk_jobs_work_item_id", type_="foreignkey")
        batch_op.drop_index(batch_op.f("ix_jobs_work_item_id"))
        batch_op.drop_column("work_item_id")
    with op.batch_alter_table("work_items", schema=None) as batch_op:
        batch_op.drop_index("ix_work_items_user_updated")
        batch_op.drop_index(batch_op.f("ix_work_items_expires_at"))
    op.drop_table("work_items")
