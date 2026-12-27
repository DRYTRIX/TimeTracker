"""Invoice summary cards, the client report and dashboard, the invoice Excel export and the overdue
amount in the dashboard stats keep each currency separate.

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
from openpyxl import load_workbook

from app import db
from app.models import Client, Invoice
from app.services import AnalyticsService, InvoiceService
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
def portal_login(client, project):
    portal_client = db.session.get(Client, project.client_id)
    portal_client.portal_enabled = True
    portal_client.portal_username = "report-client"
    portal_client.set_portal_password("report-client-password")
    db.session.commit()

    def login():
        with client.session_transaction() as sess:
            sess.clear()
            sess["client_portal_id"] = portal_client.id

    return login


@pytest.fixture
def report(client, portal_login):
    """The client portal report as (cards, CSV rows of the invoice amounts)"""

    def get():
        portal_login()
        page = client.get("/client-portal/reports")
        export = client.get("/client-portal/reports?format=csv")
        assert (page.status_code, export.status_code) == (200, 200)
        rows = list(csv.reader(io.StringIO(export.get_data(as_text=True))))
        return (
            _cards(page.get_data(as_text=True), REPORT_CARDS),
            [row for row in rows if row and row[0] in REPORT_CARDS],
        )

    return get


@pytest.fixture
def portal_outstanding(client, portal_login):
    """The lines of the "Outstanding" card on the client portal dashboard"""

    def get():
        portal_login()
        response = client.get("/client-portal/dashboard")
        assert response.status_code == 200
        return _cards(response.get_data(as_text=True), ["Outstanding"])["Outstanding"]

    return get


@pytest.fixture
def excel_summary(client, admin_user):
    """The rows below "Summary" in the invoice Excel export: (label, value, currency, number format)"""

    def get():
        with client.session_transaction() as sess:
            sess.clear()
            sess["_user_id"] = str(admin_user.id)
            sess["_fresh"] = True
        response = client.get("/invoices/export/excel")
        assert response.status_code == 200
        sheet = load_workbook(io.BytesIO(response.data)).active
        start = next(row for row in range(1, sheet.max_row + 1) if sheet.cell(row, 1).value == "Summary")
        assert start == Invoice.query.count() + 3
        return [
            (*(sheet.cell(row, column).value for column in (1, 2, 3)), sheet.cell(row, 2).number_format)
            for row in range(start + 1, sheet.max_row + 1)
        ]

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


MONEY = "#,##0.00"


def test_portal_dashboard_shows_each_currency(two_currencies, portal_outstanding):
    assert portal_outstanding() == ["EUR 600.00", "USD 5000.00"]


def test_portal_dashboard_names_the_currency_that_is_owed(add_invoice, portal_outstanding):
    # The newest invoice is in EUR and paid; only the USD invoice is open
    add_invoice("5000.00", "USD", issued_days_ago=20)
    add_invoice("2000.00", "EUR", paid="2000.00", status="paid", issued_days_ago=1)
    assert portal_outstanding() == ["5000.00", "USD"]


@pytest.mark.parametrize("currency", ["EUR", "USD"])
def test_portal_dashboard_with_one_currency_looks_as_before(add_invoice, portal_outstanding, currency):
    # 600 + 2,000 + 100: a cancelled invoice and a draft count, as before; one paid in full does not
    add_invoice("1000.00", currency, paid="400.00")
    add_invoice("2000.00", currency, status="cancelled")
    add_invoice("100.00", currency, status="draft")
    add_invoice("700.00", currency, paid="700.00", status="paid")
    assert portal_outstanding() == ["2700.00", currency]


def test_portal_dashboard_with_nothing_owed_looks_as_before(add_invoice, portal_outstanding):
    assert portal_outstanding() == ["0.00", "EUR"]
    add_invoice("300.00", "USD", paid="300.00", status="paid")
    assert portal_outstanding() == ["0.00", "USD"]


def test_excel_summary_shows_each_currency(two_currencies, excel_summary):
    assert excel_summary() == [
        ("Total Invoiced:", 3000, "EUR", MONEY),
        ("Total Invoiced:", 5000, "USD", MONEY),
        ("Total Paid:", 2400, "EUR", MONEY),
        ("Total Paid:", 0, "USD", MONEY),
        ("Total Outstanding:", 600, "EUR", MONEY),
        ("Total Outstanding:", 5000, "USD", MONEY),
        ("Total Invoices:", 3, None, "General"),
    ]


@pytest.mark.parametrize("currency", ["EUR", "USD"])
def test_excel_summary_with_one_currency_looks_as_before(add_invoice, excel_summary, currency):
    add_invoice("1000.50", currency, paid="400.25")
    add_invoice("2000.00", currency, status="overdue")
    assert excel_summary() == [
        ("Total Invoiced:", 3000.5, None, MONEY),
        ("Total Paid:", 400.25, None, MONEY),
        ("Total Outstanding:", 2600.25, None, MONEY),
        ("Total Invoices:", 2, None, "General"),
    ]


def test_excel_summary_without_invoices_looks_as_before(excel_summary):
    assert excel_summary() == [
        ("Total Invoiced:", 0, None, MONEY),
        ("Total Paid:", 0, None, MONEY),
        ("Total Outstanding:", 0, None, MONEY),
        ("Total Invoices:", 0, None, "General"),
    ]


def test_overdue_amount_in_the_stats_keeps_each_currency(add_invoice, admin_user):
    def stats():
        invoices = AnalyticsService().get_dashboard_stats(user_id=admin_user.id)["invoices"]
        return invoices["overdue_count"], invoices["overdue_amount"], invoices["overdue_by_currency"]

    assert stats() == (0, 0, {})
    add_invoice("1000.00", "EUR", paid="400.00", status="overdue")
    late_fee = add_invoice("2000.00", "EUR", status="overdue")
    late_fee.late_fee_amount = Decimal("50.00")  # not part of this amount, as before
    db.session.commit()
    add_invoice("9000.00", "USD")  # not due yet
    assert stats() == (2, 2600, {"EUR": 2600})
    add_invoice("5000.00", "USD", status="overdue")
    assert stats() == (3, None, {"EUR": 2600, "USD": 5000})
