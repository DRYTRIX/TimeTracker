"""Add dashboard_grid to users for freeform GridStack layout

Revision ID: 230_user_dashboard_grid
Revises: 229_user_dashboard_layout
Create Date: 2026-05-04

Stores list of {id, x, y, w, h}. None = use DEFAULT_GRID.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "230_user_dashboard_grid"
down_revision = "229_user_dashboard_layout"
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
    if "users" not in inspector.get_table_names():
        return
    if _has_column(inspector, "users", "dashboard_grid"):
        return
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.add_column(sa.Column("dashboard_grid", sa.JSON(), nullable=True))


def downgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    if "users" not in inspector.get_table_names():
        return
    if not _has_column(inspector, "users", "dashboard_grid"):
        return
    with op.batch_alter_table("users", schema=None) as batch_op:
        batch_op.drop_column("dashboard_grid")
