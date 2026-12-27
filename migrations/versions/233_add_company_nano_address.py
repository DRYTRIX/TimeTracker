"""Add company Nano (XNO) payment address to settings.

Used by the PDF layout QR code element with mode "nano", which prints a nano: payment
link (with the amount for XNO invoices) beside the EPC/GiroCode option.

Revision ID: 233_add_company_nano_address
Revises: 232_client_billable_expand_details
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "233_add_company_nano_address"
down_revision = "232_client_billable_expand_details"
branch_labels = None
depends_on = None


def _has_column(inspector, table_name: str, column_name: str) -> bool:
    try:
        return column_name in {c["name"] for c in inspector.get_columns(table_name)}
    except Exception:
        return False


def upgrade():
    inspector = inspect(op.get_bind())
    if not _has_column(inspector, "settings", "company_nano_address"):
        op.add_column("settings", sa.Column("company_nano_address", sa.String(length=65), nullable=True))


def downgrade():
    inspector = inspect(op.get_bind())
    if _has_column(inspector, "settings", "company_nano_address"):
        op.drop_column("settings", "company_nano_address")
