"""Add optional project_id to purchase_orders.

Revision ID: 227_purchase_order_project_id
Revises: 226_invoice_status_indexes
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "227_purchase_order_project_id"
down_revision = "226_invoice_status_indexes"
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
    if _has_column(inspector, "purchase_orders", "project_id"):
        return
    with op.batch_alter_table("purchase_orders", schema=None) as batch_op:
        batch_op.add_column(sa.Column("project_id", sa.Integer(), nullable=True))
        batch_op.create_foreign_key(
            "fk_purchase_orders_project_id_projects",
            "projects",
            ["project_id"],
            ["id"],
        )
        batch_op.create_index("ix_purchase_orders_project_id", ["project_id"], unique=False)


def downgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    if not _has_column(inspector, "purchase_orders", "project_id"):
        return
    with op.batch_alter_table("purchase_orders", schema=None) as batch_op:
        batch_op.drop_index("ix_purchase_orders_project_id")
        batch_op.drop_constraint("fk_purchase_orders_project_id_projects", type_="foreignkey")
        batch_op.drop_column("project_id")
