"""The cards above the payments list and the summary of the payments Excel export keep each currency separate.

Hand-computed payments used below:

    EUR 1,000.00 completed, fee  30.00            USD 5,000.00 completed, fee 145.25
    EUR   250.50 completed                        USD    60.00 pending
    EUR   400.00 pending
    EUR    70.00 failed
    EUR   120.00 refunded,  fee   5.00

    EUR: 1,840.50 in total, 1,250.50 completed,  35.00 fees, 1,805.50 net
    USD: 5,060.00 in total, 5,000.00 completed, 145.25 fees, 4,914.75 net

Adding them gives 6,900.50 / 6,250.50 / 180.25 / 6,720.25, which is not an amount in any currency.
The total, fees and net cover every status, as they did before.
"""

import io
import re
from datetime import date, timedelta
from decimal import Decimal

import pytest
from flask import template_rendered
from openpyxl import load_workbook

from app import db
from app.models import Invoice, Payment, Settings

pytestmark = [pytest.mark.unit, pytest.mark.routes]

CARDS = ("Total Payments", "Total Amount", "Completed", "Gateway Fees")
MONEY = "#,##0.00"


@pytest.fixture
def add_payment(project, admin_user):
    Settings.get_settings().currency = "EUR"
    invoice = Invoice(
        invoice_number="PAY-1",
        project_id=project.id,
        client_name="Test Client Corp",
        client_id=project.client_id,
        due_date=date.today() + timedelta(days=30),
        created_by=admin_user.id,
    )
    db.session.add(invoice)
    db.session.commit()

    def add(amount, currency="EUR", status="completed", fee=None):
        payment = Payment(
            invoice_id=invoice.id,
            amount=Decimal(amount),
            currency=currency,
            payment_date=date.today(),
            status=status,
            gateway_fee=None if fee is None else Decimal(fee),
        )
        if fee is not None:
            payment.calculate_net_amount()  # without a fee the net amount stays empty, as in older rows
        db.session.add(payment)
        db.session.commit()

    return add


@pytest.fixture
def two_currencies(add_payment):
    add_payment("1000.00", "EUR", fee="30.00")
    add_payment("250.50", "EUR")
    add_payment("400.00", "EUR", "pending")
    add_payment("70.00", "EUR", "failed")
    add_payment("120.00", "EUR", "refunded", fee="5.00")
    add_payment("5000.00", "USD", fee="145.25")
    add_payment("60.00", "USD", "pending")


@pytest.fixture
def get(client, admin_user):
    def get(url):
        with client.session_transaction() as sess:
            sess["_user_id"] = str(admin_user.id)
            sess["_fresh"] = True
        response = client.get(url)
        assert response.status_code == 200
        return response

    return get


@pytest.fixture
def cards(get):
    """{title: lines of the card below its title}"""

    def read(query=""):
        html = get(f"/payments{query}").get_data(as_text=True)
        found = {}
        for title in CARDS:
            block = re.search(rf">{title}</h3>(.*?)</div>", html, re.S).group(1)
            text = re.sub(r"<[^>]+>", "", re.sub(r"</span>|</p>", "\n", block))
            found[title] = [line.strip() for line in text.splitlines() if line.strip()]
        return found

    return read


@pytest.fixture
def excel_summary(get):
    """The rows below "Summary" in the payments Excel export: (label, value, currency, number format)"""

    def read(query=""):
        sheet = load_workbook(io.BytesIO(get(f"/payments/export/excel{query}").data)).active
        start = next(row for row in range(1, sheet.max_row + 1) if sheet.cell(row, 1).value == "Summary")
        return [
            (*(sheet.cell(row, column).value for column in (1, 2, 3)), sheet.cell(row, 2).number_format)
            for row in range(start + 1, sheet.max_row + 1)
        ]

    return read


def test_cards_show_each_currency(two_currencies, cards):
    assert cards() == {
        "Total Payments": ["7"],
        "Total Amount": ["EUR 1840.50", "USD 5060.00"],
        "Completed": ["3", "EUR 1250.50", "USD 5000.00"],
        "Gateway Fees": ["EUR 35.00", "USD 145.25"],
    }


