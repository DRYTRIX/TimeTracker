"""Receivables aging report: buckets, currencies, scope and CSV.

Hand-computed invoices used below, on 2026-06-15:

    EUR   700                  due in 5 days     -> not due      700
    EUR 1,000                   10 days past due -> 1-30       1,000
    EUR 2,000 less 500 paid     45 days past due -> 31-60      1,500
    USD 4,000                  120 days past due -> over 90    4,000

EUR totals 3,200 and USD 4,000. Adding them gives 7,200, which is not an amount
in any currency.
"""

import csv
import io
import re
from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest
from flask import g

from app import db
from app.models import Client, CreditNote, Invoice, Project, Settings, User
from app.services.receivables_aging_service import bucket_for, summarize_receivables

pytestmark = [pytest.mark.unit, pytest.mark.routes]

URL = "/reports/receivables-aging"
TODAY = date(2026, 6, 15)
HEADER = ["Client", "Currency", "Invoices", "Not Due", "1-30", "31-60", "61-90", "Over 90", "Total", "As Of"]


@pytest.fixture(autouse=True)
def midday(app, time_freezer):
    time_freezer("2026-06-15 12:00:00")


def _project(name):
    client = Client(name=name)
    db.session.add(client)
    db.session.flush()
    project = Project(name=f"{name} project", client_id=client.id)
    db.session.add(project)
    db.session.commit()
    return project


@pytest.fixture
def acme(app):
    return _project("Acme")


def _invoice(project, owner, number, days, total, currency="EUR", paid="0", status="sent", payment_status=None):
    invoice = Invoice(
        invoice_number=number,
        project_id=project.id,
        client_name="Name on the document",
        client_id=project.client_id,
        due_date=TODAY - timedelta(days=days),
        created_by=owner.id,
        currency_code=currency,
        subtotal=Decimal(total),
        total_amount=Decimal(total),
        amount_paid=Decimal(paid),
    )
    invoice.status = status
    invoice.payment_status = payment_status or ("partially_paid" if Decimal(paid) else "unpaid")
    db.session.add(invoice)
    db.session.commit()
    return invoice


def _worked_example(project, owner):
    _invoice(project, owner, "A1", -5, "700")
    _invoice(project, owner, "A2", 10, "1000")
    _invoice(project, owner, "A3", 45, "2000", paid="500")
    _invoice(project, owner, "A4", 120, "4000", currency="USD")


def _login(client, user):
    # The app fixture keeps one app context open, where Flask-Login caches the previous user.
    g.pop("_login_user", None)
    with client.session_transaction() as sess:
        sess["_user_id"] = str(user.id)
        sess["_fresh"] = True


def _csv(client, user):
    _login(client, user)
    response = client.get(URL, query_string={"export": "csv"})
    assert response.status_code == 200
    assert response.mimetype == "text/csv"
    return list(csv.reader(io.StringIO(response.get_data(as_text=True))))


def _html_rows(client, user):
    """Cell texts of every table row on the page."""
    _login(client, user)
    response = client.get(URL)
    assert response.status_code == 200
    table = re.search(r"<table.*?</table>", response.get_data(as_text=True), re.S).group(0)
    return [
        [re.sub(r"<[^>]+>", "", cell).strip() for cell in re.findall(r"<td.*?</td>", row, re.S)]
        for row in re.findall(r"<tr.*?</tr>", table, re.S)
        if "<td" in row
    ]


@pytest.mark.parametrize(
    "days,bucket",
    [
        (-1, "not_due"),
        (0, "not_due"),
        (1, "days_1_30"),
        (30, "days_1_30"),
        (31, "days_31_60"),
        (60, "days_31_60"),
        (61, "days_61_90"),
        (90, "days_61_90"),
        (91, "days_over_90"),
    ],
)
def test_bucket_edges(days, bucket):
    assert bucket_for(TODAY - timedelta(days=days), TODAY) == bucket


def test_missing_due_date_is_kept_as_not_due():
    """The column is required, so this can only be a bare object; its balance must not disappear."""
    invoice = SimpleNamespace(
        client_id=1, display_client_name="Acme", currency_code="EUR", due_date=None, outstanding_amount=Decimal("80")
    )
    (row,) = summarize_receivables([invoice], TODAY)["rows"]
    assert row["not_due"] == row["total"] == Decimal("80")


def test_page_shows_worked_example(client, admin_user, acme):
    _worked_example(acme, admin_user)

    assert _html_rows(client, admin_user) == [
        ["Acme", "EUR", "3", "700.00", "1,000.00", "1,500.00", "0.00", "0.00", "3,200.00"],
        ["Acme", "USD", "1", "0.00", "0.00", "0.00", "0.00", "4,000.00", "4,000.00"],
        ["Total", "EUR", "3", "700.00", "1,000.00", "1,500.00", "0.00", "0.00", "3,200.00"],
        ["Total", "USD", "1", "0.00", "0.00", "0.00", "0.00", "4,000.00", "4,000.00"],
    ]


