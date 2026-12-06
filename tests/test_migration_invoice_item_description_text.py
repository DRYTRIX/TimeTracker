"""Migration 225: invoice line descriptions without a length limit.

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
    os.path.dirname(os.path.abspath(__file__)), "..", "migrations", "versions", "225_invoice_item_description_text.py"
)


def _load_migration():
    spec = importlib.util.spec_from_file_location("migration_225", MIGRATION_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _run(engine, fn):
    with engine.begin() as conn:
        with Operations.context(MigrationContext.configure(conn)):
            fn()


@pytest.fixture
def engine():
    url = os.environ.get("MIGRATION_TEST_DATABASE_URL")
    path = None
    if not url:
        path = os.path.join(tempfile.gettempdir(), f"migration_225_{uuid.uuid4().hex}.sqlite")
        url = f"sqlite:///{path}"
    engine = sa.create_engine(url)
    meta = sa.MetaData()
    sa.Table(
        "invoice_items",
        meta,
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("invoice_id", sa.Integer, nullable=False),
        sa.Column("description", sa.String(500), nullable=False),
    )
    meta.drop_all(engine)
    meta.create_all(engine)
    with engine.begin() as conn:
        conn.execute(sa.text("INSERT INTO invoice_items (id, invoice_id, description) VALUES (1, 1, 'Support')"))
    yield engine
    meta.drop_all(engine)
    engine.dispose()
    if path and os.path.exists(path):
        os.remove(path)


def _description(engine, item_id):
    with engine.connect() as conn:
        return conn.execute(sa.text("SELECT description FROM invoice_items WHERE id = :id"), {"id": item_id}).scalar()


def test_upgrade_takes_long_descriptions_and_downgrade_cuts_them(engine):
    migration = _load_migration()
    _run(engine, migration.upgrade)
    column = next(c for c in sa.inspect(engine).get_columns("invoice_items") if c["name"] == "description")
    assert isinstance(column["type"], sa.Text)
    long_text = "Webhook review\n" * 60  # 900 characters
    with engine.begin() as conn:
        conn.execute(
            sa.text("INSERT INTO invoice_items (id, invoice_id, description) VALUES (2, 1, :d)"), {"d": long_text}
        )
    assert _description(engine, 2) == long_text

    _run(engine, migration.downgrade)
    assert _description(engine, 1) == "Support"
    cut = _description(engine, 2)
    assert len(cut) == 500 and cut.endswith("…") and long_text.startswith(cut[:-1])
