"""Add indexes on invoices.status and invoices.payment_status.

These columns are filtered frequently in invoice list/reporting queries.

Revision ID: 226_invoice_status_indexes
Revises: 225_invoice_item_description_text
"""

from alembic import op

revision = "226_invoice_status_indexes"
down_revision = "225_invoice_item_description_text"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("invoices") as batch_op:
        batch_op.create_index("ix_invoices_status", ["status"], unique=False)
        batch_op.create_index("ix_invoices_payment_status", ["payment_status"], unique=False)


def downgrade():
    with op.batch_alter_table("invoices") as batch_op:
        batch_op.drop_index("ix_invoices_payment_status")
        batch_op.drop_index("ix_invoices_status")
