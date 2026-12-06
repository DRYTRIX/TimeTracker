"""Add client.billable and user.expand_time_entry_details

Revision ID: 232_client_billable_expand_details
Revises: 231_recurring_invoice_start_date
Create Date: 2026-05-06
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "232_client_billable_expand_details"
down_revision = "231_recurring_invoice_start_date"
branch_labels = None
depends_on = None


def _has_column(inspector, table_name: str, column_name: str) -> bool:
    try:
        return column_name in {col["name"] for col in inspector.get_columns(table_name)}
    except Exception:
        return False


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    tables = set(inspector.get_table_names())

    if "clients" in tables and not _has_column(inspector, "clients", "billable"):
        with op.batch_alter_table("clients", schema=None) as batch_op:
            batch_op.add_column(
                sa.Column("billable", sa.Boolean(), nullable=False, server_default=sa.true())
            )

    inspector = inspect(bind)
    if "users" in tables and not _has_column(inspector, "users", "expand_time_entry_details"):
        with op.batch_alter_table("users", schema=None) as batch_op:
            batch_op.add_column(
                sa.Column(
                    "expand_time_entry_details",
                    sa.Boolean(),
                    nullable=False,
                    server_default=sa.false(),
                )
            )


def downgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    tables = set(inspector.get_table_names())

    if "users" in tables and _has_column(inspector, "users", "expand_time_entry_details"):
        with op.batch_alter_table("users", schema=None) as batch_op:
            batch_op.drop_column("expand_time_entry_details")

    inspector = inspect(bind)
    if "clients" in tables and _has_column(inspector, "clients", "billable"):
        with op.batch_alter_table("clients", schema=None) as batch_op:
            batch_op.drop_column("billable")
