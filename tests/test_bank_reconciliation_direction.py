"""Bank reconciliation: only money received, in the invoice's currency, settles an invoice.

Everything goes through the upload, queue and confirm pages. Amounts are worked out by hand.
"""

import io
import re
from datetime import date
from decimal import Decimal

import pytest
from factories import InvoiceFactory

from app import db
from app.models import Invoice, Payment, Settings
from app.models.bank_transaction import BankTransaction

QUEUE = "/payments/reconciliation"


def _csv(amount, currency="EUR", text="Transfer"):
    return "statement.csv", f"date,amount,currency,reference\n2026-03-02,{amount},{currency},{text}\n"


def _camt(amount, currency="EUR", text="Transfer", direction=None, after_direction="", details=""):
    """One CAMT.053 entry, its elements in the order of the schema."""
    direction = direction or ("DBIT" if amount.startswith("-") else "CRDT")
    return "statement.xml", (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.08"><BkToCstmrStmt><Stmt><Ntry>'
        f'<Amt Ccy="{currency}">{amount.lstrip("-")}</Amt><CdtDbtInd>{direction}</CdtDbtInd>{after_direction}'
        f"<BookgDt><Dt>2026-03-02</Dt></BookgDt>{details}<AddtlNtryInf>{text}</AddtlNtryInf>"
        "</Ntry></Stmt></BkToCstmrStmt></Document>"
    )


both_formats = pytest.mark.parametrize("statement", [_csv, _camt], ids=["csv", "camt"])


@pytest.fixture
def web(admin_authenticated_client):
    return admin_authenticated_client


@pytest.fixture
def make_invoice(user, project, test_client):
    def _make(number, total="500.00", currency="EUR"):
        invoice = InvoiceFactory(
            invoice_number=number,
            project_id=project.id,
            client_id=test_client.id,
            client_name=test_client.name,
            created_by=user.id,
            currency_code=currency,
            total_amount=Decimal(total),
        )
        invoice.status = "sent"
        db.session.commit()
        return invoice.id

    return _make


def _import(web, file):
    """Upload a statement with one line and return that line."""
    name, body = file
    data = {"statement": (io.BytesIO(body.encode("utf-8")), name)}
    page = web.post(f"{QUEUE}/upload", data=data, follow_redirects=True).get_data(as_text=True)
    assert "1 transactions imported" in page
    return BankTransaction.query.order_by(BankTransaction.id.desc()).first()


def _offered(web):
    """Ids of the invoices the queue lets the user pick, and the page."""
    page = web.get(QUEUE).get_data(as_text=True)
    return [int(value) for value in re.findall(r'<option value="(\d+)">', page)], page


def _confirm(web, line_id, invoice_id):
    url = f"{QUEUE}/{line_id}/confirm"
    page = web.post(url, data={"invoice_id": invoice_id}, follow_redirects=True).get_data(as_text=True)
    db.session.expire_all()
    return page


def _assert_nothing_recorded(line_id, invoice_id):
    assert Payment.query.count() == 0
    invoice = db.session.get(Invoice, invoice_id)
    assert (invoice.status, invoice.payment_status, invoice.outstanding_amount) == ("sent", "unpaid", 500)
    line = db.session.get(BankTransaction, line_id)
    assert (line.match_status, line.matched_invoice_id) == (BankTransaction.MATCH_PENDING, None)


@both_formats
def test_money_out_is_shown_without_an_invoice(web, make_invoice, statement):
    make_invoice("INV-7")
    line = _import(web, statement("-500.00", text="Office rent"))
    assert line.amount == Decimal("-500.00")

    offered, page = _offered(web)

    assert offered == []
    assert "EUR -500.00" in page
    assert "Money out" in page
    assert f"{QUEUE}/{line.id}/confirm" not in page
    assert f"{QUEUE}/{line.id}/ignore" in page


@both_formats
def test_money_out_cannot_be_confirmed(web, make_invoice, statement):
    """As from a page that was opened before the update."""
    invoice_id = make_invoice("INV-7")
    line_id = _import(web, statement("-500.00", text="Office rent")).id

    page = _confirm(web, line_id, invoice_id)

    _assert_nothing_recorded(line_id, invoice_id)
    assert "Only money received can be matched to an invoice" in page


@both_formats
def test_another_currency_is_not_offered(web, make_invoice, statement):
    make_invoice("INV-7")
    _import(web, statement("500.00", "USD"))

    offered, page = _offered(web)

    assert offered == []
    assert "USD 500.00" in page
    assert "No matches" in page


@both_formats
def test_another_currency_cannot_be_confirmed(web, make_invoice, statement):
    invoice_id = make_invoice("INV-7")
    line_id = _import(web, statement("500.00", "USD")).id

    page = _confirm(web, line_id, invoice_id)

    _assert_nothing_recorded(line_id, invoice_id)
    assert "The bank line is in USD, the invoice in EUR" in page


