"""Invoice line descriptions without a length limit.

``invoice_items.description`` was VARCHAR(500): a line built from a template with ``{note}`` was cut
with an ellipsis once its entries' notes ran past 500 characters. It is TEXT now; the downgrade cuts
longer descriptions back to 500 characters.

Revision ID: 225_invoice_item_description_text
Revises: 224_add_invoice_number_series
"""

import sqlalchemy as sa
from alembic import op

revision = "225_invoice_item_description_text"
down_revision = "224_add_invoice_number_series"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("invoice_items") as batch_op:
        batch_op.alter_column(
            "description", existing_type=sa.String(length=500), type_=sa.Text(), existing_nullable=False
        )


def downgrade():
    op.execute(
        "UPDATE invoice_items SET description = SUBSTR(description, 1, 499) || '…' WHERE LENGTH(description) > 500"
    )
    with op.batch_alter_table("invoice_items") as batch_op:
        batch_op.alter_column(
            "description", existing_type=sa.Text(), type_=sa.String(length=500), existing_nullable=False
        )