def test_excel_summary_shows_each_currency(two_currencies, excel_summary):
    assert excel_summary() == [
        ("Total Amount:", 1840.5, "EUR", MONEY),
        ("Total Amount:", 5060, "USD", MONEY),
        ("Total Gateway Fees:", 35, "EUR", MONEY),
        ("Total Gateway Fees:", 145.25, "USD", MONEY),
        ("Total Net Amount:", 1805.5, "EUR", MONEY),
        ("Total Net Amount:", 4914.75, "USD", MONEY),
        ("Total Payments:", 7, None, "General"),
        ("Completed Payments:", 3, None, "General"),
    ]


def test_filters_apply_to_each_currency(two_currencies, cards, excel_summary):
    # Nothing here is completed and there are no fees, but both currencies stay visible
    assert cards("?status=pending") == {
        "Total Payments": ["2"],
        "Total Amount": ["EUR 400.00", "USD 60.00"],
        "Completed": ["0", "EUR 0.00", "USD 0.00"],
        "Gateway Fees": ["EUR 0.00", "USD 0.00"],
    }
    assert excel_summary("?status=pending")[:2] == [
        ("Total Amount:", 400, "EUR", MONEY),
        ("Total Amount:", 60, "USD", MONEY),
    ]


def test_no_single_number_for_several_currencies(two_currencies, get, app):
    summaries = []

    def record(sender, template, context, **extra):
        if template.name == "payments/list.html":
            summaries.append(context["summary"])

    with template_rendered.connected_to(record, app):
        get("/payments")
    (summary,) = summaries
    names = ("total_amount", "total_fees", "total_net", "completed_amount", "pending_amount", "refunded_amount")
    assert [summary[name] for name in names] == [None] * 6
    assert {code: [row[name] for name in names] for code, row in summary["by_currency"].items()} == {
        "EUR": [Decimal(n) for n in ("1840.50", "35", "1805.50", "1250.50", "400", "120")],
        "USD": [Decimal(n) for n in ("5060", "145.25", "4914.75", "5000", "60", "0")],
    }


@pytest.mark.parametrize("currency, symbol", [("EUR", "€"), ("USD", "$")])
def test_one_currency_looks_as_before(add_payment, cards, excel_summary, currency, symbol):
    Settings.get_settings().currency = currency
    add_payment("1000.00", currency, fee="30.00")
    add_payment("250.50", currency)
    add_payment("400.00", currency, "pending")
    add_payment("120.00", currency, "refunded", fee="5.00")
    assert cards() == {
        "Total Payments": ["4"],
        "Total Amount": [f"{symbol}1770.50"],
        "Completed": ["2", f"{symbol}1250.50"],
        "Gateway Fees": [f"{symbol}35.00"],
    }
    assert excel_summary() == [
        ("Total Amount:", 1770.5, None, MONEY),
        ("Total Gateway Fees:", 35, None, MONEY),
        ("Total Net Amount:", 1735.5, None, MONEY),
        ("Total Payments:", 4, None, "General"),
        ("Completed Payments:", 2, None, "General"),
    ]


def test_no_payments_looks_as_before(add_payment, cards, excel_summary):
    assert cards() == {
        "Total Payments": ["0"],
        "Total Amount": ["€0.00"],
        "Completed": ["0", "€0.00"],
        "Gateway Fees": ["€0.00"],
    }
    assert excel_summary() == [
        ("Total Amount:", 0, None, MONEY),
        ("Total Gateway Fees:", 0, None, MONEY),
        ("Total Net Amount:", 0, None, MONEY),
        ("Total Payments:", 0, None, "General"),
        ("Completed Payments:", 0, None, "General"),
    ]


def test_a_payment_without_a_currency_counts_as_eur(add_payment, cards, excel_summary):
    # The rows of the list and of the export already show such a payment as EUR
    add_payment("100.00", None)
    add_payment("20.00", "EUR")
    add_payment("3.00", "")
    assert cards()["Total Amount"] == ["€123.00"]
    add_payment("5000.00", "USD")
    assert cards()["Total Amount"] == ["EUR 123.00", "USD 5000.00"]
    assert excel_summary()[:2] == [("Total Amount:", 123, "EUR", MONEY), ("Total Amount:", 5000, "USD", MONEY)]


def test_a_code_in_lower_case_is_the_same_currency(add_payment, cards, excel_summary):
    add_payment("1000.00", "usd")
    add_payment("2000.00", "USD")
    add_payment("500.00", "EUR")
    assert cards()["Total Amount"] == ["EUR 500.00", "USD 3000.00"]
    assert excel_summary()[:2] == [("Total Amount:", 500, "EUR", MONEY), ("Total Amount:", 3000, "USD", MONEY)]
