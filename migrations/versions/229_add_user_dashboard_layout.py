"""Add dashboard_widget_ids and dashboard_widget_order to users

Revision ID: 229_user_dashboard_layout
Revises: 228_team_chat_overhaul
Create Date: 2026-05-04

Stores per-user main dashboard widget visibility and order as JSON.
None = use default layout (all widgets in default order).
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "229_user_dashboard_layout"
down_revision = "228_team_chat_overhaul"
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
    with op.batch_alter_table("users", schema=None) as batch_op:
        if not _has_column(inspector, "users", "dashboard_widget_ids"):
            batch_op.add_column(sa.Column("dashboard_widget_ids", sa.JSON(), nullable=True))
        if not _has_column(inspector, "users", "dashboard_widget_order"):
            batch_op.add_column(sa.Column("dashboard_widget_order", sa.JSON(), nullable=True))


def downgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    if "users" not in inspector.get_table_names():
        return
    with op.batch_alter_table("users", schema=None) as batch_op:
        if _has_column(inspector, "users", "dashboard_widget_order"):
            batch_op.drop_column("dashboard_widget_order")
        if _has_column(inspector, "users", "dashboard_widget_ids"):
            batch_op.drop_column("dashboard_widget_ids")
