"""Bank reconciliation: CSV dates, amounts and separators as banks write them.

Everything goes through the upload and queue pages. Expected values are worked out by hand.
"""

import io
import re
from datetime import date
from decimal import Decimal

import pytest
from factories import InvoiceFactory

from app import db
from app.models import Settings
from app.models.bank_transaction import BankTransaction

QUEUE = "/payments/reconciliation"
SKIPPED = "Not imported, date or amount not readable"
CHECK_AMOUNTS = "Please check these amounts, the file leaves a doubt"


@pytest.fixture
def web(admin_authenticated_client):
    Settings.get_settings().currency = "EUR"
    db.session.commit()
    return admin_authenticated_client


def _upload(web, body, encoding="utf-8"):
    data = {"statement": (io.BytesIO(body.encode(encoding)), "statement.csv")}
    return web.post(f"{QUEUE}/upload", data=data, follow_redirects=True).get_data(as_text=True)


def _lines():
    return [(t.booking_date.isoformat(), str(t.amount)) for t in BankTransaction.query.order_by(BankTransaction.id)]


def _amounts(web, *amounts, currency="EUR"):
    """Upload one line per amount and return the page and the amounts that were stored."""
    rows = "".join(f'2026-03-15,"{amount}",{currency}\n' for amount in amounts)
    page = _upload(web, "date,amount,currency\n" + rows)
    return page, [amount for _, amount in _lines()]


def _notes(page):
    """The notes that stay on the page, without the toasts that close by themselves."""
    box = re.search(r'<ul id="import-notes".*?</ul>', page, re.S)
    return re.findall(r"<li>(.*?)</li>", box.group(0), re.S) if box else []


def test_file_with_three_ways_of_writing(web):
    page = _upload(web, 'date,amount\n14.03.2026,500.00\n2026-03-15,"1,500"\n2026-03-16,1\'250.00\n')

    assert _lines() == [("2026-03-14", "500.00"), ("2026-03-15", "1500.00"), ("2026-03-16", "1250.00")]
    assert "3 transactions imported" in page
    assert _notes(page) == []


@pytest.mark.parametrize(
    "body",
    [
        "Date;Amount;Reference\n14.03.2026;1.234,56;Rent\n15.03.2026;-20,00;Fee\n",
        'Date;Amount;Reference\n14.03.2026;1.234,56;"Rent; March, paid"\n15.03.2026;-20,00;Fee\n',
        '"Date"\t"Amount"\t"Reference"\n14.03.2026\t1.234,56\tRent\n15.03.2026\t-20,00\tFee\n',
        'Date,Amount,Reference\n14.03.2026,"1.234,56","Rent; March"\n15.03.2026,"-20,00",Fee\n',
    ],
    ids=["semicolon", "semicolon-quoted", "tab", "comma"],
)
@pytest.mark.parametrize("encoding", ["utf-8", "utf-8-sig"])
def test_separator_comes_from_the_heading(web, body, encoding):
    _upload(web, body, encoding)

    assert _lines() == [("2026-03-14", "1234.56"), ("2026-03-15", "-20.00")]


def test_separator_inside_a_quoted_description(web):
    _upload(web, 'date;reference;amount\n14.03.2026;"Rent; March, 2 rooms";500,00\n')

    line = BankTransaction.query.one()
    assert (line.reference, line.amount) == ("Rent; March, 2 rooms", Decimal("500.00"))


@pytest.mark.parametrize(
    "written, read",
    [
        # Day first: the 14th cannot be a month
        (["03/04/2026", "14/03/2026"], ["2026-04-03", "2026-03-14"]),
        # Month first: the same first line, but now 14 is the day
        (["03/04/2026", "03/14/2026"], ["2026-03-04", "2026-03-14"]),
        (["03-04-2026", "03-14-2026"], ["2026-03-04", "2026-03-14"]),
        # Points: the day comes first
        (["03.04.2026", "5.4.2026"], ["2026-04-03", "2026-04-05"]),
        (
            ["2026-04-03", "20260404", "2026/04/05", "2026.04.06"],
            ["2026-04-03", "2026-04-04", "2026-04-05", "2026-04-06"],
        ),
        # The same day either way
        (["05/05/2026"], ["2026-05-05"]),
    ],
)
def test_day_or_month_first_is_decided_for_the_whole_file(web, written, read):
    page = _upload(web, "date,amount\n" + "".join(f"{day},10.00\n" for day in written))

    assert [day for day, _ in _lines()] == read
    assert _notes(page) == []


