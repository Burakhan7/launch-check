"""Faz 3 Aşama 1: yazma onayı BaaS / uygulama API'si olarak ikiye ayrılır

Revision ID: 0004
Revises: 0003
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Faz 3 henüz hiçbir yerde açılmadı (LC_PHASE3_ENABLED=false): taşınacak onay kaydı yok.
    # Yeniden adlandırma ALTER'dır; append-only tetikleyicisi (satır UPDATE'i) etkilenmez.
    op.alter_column("consent_records", "allow_mutations", new_column_name="allow_baas_writes")
    op.add_column(
        "consent_records",
        sa.Column("allow_api_writes", sa.Boolean(), server_default="false", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("consent_records", "allow_api_writes")
    op.alter_column("consent_records", "allow_baas_writes", new_column_name="allow_mutations")
