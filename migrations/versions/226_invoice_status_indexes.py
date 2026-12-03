"""Add indexes on invoices.status and invoices.payment_status.

These columns are filtered frequently in invoice list/reporting queries.
payment_status may already be indexed by 014_add_payment_tracking.

Revision ID: 226_invoice_status_indexes
Revises: 225_invoice_item_description_text
"""

from alembic import op
from sqlalchemy import inspect

revision = "226_invoice_status_indexes"
down_revision = "225_invoice_item_description_text"
branch_labels = None
depends_on = None


def _has_index(inspector, table_name: str, index_name: str) -> bool:
    try:
        return index_name in {idx["name"] for idx in inspector.get_indexes(table_name)}
    except Exception:
        return False


def upgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    need_status = not _has_index(inspector, "invoices", "ix_invoices_status")
    need_payment = not _has_index(inspector, "invoices", "ix_invoices_payment_status")
    if not need_status and not need_payment:
        return
    with op.batch_alter_table("invoices") as batch_op:
        if need_status:
            batch_op.create_index("ix_invoices_status", ["status"], unique=False)
        if need_payment:
            batch_op.create_index("ix_invoices_payment_status", ["payment_status"], unique=False)


def downgrade():
    # Only drop ix_invoices_status here. ix_invoices_payment_status is owned by
    # 014_add_payment_tracking when that revision already created it.
    bind = op.get_bind()
    inspector = inspect(bind)
    if _has_index(inspector, "invoices", "ix_invoices_status"):
        with op.batch_alter_table("invoices") as batch_op:
            batch_op.drop_index("ix_invoices_status")
