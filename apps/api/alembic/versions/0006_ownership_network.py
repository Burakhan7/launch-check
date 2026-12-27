"""Faz 3: sahiplik doğrulamasında ağ özeti (aynı adres + aynı ağ = aynı token)

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("ownership_verifications", sa.Column("network_hash", sa.Text(), nullable=True))
    op.create_index(
        "ix_ownership_origin_network", "ownership_verifications", ["origin", "network_hash"]
    )


def downgrade() -> None:
    op.drop_index("ix_ownership_origin_network", table_name="ownership_verifications")
    op.drop_column("ownership_verifications", "network_hash")
