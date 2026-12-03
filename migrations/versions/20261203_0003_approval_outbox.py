"""create approval grant and outbox tables

Revision ID: 20261203_0003
Revises: 20261203_0002
Create Date: 2026-12-03
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "20261203_0003"
down_revision: str | None = "20261203_0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "approvals",
        sa.Column("approval_id", sa.String(64), primary_key=True),
        sa.Column(
            "task_id", sa.String(64), sa.ForeignKey("tasks.task_id"), nullable=False, index=True
        ),
        sa.Column("requester_id", sa.String(128), nullable=False),
        sa.Column("reviewer_id", sa.String(128), nullable=True),
        sa.Column("status", sa.String(24), nullable=False, index=True),
        sa.Column("intent_digest", sa.String(64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "execution_grants",
        sa.Column("grant_id", sa.String(64), primary_key=True),
        sa.Column(
            "approval_id",
            sa.String(64),
            sa.ForeignKey("approvals.approval_id"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "task_id", sa.String(64), sa.ForeignKey("tasks.task_id"), nullable=False, index=True
        ),
        sa.Column("intent_digest", sa.String(64), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, index=True),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "outbox_messages",
        sa.Column("outbox_id", sa.String(64), primary_key=True),
        sa.Column(
            "task_id", sa.String(64), sa.ForeignKey("tasks.task_id"), nullable=False, index=True
        ),
        sa.Column("destination", sa.String(128), nullable=False),
        sa.Column("payload", JSONB(), nullable=False),
        sa.Column("status", sa.String(24), nullable=False, index=True),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("lease_owner", sa.String(128), nullable=True),
        sa.Column("lease_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("fence", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_retry_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("task_id", "destination", name="uq_outbox_task_destination"),
    )


def downgrade() -> None:
    op.drop_table("outbox_messages")
    op.drop_table("execution_grants")
    op.drop_table("approvals")