@pytest.mark.parametrize(
    "written, read",
    [
        (["03/04/2026"], ["2026-04-03"]),
        # The file contradicts itself: what is clear stays as it is
        (["03/04/2026", "14/03/2026", "03/15/2026"], ["2026-04-03", "2026-03-14", "2026-03-15"]),
    ],
)
def test_unsettled_date_is_read_day_first_and_named(web, written, read):
    page = _upload(web, "date,amount\n" + "".join(f"{day},10.00\n" for day in written))

    assert [day for day, _ in _lines()] == read
    [note] = _notes(page)
    assert "03/04/2026 can mean day/month or month/day" in note
    assert "2026-04-03" in note


@pytest.mark.parametrize(
    "written, read",
    [
        ("1'250.00", "1250.00"),
        ("1’250.00", "1250.00"),
        ("1 250,00", "1250.00"),
        ("1\u00a0250,00", "1250.00"),
        ("1\u202f250,00", "1250.00"),
        ("1,234,567", "1234567.00"),
        ("1.234.567", "1234567.00"),
        ("1,234.56", "1234.56"),
        ("1.234,56", "1234.56"),
        ("1234,500", "1234.50"),
        ("0,750", "0.75"),
        ("+50.00", "50.00"),
        ("(50.00)", "-50.00"),
        ("50.00-", "-50.00"),
        ("\u221250.00", "-50.00"),
        ("€500.00", "500.00"),
        ("-€1.500,00", "-1500.00"),
        ("500,00 EUR", "500.00"),
        ("0", "0.00"),
        ("1.5E3", "1500.00"),
    ],
)
def test_amount_that_is_clear_by_itself(web, written, read):
    page, amounts = _amounts(web, written)

    assert amounts == [read]
    assert _notes(page) == []


@pytest.mark.parametrize(
    "written, read",
    [
        (["1,500", "20.50"], ["1500.00", "20.50"]),
        (["1.500", "20,50"], ["1500.00", "20.50"]),
        (["-1,500", "1,234,567"], ["-1500.00", "1234567.00"]),
    ],
)
def test_three_digits_are_thousands_when_the_file_shows_it(web, written, read):
    page, amounts = _amounts(web, *written)

    assert amounts == read
    assert _notes(page) == []


@pytest.mark.parametrize(
    "written, currency, read, noted",
    [
        # Nothing settles it: thousands after a comma, decimals after a point
        (["1,500"], "EUR", ["1500.00"], "1,500 = 1500.00 (line 2)"),
        (["500", "1.500"], "EUR", ["500.00", "1.50"], "1.500 = 1.50 (line 3)"),
        # The other amounts have the same sign as decimal sign
        (["20,50", "1,500"], "EUR", ["20.50", "1.50"], "1,500 = 1.50 (line 3)"),
        # Both signs are used as decimal sign
        (["20,50", "20.50", "1,500"], "EUR", ["20.50", "20.50", "1500.00"], "1,500 = 1500.00 (line 4)"),
        # Several lines
        (["1,500", "-2,500"], "EUR", ["1500.00", "-2500.00"], "1,500 = 1500.00; -2,500 = -2500.00 (line 2, 3)"),
        # A currency with three decimals
        (["1.500"], "KWD", ["1.50"], "1.500 = 1.50 (line 2)"),
        (["1,500"], "KWD", ["1.50"], "1,500 = 1.50 (line 2)"),
    ],
)
def test_unsettled_amount_is_read_by_the_rule_and_named(web, written, currency, read, noted):
    page, amounts = _amounts(web, *written, currency=currency)

    assert amounts == read
    assert _notes(page) == [f"{CHECK_AMOUNTS}: {noted}"]


def test_three_decimals_against_thousands(web):
    page, amounts = _amounts(web, "1.500", "1,250.750", "0.250", currency="KWD")

    assert amounts == ["1.50", "1250.75", "0.25"]
    assert _notes(page) == []


@pytest.mark.parametrize(
    "written",
    ["", "abc", "500.00 DR", "-(50.00)", "--50.00", "50.00 / 20.00", "Fr.500", "NaN", "$500.00", "500.00 USD"],
)
def test_amount_that_is_not_clear_is_left_out_and_named(web, written):
    page, amounts = _amounts(web, "20.00", written, "30.00")

    assert amounts == ["20.00", "30.00"]
    assert _notes(page) == [f"{SKIPPED}: 1 (line 3)"]


