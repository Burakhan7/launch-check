"""Faz 3 Aşama 0: sahiplik, onay, telafi kaydı, denetim logu; scans'e kapsam kolonları

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-28
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

NOW = sa.text("now()")

# Onay kaydı değiştirilemez: UPDATE her zaman reddedilir (silme sadece saklama cron'u ile)
APPEND_ONLY_FN = """
CREATE OR REPLACE FUNCTION consent_records_append_only() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'consent_records is append-only';
END;
$$ LANGUAGE plpgsql;
"""
APPEND_ONLY_TRIGGER = """
CREATE TRIGGER consent_records_no_update
BEFORE UPDATE ON consent_records
FOR EACH ROW EXECUTE FUNCTION consent_records_append_only();
"""


def upgrade() -> None:
    op.create_table(
        "ownership_verifications",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("origin", sa.Text(), nullable=False),
        sa.Column("registrable_domain", sa.Text(), nullable=False),
        sa.Column("method", sa.Text(), nullable=False),
        sa.Column("token", sa.Text(), nullable=False, unique=True),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index(
        "ix_ownership_verifications_created_at", "ownership_verifications", ["created_at"]
    )
    op.create_table(
        "consent_records",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("scope", postgresql.JSONB(), nullable=False),
        sa.Column("level", sa.Text(), nullable=False),
        sa.Column("consent_text_version", sa.Text(), nullable=False),
        sa.Column("allow_mutations", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("ip_hash", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
    )
    op.create_index("ix_consent_records_created_at", "consent_records", ["created_at"])
    op.execute(APPEND_ONLY_FN)
    op.execute(APPEND_ONLY_TRIGGER)

    op.add_column("scans", sa.Column("scope", postgresql.JSONB(), nullable=True))
    op.add_column(
        "scans",
        sa.Column(
            "ownership_id",
            sa.Uuid(),
            sa.ForeignKey("ownership_verifications.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column(
        "scans",
        sa.Column(
            "consent_id",
            sa.Uuid(),
            sa.ForeignKey("consent_records.id", ondelete="SET NULL"),
            nullable=True,
        ),
    )
    op.add_column("scans", sa.Column("level", sa.Text(), nullable=True))
    op.add_column("scans", sa.Column("abort_reason", sa.Text(), nullable=True))

    op.create_table(
        "mutation_log",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "scan_id", sa.Uuid(), sa.ForeignKey("scans.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("sentinel", sa.Text(), nullable=False),
        sa.Column("target_ref", sa.Text(), nullable=False),
        sa.Column("cleanup_status", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
        sa.Column("cleaned_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_mutation_log_scan_id", "mutation_log", ["scan_id"])
    op.create_table(
        "active_audit",
        sa.Column("id", sa.BigInteger(), primary_key=True, autoincrement=True),
        sa.Column(
            "scan_id", sa.Uuid(), sa.ForeignKey("scans.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("method", sa.Text(), nullable=False),
        sa.Column("url_template", sa.Text(), nullable=False),
        sa.Column("status", sa.Integer(), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("bytes", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=NOW, nullable=False),
    )
    op.create_index("ix_active_audit_scan_id", "active_audit", ["scan_id"])


def downgrade() -> None:
    op.drop_index("ix_active_audit_scan_id", table_name="active_audit")
    op.drop_table("active_audit")
    op.drop_index("ix_mutation_log_scan_id", table_name="mutation_log")
    op.drop_table("mutation_log")
    for column in ("abort_reason", "level", "consent_id", "ownership_id", "scope"):
        op.drop_column("scans", column)
    op.execute("DROP TRIGGER IF EXISTS consent_records_no_update ON consent_records")
    op.execute("DROP FUNCTION IF EXISTS consent_records_append_only()")
    op.drop_index("ix_consent_records_created_at", table_name="consent_records")
    op.drop_table("consent_records")
    op.drop_index("ix_ownership_verifications_created_at", table_name="ownership_verifications")
    op.drop_table("ownership_verifications")
