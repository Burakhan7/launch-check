"""Faz 3 Aşama 1: vendor backend sahiplik kanıtları

Revision ID: 0005
Revises: 0004
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "backend_verifications",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "ownership_id",
            sa.Uuid(),
            sa.ForeignKey("ownership_verifications.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("ref", sa.Text(), nullable=False),
        sa.Column("origin", sa.Text(), nullable=False),
        sa.Column("token", sa.Text(), nullable=False, unique=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_backend_verifications_ownership_id", "backend_verifications", ["ownership_id"]
    )
    op.create_index("ix_backend_verifications_created_at", "backend_verifications", ["created_at"])


def downgrade() -> None:
    op.drop_index("ix_backend_verifications_created_at", table_name="backend_verifications")
    op.drop_index("ix_backend_verifications_ownership_id", table_name="backend_verifications")
    op.drop_table("backend_verifications")