def test_currency_sign_must_fit_the_line(web):
    """$500.00 in a file without a currency column must not become EUR 500.00."""
    page = _upload(web, "date,amount\n2026-03-15,$500.00\n")
    assert _lines() == []
    assert f"{SKIPPED}: 1 (line 2)" in _notes(page)

    Settings.get_settings().currency = "USD"
    db.session.commit()
    _upload(web, 'date,amount\n2026-03-15,"$1,500.00"\n')
    line = BankTransaction.query.one()
    assert (line.currency, line.amount) == ("USD", Decimal("1500.00"))


def test_unreadable_lines_are_counted_by_their_number_in_the_file(web):
    page = _upload(web, "date,amount\n2026-03-15,10.00\n\n31.02.2026,20.00\n,\n2026-03-16,30.00\nBalance,40.00\n")

    assert _lines() == [("2026-03-15", "10.00"), ("2026-03-16", "30.00")]
    assert "2 transactions imported" in page
    assert _notes(page) == [f"{SKIPPED}: 2 (line 4, 7)"]


def test_long_lists_are_cut(web):
    page = _upload(web, "date,amount\n" + "2026-03-15,?\n" * 12 + "2026-03-15,10.00\n")

    assert _notes(page) == [f"{SKIPPED}: 12 (line 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, …)"]


def test_file_in_which_nothing_can_be_read(web):
    page = _upload(web, "date,amount\nsoon,10.00\n")
    assert "No transactions found in file" in page
    assert f"{SKIPPED}: 1 (line 2)" in _notes(page)

    page = _upload(web, "when,how much\n2026-03-15,10.00\n")
    assert "No transactions found in file" in page
    assert SKIPPED not in page


def test_amount_without_quotes_is_named(web):
    """1,500 without quotes in a comma file falls into two columns."""
    page = _upload(web, "date,amount,reference\n2026-03-15,1,500,Rent\n2026-03-16,20.00,Fee,\n")

    assert _lines() == [("2026-03-15", "1.00"), ("2026-03-16", "20.00")]
    assert _notes(page) == [f"{CHECK_AMOUNTS}: 1 = 1.00 (line 2)"]


def test_windows_file_with_euro_sign(web):
    _upload(web, "date;amount;reference\n14.03.2026;1.500,00 €;Müller\n", "cp1252")

    line = BankTransaction.query.one()
    assert (line.amount, line.reference) == (Decimal("1500.00"), "Müller")


@pytest.mark.parametrize("written, offered", [("1,500.00", True), ("(1,500.00)", False), ("1,500.00-", False)])
def test_only_money_received_is_offered(web, user, project, test_client, written, offered):
    invoice = InvoiceFactory(
        invoice_number="INV-7",
        project_id=project.id,
        client_id=test_client.id,
        client_name=test_client.name,
        created_by=user.id,
        currency_code="EUR",
        total_amount=Decimal("1500.00"),
    )
    invoice.status = "sent"
    db.session.commit()
    _amounts(web, written)
    line = BankTransaction.query.one()

    page = web.get(QUEUE).get_data(as_text=True)

    assert (f'<option value="{invoice.id}">' in page) is offered
    assert ("Money out" in page) is not offered
    assert (f"{QUEUE}/{line.id}/confirm" in page) is offered


def test_file_that_was_read_before_gives_the_same_lines(web):
    page = _upload(
        web,
        "Booking Date,Amount,Reference,Name\n"
        "2026-03-14,1500.00,INV-7,Acme\n"
        "14/03/2026,-20.5,Fee,Bank\n"
        '14-03-2026,"1.234,56",Rent,Smith\n'
        '03/14/2026,"1,234.56",Rent,Smith\n'
        '20260314,"12,50",,\n'
        "2026-03-14 10:33:00, 1 250.00,,\n",
    )

    amounts = ["1500.00", "-20.50", "1234.56", "1234.56", "12.50", "1250.00"]
    assert _lines() == [("2026-03-14", amount) for amount in amounts]
    assert _notes(page) == []
    first = BankTransaction.query.order_by(BankTransaction.id).first()
    assert (first.booking_date, first.reference, first.counterparty) == (date(2026, 3, 14), "INV-7", "Acme")