def test_csv_shows_worked_example(client, admin_user, acme):
    _worked_example(acme, admin_user)

    assert _csv(client, admin_user) == [
        HEADER,
        ["Acme", "EUR", "3", "700.00", "1000.00", "1500.00", "0.00", "0.00", "3200.00", "2026-06-15"],
        ["Acme", "USD", "1", "0.00", "0.00", "0.00", "0.00", "4000.00", "4000.00", "2026-06-15"],
    ]


def test_clients_have_their_own_rows_and_share_the_currency_total(client, admin_user, acme):
    globex = _project("Globex")
    _invoice(acme, admin_user, "A1", 10, "100", currency="eur")
    _invoice(acme, admin_user, "A2", 70, "20")
    _invoice(globex, admin_user, "G1", 10, "5")

    rows = _html_rows(client, admin_user)

    assert rows == [
        ["Acme", "EUR", "2", "0.00", "100.00", "0.00", "20.00", "0.00", "120.00"],
        ["Globex", "EUR", "1", "0.00", "5.00", "0.00", "0.00", "0.00", "5.00"],
        ["Total", "EUR", "3", "0.00", "105.00", "0.00", "20.00", "0.00", "125.00"],
    ]


def test_same_named_clients_are_not_merged(client, admin_user, acme):
    _invoice(acme, admin_user, "A1", 10, "100")
    _invoice(_project("ACME"), admin_user, "A2", 10, "5")

    assert [row[8] for row in _csv(client, admin_user)[1:]] == ["100.00", "5.00"]


def test_closed_invoices_are_left_out(client, admin_user, acme):
    _invoice(acme, admin_user, "DRAFT", 10, "11", status="draft")
    _invoice(acme, admin_user, "CANCELLED", 10, "12", status="cancelled")
    _invoice(acme, admin_user, "PAID", 10, "13", paid="13", status="paid", payment_status="fully_paid")
    _invoice(acme, admin_user, "OVERPAID", 10, "14", paid="20", payment_status="overpaid")
    credited = _invoice(acme, admin_user, "CREDITED", 10, "15")
    db.session.add(
        CreditNote(invoice_id=credited.id, credit_number="CN-1", amount=Decimal("15"), created_by=admin_user.id)
    )
    db.session.commit()
    assert _csv(client, admin_user) == [HEADER]
    assert _html_rows(client, admin_user) == [["No open invoice balances."]]

    _invoice(acme, admin_user, "OPEN", 10, "16", status="issued")
    assert [row[8] for row in _csv(client, admin_user)[1:]] == ["16.00"]


def test_balance_is_net_of_credits_and_includes_late_fees(client, admin_user, acme):
    """1,000 + 25 late fee - 300 paid - 200 credited = 525."""
    invoice = _invoice(acme, admin_user, "A1", 95, "1000", paid="300", status="overdue")
    invoice.late_fee_amount = Decimal("25")
    db.session.add(
        CreditNote(invoice_id=invoice.id, credit_number="CN-1", amount=Decimal("200"), created_by=admin_user.id)
    )
    db.session.commit()

    assert _csv(client, admin_user)[1][7:9] == ["525.00", "525.00"]


def test_non_admin_sees_only_invoices_they_created(client, admin_user, user, acme):
    """Same rule as the invoice list, on the page and in the CSV."""
    globex = _project("Globex")
    _invoice(acme, admin_user, "A1", 10, "1000")
    _invoice(globex, user, "G1", 10, "5")

    assert [row[0] for row in _html_rows(client, user)] == ["Globex", "Total"]
    assert _csv(client, user)[1:] == [
        ["Globex", "EUR", "1", "0.00", "5.00", "0.00", "0.00", "0.00", "5.00", "2026-06-15"]
    ]
    assert [row[0] for row in _csv(client, admin_user)[1:]] == ["Acme", "Globex"]


def test_requires_login(client):
    response = client.get(URL)
    assert response.status_code == 302
    assert "/login" in response.headers["Location"]


@pytest.mark.parametrize("module", ["reports", "invoices"])
def test_needs_both_modules(client, user, acme, module):
    settings = Settings.get_settings()
    settings.disabled_module_ids = [module]
    db.session.commit()
    _login(client, user)

    assert client.get(URL).status_code == 403
    assert client.get(URL, query_string={"export": "csv"}).status_code == 403


def test_today_is_the_calendar_day_in_the_app_timezone(client, admin_user, acme, time_freezer):
    """20:00 UTC on 15 June is already 16 June in Tokyo, so an invoice due on the 15th is one day late."""
    settings = Settings.get_settings()
    settings.timezone = "Asia/Tokyo"
    db.session.commit()
    _invoice(acme, admin_user, "A1", 0, "100")
    time_freezer("2026-06-15 20:00:00")

    row = _csv(client, admin_user)[1]

    assert row[3:5] == ["0.00", "100.00"]
    assert row[9] == "2026-06-16"


def test_reports_page_links_to_the_report(client, admin_user):
    _login(client, admin_user)
    assert f'href="{URL}"' in client.get("/reports").get_data(as_text=True)
