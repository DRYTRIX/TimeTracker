"""Invoice summary cards and the client report keep each currency separate.

Hand-computed invoices of one client used below:

    EUR 1,000 less 400 paid, sent                 ->   600 to pay
    EUR 2,000 paid in full                        ->     0 to pay
    USD 5,000 nothing paid, overdue               -> 5,000 to pay

    EUR: 3,000 invoiced, 2,400 paid,   600 to pay,     0 overdue
    USD: 5,000 invoiced,     0 paid, 5,000 to pay, 5,000 overdue

Adding them gives 8,000 / 2,400 / 5,600, which is not an amount in any currency.
The client report counts an invoice as paid only once it is paid in full: EUR 2,000.
"""

import csv
import io
import re
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app import db
from app.models import Client, Invoice
from app.services import InvoiceService
from app.services.client_report_service import build_report_data

pytestmark = [pytest.mark.unit, pytest.mark.routes]

CARDS = ("Total Invoiced", "Total Paid", "Outstanding", "Overdue")
REPORT_CARDS = ("Total Invoiced", "Paid", "Outstanding")


@pytest.fixture
def add_invoice(project, admin_user):
    def add(total, currency="EUR", paid="0", status="sent", issued_days_ago=5):
        total, paid = Decimal(total), Decimal(paid)
        invoice = Invoice(
            invoice_number=f"CUR-{Invoice.query.count() + 1}",
            project_id=project.id,
            client_name="Test Client Corp",
            client_id=project.client_id,
            issue_date=date.today() - timedelta(days=issued_days_ago),
            due_date=date.today() + timedelta(days=-3 if status == "overdue" else 30),
            created_by=admin_user.id,
            currency_code=currency,
            subtotal=total,
            total_amount=total,
            amount_paid=paid,
        )
        invoice.status = status
        invoice.update_payment_status()
        db.session.add(invoice)
        db.session.commit()
        return invoice

    return add


@pytest.fixture
def two_currencies(add_invoice):
    add_invoice("1000.00", "EUR", paid="400.00")
    add_invoice("2000.00", "EUR", paid="2000.00", status="paid")
    add_invoice("5000.00", "USD", status="overdue")


def _cards(html, titles):
    """{title: text of the card below its title, one entry per line shown}"""
    cards = {}
    for title in titles:
        block = re.search(rf">{title}</(?:h3|p)>(.*?)</div>", html, re.S).group(1)
        text = re.sub(r"</span>|</p>", "\n", block)
        cards[title] = [line.strip() for line in re.sub(r"<[^>]+>", "", text).splitlines() if line.strip()]
    return cards


@pytest.fixture
def invoice_cards(client, admin_user):
    def get():
        with client.session_transaction() as sess:
            sess["_user_id"] = str(admin_user.id)
            sess["_fresh"] = True
        response = client.get("/invoices")
        assert response.status_code == 200
        return _cards(response.get_data(as_text=True), CARDS)

    return get


@pytest.fixture
def report(client, project):
    """The client portal report as (cards, CSV rows of the invoice amounts)"""
    portal_client = db.session.get(Client, project.client_id)
    portal_client.portal_enabled = True
    portal_client.portal_username = "report-client"
    portal_client.set_portal_password("report-client-password")
    db.session.commit()

    def get():
        with client.session_transaction() as sess:
            sess.clear()
            sess["client_portal_id"] = portal_client.id
        page = client.get("/client-portal/reports")
        export = client.get("/client-portal/reports?format=csv")
        assert (page.status_code, export.status_code) == (200, 200)
        rows = list(csv.reader(io.StringIO(export.get_data(as_text=True))))
        return (
            _cards(page.get_data(as_text=True), REPORT_CARDS),
            [row for row in rows if row and row[0] in REPORT_CARDS],
        )

    return get


def test_invoice_cards_show_each_currency(two_currencies, invoice_cards):
    assert invoice_cards() == {
        "Total Invoiced": ["EUR 3000.00", "USD 5000.00", "All time"],
        "Total Paid": ["EUR 2400.00", "USD 0.00", "All time"],
        "Outstanding": ["EUR 600.00", "USD 5000.00", "All time"],
        "Overdue": ["EUR 0.00", "USD 5000.00", "All time"],
    }


def test_client_report_shows_each_currency(two_currencies, report):
    cards, rows = report()
    assert cards == {
        "Total Invoiced": ["EUR 3000.00", "USD 5000.00"],
        "Paid": ["EUR 2000.00", "USD 0.00"],
        "Outstanding": ["EUR 600.00", "USD 5000.00"],
    }
    assert [(label, Decimal(amount), code) for label, amount, code in rows] == [
        ("Total Invoiced", Decimal("3000"), "EUR"),
        ("Total Invoiced", Decimal("5000"), "USD"),
        ("Paid", Decimal("2000"), "EUR"),
        ("Paid", Decimal("0"), "USD"),
        ("Outstanding", Decimal("600"), "EUR"),
        ("Outstanding", Decimal("5000"), "USD"),
    ]


def test_no_single_number_for_several_currencies(two_currencies, admin_user):
    summary = InvoiceService().list_invoices(user_id=admin_user.id, is_admin=True)["summary"]
    assert summary["total_invoices"] == 3
    assert [summary[k] for k in ("total_amount", "paid_amount", "outstanding_amount", "overdue_amount")] == [None] * 4

    report_summary = build_report_data(None, {"invoices": Invoice.query.all()})["invoice_summary"]
    assert [report_summary[k] for k in ("total", "paid", "unpaid", "overdue", "currency")] == [None] * 5
    assert {code: row["overdue"] for code, row in report_summary["by_currency"].items()} == {
        "EUR": Decimal("0"),
        "USD": Decimal("5000"),
    }


@pytest.mark.parametrize("currency", ["EUR", "USD"])
def test_one_currency_looks_as_before(add_invoice, invoice_cards, report, currency):
    add_invoice("1000.00", currency, paid="400.00")
    add_invoice("2000.00", currency, status="overdue")
    assert invoice_cards() == {
        "Total Invoiced": ["3000.00", "All time"],
        "Total Paid": ["400.00", "All time"],
        "Outstanding": ["2600.00", "All time"],
        "Overdue": ["2000.00", "All time"],
    }
    cards, rows = report()
    assert cards == {
        "Total Invoiced": ["3000.00", currency],
        "Paid": ["0.00", currency],
        "Outstanding": ["2600.00", currency],
    }
    assert rows == [["Total Invoiced", "3000.00"], ["Paid", "0"], ["Outstanding", "2600.00"]]


def test_no_invoices_looks_as_before(invoice_cards, report):
    assert invoice_cards() == {title: ["0.00", "All time"] for title in CARDS}
    cards, rows = report()
    assert cards == {title: ["0.00", "EUR"] for title in REPORT_CARDS}
    assert rows == [["Total Invoiced", "0"], ["Paid", "0"], ["Outstanding", "0"]]


def test_a_code_in_lower_case_is_the_same_currency(add_invoice, invoice_cards):
    add_invoice("1000.00", "usd")
    add_invoice("2000.00", "USD")
    add_invoice("500.00", "EUR")
    assert invoice_cards()["Total Invoiced"] == ["EUR 500.00", "USD 3000.00", "All time"]


def test_an_empty_draft_adds_no_currency(add_invoice, invoice_cards, report):
    add_invoice("5000.00", "USD")
    add_invoice("0.00", "EUR", status="draft", issued_days_ago=0)
    assert invoice_cards()["Total Invoiced"] == ["5000.00", "All time"]
    cards, _rows = report()
    assert cards["Total Invoiced"] == ["5000.00", "USD"]
