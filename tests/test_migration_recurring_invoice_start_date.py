"""Migration 231: recurring_invoices.start_date for day-of-month anchoring.

Runs on SQLite by default; set MIGRATION_TEST_DATABASE_URL to run it on PostgreSQL.
"""

import importlib.util
import os
import tempfile
import uuid
import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

pytestmark = [pytest.mark.unit, pytest.mark.database]

MIGRATION_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "migrations",
    "versions",
    "231_add_recurring_invoice_start_date.py",
)


def _load_migration():
    spec = importlib.util.spec_from_file_location("migration_231", MIGRATION_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run(engine, fn):
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            fn()


def _columns(engine, table):
    return {c["name"] for c in sa.inspect(engine).get_columns(table)}


@pytest.fixture
def engine():
    url = os.environ.get("MIGRATION_TEST_DATABASE_URL")
    path = None
    if not url:
        path = os.path.join(tempfile.gettempdir(), f"migration_231_{uuid.uuid4().hex}.sqlite")
        url = f"sqlite:///{path}"
    engine = sa.create_engine(url)
    meta = sa.MetaData()
    sa.Table(
        "recurring_invoices",
        meta,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("name", sa.String(200)),
        sa.Column("next_run_date", sa.Date),
    )
    sa.Table(
        "invoices",
        meta,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("issue_date", sa.Date),
        sa.Column("recurring_invoice_id", sa.Integer),
    )
    meta.drop_all(engine)
    meta.create_all(engine)
    with engine.begin() as conn:
        conn.execute(
            sa.text(
                "INSERT INTO recurring_invoices (id, name, next_run_date) VALUES "
                "(1, 'Drifted', '2026-07-28'), (2, 'Never ran', '2026-04-15')"
            )
        )
        conn.execute(
            sa.text(
                "INSERT INTO invoices (id, issue_date, recurring_invoice_id) VALUES "
                "(1, '2026-01-31', 1), (2, '2026-02-28', 1)"
            )
        )
    yield engine
    engine.dispose()
    if path and os.path.exists(path):
        os.remove(path)


def test_upgrade_adds_start_date_and_backfills(engine):
    migration = _load_migration()
    _run(engine, migration.upgrade)

    assert "start_date" in _columns(engine, "recurring_invoices")

    with engine.connect() as conn:
        rows = {
            r[0]: str(r[1])
            for r in conn.execute(sa.text("SELECT id, start_date FROM recurring_invoices ORDER BY id"))
        }
    # First invoice issue_date restores the original 31st for drifted templates
    assert rows[1] == "2026-01-31"
    # No invoices → fall back to next_run_date
    assert rows[2] == "2026-04-15"


def test_upgrade_is_idempotent(engine):
    migration = _load_migration()
    _run(engine, migration.upgrade)
    _run(engine, migration.upgrade)
    assert "start_date" in _columns(engine, "recurring_invoices")
