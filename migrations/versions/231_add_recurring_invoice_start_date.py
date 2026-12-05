"""Add start_date to recurring_invoices for day-of-month anchoring.

Preserves the preferred calendar day across short months (issue #1044).
Filled for existing templates from the earliest generated invoice issue_date,
else from next_run_date.

Revision ID: 231_recurring_invoice_start_date
Revises: 230_user_dashboard_grid
Create Date: 2026-05-05
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import inspect

revision = "231_recurring_invoice_start_date"
down_revision = "230_user_dashboard_grid"
branch_labels = None
depends_on = None


def _columns(inspector, table_name):
    try:
        return {c["name"] for c in inspector.get_columns(table_name)}
    except Exception:
        return set()


def upgrade():
    # Plain ADD COLUMN (no batch copy): SQLite keeps the table, so FKs stay valid
    bind = op.get_bind()
    inspector = inspect(bind)
    if "recurring_invoices" not in inspector.get_table_names():
        return
    if "start_date" not in _columns(inspector, "recurring_invoices"):
        op.add_column("recurring_invoices", sa.Column("start_date", sa.Date(), nullable=True))
    _fill_start_dates(bind, inspect(bind))


def _fill_start_dates(bind, inspector):
    """Existing templates start on the first generated invoice date, else next_run_date."""
    if "start_date" not in _columns(inspector, "recurring_invoices"):
        return
    invoice_cols = _columns(inspector, "invoices")
    if "recurring_invoice_id" in invoice_cols and "issue_date" in invoice_cols:
        bind.execute(
            sa.text(
                "UPDATE recurring_invoices SET start_date = ("
                "SELECT MIN(i.issue_date) FROM invoices i "
                "WHERE i.recurring_invoice_id = recurring_invoices.id"
                ") WHERE start_date IS NULL"
            )
        )
    bind.execute(sa.text("UPDATE recurring_invoices SET start_date = next_run_date WHERE start_date IS NULL"))


def downgrade():
    bind = op.get_bind()
    inspector = inspect(bind)
    if "start_date" in _columns(inspector, "recurring_invoices"):
        op.drop_column("recurring_invoices", "start_date")