@both_formats
@pytest.mark.parametrize("currency", ["EUR", "USD"])
def test_money_received_still_settles_the_invoice(web, make_invoice, statement, currency):
    make_invoice("INV-6", total="480.00", currency=currency)
    invoice_id = make_invoice("INV-7", currency=currency)
    line_id = _import(web, statement("500.00", currency, text="Payment")).id

    offered, page = _offered(web)
    assert offered == [invoice_id]
    assert "(score 2.0)" in page
    assert "Money out" not in page

    assert "Payment recorded and transaction matched" in _confirm(web, line_id, invoice_id)

    payment = Payment.query.one()
    assert (payment.invoice_id, payment.amount, payment.currency) == (invoice_id, 500, currency)
    assert (payment.payment_date, payment.status) == (date(2026, 3, 2), "completed")
    invoice = db.session.get(Invoice, invoice_id)
    assert (invoice.status, invoice.payment_status, invoice.outstanding_amount) == ("paid", "fully_paid", 0)
    line = db.session.get(BankTransaction, line_id)
    assert (line.match_status, line.matched_payment_id) == (BankTransaction.MATCH_MATCHED, payment.id)


def test_each_line_gets_the_invoice_in_its_currency(web, make_invoice):
    euro, dollar = make_invoice("INV-7"), make_invoice("INV-8", currency="usd")
    euro_line = _import(web, _csv("500.00", "EUR")).id
    dollar_line = _import(web, _csv("500.00", "USD")).id

    page = _offered(web)[1]
    by_line = {
        int(line): [int(value) for value in re.findall(r'<option value="(\d+)">', form)]
        for line, form in re.findall(rf"{QUEUE}/(\d+)/confirm(.*?)</form>", page, re.S)
    }

    assert by_line == {euro_line: [euro], dollar_line: [dollar]}


CHARGE_V2 = '<Chrgs><Amt Ccy="EUR">5.00</Amt><CdtDbtInd>{0}</CdtDbtInd></Chrgs>'
CHARGE_V8 = '<Chrgs><Rcrd><Amt Ccy="EUR">5.00</Amt><CdtDbtInd>{0}</CdtDbtInd></Rcrd></Chrgs>'
INTEREST = '<Intrst><Rcrd><Amt Ccy="EUR">5.00</Amt><CdtDbtInd>{0}</CdtDbtInd></Rcrd></Intrst>'


@pytest.mark.parametrize(
    "extra",
    [
        CHARGE_V8,
        INTEREST,
        f"<NtryDtls><TxDtls>{CHARGE_V2}</TxDtls></NtryDtls>",
        f"<NtryDtls><TxDtls>{CHARGE_V8}</TxDtls></NtryDtls>",
    ],
    ids=["entry-charge", "entry-interest", "detail-charge-v2", "detail-charge-v8"],
)
def test_a_charge_inside_a_camt_entry_does_not_turn_it_round(web, make_invoice, extra):
    invoice_id = make_invoice("INV-7")

    paid_out = _import(web, _camt("-500.00", details=extra.format("CRDT")))
    assert paid_out.amount == Decimal("-500.00")
    assert _offered(web)[0] == []

    received = _import(web, _camt("500.00", details=extra.format("DBIT")))
    assert received.amount == Decimal("500.00")
    assert _offered(web)[0] == [invoice_id]


@pytest.mark.parametrize("direction, amount", [("DBIT", "-500.00"), ("CRDT", "500.00")])
def test_a_reversal_keeps_the_direction_of_its_own_booking(web, make_invoice, direction, amount):
    """RvslInd says what the entry undoes; CdtDbtInd is already the way the money went this time.

    DBIT with a reversal is a customer's payment going back.
    """
    invoice_id = make_invoice("INV-7")
    line = _import(web, _camt("500.00", direction=direction, after_direction="<RvslInd>true</RvslInd>"))

    assert line.amount == Decimal(amount)
    assert _offered(web)[0] == ([invoice_id] if direction == "CRDT" else [])


@pytest.mark.parametrize(
    "body",
    [
        "date,amount,reference\n2026-03-02,500.00,Payment\n",
        "date,amount,reference,currency\n2026-03-02,500.00,Payment,\n",
    ],
    ids=["no-column", "empty"],
)
@pytest.mark.parametrize("own, other", [("USD", "EUR"), ("EUR", "USD")])
def test_a_file_without_a_currency_uses_the_one_in_settings(web, make_invoice, body, own, other):
    Settings.get_settings().currency = own
    db.session.commit()
    make_invoice("INV-6", currency=other)
    invoice_id = make_invoice("INV-7", currency=own)

    line = _import(web, ("statement.csv", body))
    line_id = line.id

    assert line.currency == own
    assert _offered(web)[0] == [invoice_id]
    _confirm(web, line_id, invoice_id)
    assert Payment.query.one().currency == own


def test_the_currency_in_the_file_wins_over_settings(web):
    Settings.get_settings().currency = "USD"
    db.session.commit()

    assert _import(web, _csv("500.00", "eur")).currency == "EUR"
    assert _import(web, _camt("500.00", "EUR")).currency == "EUR"


@both_formats
def test_a_zero_line_settles_nothing(web, make_invoice, statement):
    make_invoice("INV-6", total="0.03")  # within the tolerance of 0.05
    invoice_id = make_invoice("INV-7")
    line_id = _import(web, statement("0.00")).id

    offered, page = _offered(web)
    assert offered == []
    assert "No matches" in page
    assert "Money out" not in page

    _confirm(web, line_id, invoice_id)
    _assert_nothing_recorded(line_id, invoice_id)
