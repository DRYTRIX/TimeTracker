"""Which invoices the accounting exports include, by status."""

from datetime import date, timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app import db
from app.integrations.datev import DatevConnector
from app.integrations.dexxter import DexxterConnector
from app.integrations.quickbooks import QuickBooksConnector
from app.integrations.xero import XeroConnector
from app.models import Invoice
from app.utils.integration_sync_hooks import trigger_invoice_sync
from app.utils.scheduled_tasks import check_overdue_invoices

EXPORTED = ["INV-overdue", "INV-paid", "INV-sent"]


@pytest.fixture
def invoices(app, user, project, test_client):
    """One invoice per status, numbered after it."""
    for status in ("draft", "sent", "overdue", "paid", "cancelled"):
        db.session.add(_invoice(user, project, test_client, f"INV-{status}", status))
    db.session.commit()


def _invoice(user, project, client, number, status, due=None):
    invoice = Invoice(
        invoice_number=number,
        project_id=project.id,
        client_name=client.name,
        due_date=due or date.today() + timedelta(days=30),
        created_by=user.id,
        client_id=client.id,
    )
    invoice.status = status
    return invoice


def _integration(provider, **config):
    return SimpleNamespace(id=1, provider=provider, config=config, is_active=True, last_sync_at=None)


def _datev_numbers():
    connector = DatevConnector(_integration("datev"), credentials=None)
    seen = []
    with (
        patch("sqlalchemy.orm.attributes.flag_modified"),
        patch.object(connector, "_write_export_file", side_effect=lambda name, data: seen.append(data) or name),
    ):
        assert connector.sync_data()["success"] is True
    lines = seen[0].decode("utf-8").splitlines()[2:]
    return sorted(line.split(";")[10] for line in lines)


def _dexxter_numbers(tmp_path, app):
    app.config["UPLOAD_FOLDER"] = str(tmp_path)
    connector = DexxterConnector(_integration("dexxter", include_ubl=False), credentials=None)
    seen = []
    with (
        patch("sqlalchemy.orm.attributes.flag_modified"),
        patch.object(
            connector, "_generate_pdf_bytes", side_effect=lambda inv: seen.append(inv.invoice_number) or b"%PDF-1.4"
        ),
    ):
        assert connector.sync_data()["success"] is True
    return sorted(seen)


def _pushed_numbers(connector, create, *also_patched):
    """Numbers of the invoices an online connector sends."""
    seen = []
    patches = [patch.object(connector, name) for name in also_patched]
    for p in patches:
        p.start()
    try:
        with (
            patch.object(connector, "get_access_token", return_value="token"),
            patch.object(connector, create, side_effect=lambda inv, *args: seen.append(inv.invoice_number)),
        ):
            assert connector.sync_data(sync_type="invoices")["success"] is True
    finally:
        for p in patches:
            p.stop()
    return sorted(seen)


def test_datev_includes_overdue_invoices(app, invoices):
    assert _datev_numbers() == EXPORTED


def test_dexxter_includes_overdue_invoices(app, invoices, tmp_path):
    assert _dexxter_numbers(tmp_path, app) == EXPORTED


def test_xero_includes_overdue_invoices(app, invoices):
    connector = XeroConnector(_integration("xero", tenant_id="t"), credentials=None)
    assert _pushed_numbers(connector, "_create_xero_invoice") == EXPORTED


def test_quickbooks_includes_overdue_invoices(app, invoices):
    connector = QuickBooksConnector(_integration("quickbooks", realm_id="r"), credentials=None)
    assert _pushed_numbers(connector, "_create_quickbooks_invoice", "_sync_payment") == EXPORTED


def test_invoice_stays_in_the_export_when_the_daily_job_marks_it_overdue(app, user, project, test_client):
    db.session.add(_invoice(user, project, test_client, "INV-late", "sent", due=date.today() - timedelta(days=3)))
    db.session.commit()
    assert _datev_numbers() == ["INV-late"]

    check_overdue_invoices()

    assert Invoice.query.filter_by(invoice_number="INV-late").one().status == "overdue"
    assert _datev_numbers() == ["INV-late"]


@pytest.mark.parametrize(
    "status, synced",
    [("draft", False), ("sent", True), ("overdue", True), ("paid", True), ("cancelled", False)],
)
def test_auto_sync_runs_for_exported_statuses(status, synced):
    with patch("app.utils.integration_sync_hooks._get_active_connector", return_value=(None, None)) as lookup:
        trigger_invoice_sync(SimpleNamespace(id=1, status=status))
    assert lookup.called is synced
