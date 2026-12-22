"""Dashboard overdue banner keeps each currency separate.

Hand-computed invoices used below, on 2026-06-15:

    EUR 1,000                   10 days overdue -> 1,000 outstanding
    EUR 2,000 less 500 paid     45 days overdue -> 1,500 outstanding
    USD 4,000                  120 days overdue -> 4,000 outstanding
    EUR   700                  due in 5 days    -> not overdue

The banner owes EUR 2,500 and USD 4,000. Adding them gives 6,500, which is not
an amount in any currency.
"""

import re
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app import db
from app.models import CreditNote, Invoice

pytestmark = [pytest.mark.unit, pytest.mark.routes]

TODAY = date(2026, 6, 15)


@pytest.fixture(autouse=True)
def midday(app, time_freezer):
    time_freezer("2026-06-15 12:00:00")


def _invoice(project, owner, number, days_overdue, total, currency, paid="0"):
    invoice = Invoice(
        invoice_number=number,
        project_id=project.id,
        client_name="Test Client Corp",
        client_id=project.client_id,
        due_date=TODAY - timedelta(days=days_overdue),
        created_by=owner.id,
        currency_code=currency,
        subtotal=Decimal(total),
        total_amount=Decimal(total),
        amount_paid=Decimal(paid),
    )
    invoice.status = "sent"
    invoice.payment_status = "partially_paid" if Decimal(paid) else "unpaid"
    db.session.add(invoice)
    db.session.commit()
    return invoice


def _dashboard(client, user):
    with client.session_transaction() as sess:
        sess["_user_id"] = str(user.id)
        sess["_fresh"] = True
    response = client.get("/dashboard")
    assert response.status_code == 200
    return response.get_data(as_text=True)


def _banner(client, user):
    match = re.search(r"\d+ invoice\(s\) overdue[^\n<]*", _dashboard(client, user))
    return match.group(0).strip() if match else None


def test_banner_shows_each_currency_separately(client, admin_user, project):
    _invoice(project, admin_user, "A1", 10, "1000", "EUR")
    _invoice(project, admin_user, "A2", 45, "2000", "EUR", paid="500")
    _invoice(project, admin_user, "A3", 120, "4000", "USD")
    _invoice(project, admin_user, "A4", -5, "700", "EUR")

    banner = _banner(client, admin_user)

    assert banner == "3 invoice(s) overdue — EUR 2,500.00 + USD 4,000.00 outstanding"


def test_banner_single_currency_shows_one_total(client, admin_user, project):
    _invoice(project, admin_user, "A1", 10, "1000", "EUR")
    _invoice(project, admin_user, "A2", 45, "2000", "EUR", paid="500")

    assert _banner(client, admin_user) == "2 invoice(s) overdue — EUR 2,500.00 outstanding"


def test_banner_uses_the_invoice_currency_not_the_default(client, admin_user, project):
    """The default currency is EUR; a USD invoice must not be labelled with it."""
    _invoice(project, admin_user, "A1", 10, "4000", "USD")

    assert _banner(client, admin_user) == "1 invoice(s) overdue — USD 4,000.00 outstanding"


def test_banner_groups_codes_regardless_of_case(client, admin_user, project):
    _invoice(project, admin_user, "A1", 10, "0.10", "usd")
    _invoice(project, admin_user, "A2", 20, "0.20", "USD")

    assert _banner(client, admin_user) == "2 invoice(s) overdue — USD 0.30 outstanding"


def test_fully_credited_invoice_does_not_add_a_currency(client, admin_user, project):
    credited = _invoice(project, admin_user, "A1", 10, "900", "GBP")
    db.session.add(
        CreditNote(invoice_id=credited.id, credit_number="CN-1", amount=Decimal("900"), created_by=admin_user.id)
    )
    db.session.commit()
    assert _banner(client, admin_user) is None

    _invoice(project, admin_user, "A2", 10, "1000", "EUR")
    assert _banner(client, admin_user) == "1 invoice(s) overdue — EUR 1,000.00 outstanding"


def test_no_banner_when_nothing_is_overdue(client, admin_user, project):
    _invoice(project, admin_user, "A1", 0, "700", "EUR")

    assert "invoice(s) overdue" not in _dashboard(client, admin_user)
