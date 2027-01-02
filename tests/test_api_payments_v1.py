import os
import tempfile
import uuid

import pytest

pytestmark = [pytest.mark.api, pytest.mark.integration]

from datetime import date, timedelta
from decimal import Decimal

from app import create_app, db
from app.models import ApiToken, Client, Invoice, Project, User


@pytest.fixture
def app():
    unique_db_path = os.path.join(tempfile.gettempdir(), f"test_api_payments_{uuid.uuid4().hex}.sqlite")

    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{unique_db_path}",
            "WTF_CSRF_ENABLED": False,
        }
    )
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def user(app):
    u = User(username="payuser", email="payuser@example.com", role="admin")
    u.is_active = True
    db.session.add(u)
    db.session.commit()
    return u


@pytest.fixture
def api_token(app, user):
    token, plain = ApiToken.create_token(
        user_id=user.id, name="Payments Token", scopes="read:payments,write:payments,read:invoices"
    )
    db.session.add(token)
    db.session.commit()
    return plain


@pytest.fixture
def setup_invoice(app, user):
    c = Client(name="Pay Client", email="client@example.com")
    db.session.add(c)
    db.session.commit()
    p = Project(name="Pay Project", client_id=c.id, status="active")
    db.session.add(p)
    db.session.commit()
    inv = Invoice(
        invoice_number=Invoice.generate_invoice_number(),
        project_id=p.id,
        client_name=c.name,
        client_id=c.id,
        due_date=date.today(),
        created_by=user.id,
    )
    db.session.add(inv)
    db.session.commit()
    return inv


def _auth(t):
    return {"Authorization": f"Bearer {t}", "Content-Type": "application/json"}


def test_payments_crud(client, api_token, setup_invoice):
    inv = setup_invoice
    # list empty
    r = client.get(f"/api/v1/payments?invoice_id={inv.id}", headers=_auth(api_token))
    assert r.status_code == 200
    assert r.get_json()["payments"] == []

    # create
    payload = {"invoice_id": inv.id, "amount": 100.0, "currency": "EUR", "method": "bank_transfer"}
    r = client.post("/api/v1/payments", headers=_auth(api_token), json=payload)
    assert r.status_code == 201
    pay = r.get_json()["payment"]
    pid = pay["id"]
    assert pay["amount"] == 100.0

    # get
    r = client.get(f"/api/v1/payments/{pid}", headers=_auth(api_token))
    assert r.status_code == 200

    # update
    r = client.patch(f"/api/v1/payments/{pid}", headers=_auth(api_token), json={"notes": "noted"})
    assert r.status_code == 200
    assert r.get_json()["payment"]["notes"] == "noted"

    # delete
    r = client.delete(f"/api/v1/payments/{pid}", headers=_auth(api_token))
    assert r.status_code == 200


def test_create_payment_updates_invoice_amount_paid(client, api_token, setup_invoice):
    inv = setup_invoice
    inv.total_amount = 10
    db.session.commit()

    for amount, expected_paid, expected_status in ((1.0, 1.0, "partially_paid"), (5.0, 6.0, "partially_paid")):
        r = client.post(
            "/api/v1/payments",
            headers=_auth(api_token),
            json={"invoice_id": inv.id, "amount": amount, "method": "bank_transfer"},
        )
        assert r.status_code == 201
        db.session.expire_all()
        invoice = db.session.get(Invoice, inv.id)
        assert float(invoice.amount_paid) == expected_paid
        assert invoice.payment_status == expected_status


def test_refunding_payment_updates_invoice_amount_paid(client, api_token, setup_invoice):
    inv = setup_invoice
    inv.total_amount = 10
    db.session.commit()

    r = client.post(
        "/api/v1/payments",
        headers=_auth(api_token),
        json={"invoice_id": inv.id, "amount": 10.0, "method": "bank_transfer"},
    )
    assert r.status_code == 201
    pid = r.get_json()["payment"]["id"]
    db.session.expire_all()
    assert db.session.get(Invoice, inv.id).payment_status == "fully_paid"

    r = client.patch(f"/api/v1/payments/{pid}", headers=_auth(api_token), json={"status": "refunded"})
    assert r.status_code == 200
    db.session.expire_all()
    invoice = db.session.get(Invoice, inv.id)
    assert float(invoice.amount_paid) == 0.0
    assert invoice.payment_status == "unpaid"


def _sent_invoice(inv, *, due_in_days=30, total=1000):
    """The fixture invoice, sent, with an amount to pay."""
    inv.subtotal = Decimal(total)
    inv.total_amount = Decimal(total)
    inv.due_date = date.today() + timedelta(days=due_in_days)
    inv.status = "sent"
    db.session.commit()
    return inv.id


def _pay(client, token, invoice_id, amount):
    r = client.post("/api/v1/payments", headers=_auth(token), json={"invoice_id": invoice_id, "amount": amount})
    assert r.status_code == 201
    return r.get_json()["payment"]["id"]


def _change_payment(client, token, payment_id, **fields):
    r = client.patch(f"/api/v1/payments/{payment_id}", headers=_auth(token), json=fields)
    assert r.status_code == 200


def _reload(invoice_id):
    db.session.expire_all()
    return db.session.get(Invoice, invoice_id)


@pytest.mark.parametrize("new_status", ["refunded", "failed", "pending"])
def test_invoice_is_open_again_when_its_only_payment_no_longer_counts(client, api_token, setup_invoice, new_status):
    invoice_id = _sent_invoice(setup_invoice)
    payment_id = _pay(client, api_token, invoice_id, 1000)
    assert _reload(invoice_id).status == "paid"

    _change_payment(client, api_token, payment_id, status=new_status)

    invoice = _reload(invoice_id)
    assert (invoice.status, invoice.payment_status) == ("sent", "unpaid")
    assert invoice.outstanding_amount == Decimal("1000")


def test_past_due_invoice_is_overdue_again_after_its_payment_is_refunded(client, api_token, setup_invoice):
    invoice_id = _sent_invoice(setup_invoice, due_in_days=-30)
    payment_id = _pay(client, api_token, invoice_id, 1000)
    assert _reload(invoice_id).is_overdue is False

    _change_payment(client, api_token, payment_id, status="refunded")

    assert _reload(invoice_id).is_overdue is True


def test_reopened_invoice_is_paid_again_when_the_payment_is_completed_again(client, api_token, setup_invoice):
    invoice_id = _sent_invoice(setup_invoice)
    payment_id = _pay(client, api_token, invoice_id, 1000)
    _change_payment(client, api_token, payment_id, status="pending")
    assert _reload(invoice_id).status == "sent"

    _change_payment(client, api_token, payment_id, status="completed")

    invoice = _reload(invoice_id)
    assert (invoice.status, invoice.payment_status) == ("paid", "fully_paid")
    assert invoice.outstanding_amount == Decimal("0")


@pytest.mark.parametrize(
    "amounts, expected_status, expected_payment_status, expected_outstanding",
    [
        # The first payment is refunded; what is left is worked out by hand.
        ((600, 400), "sent", "partially_paid", "600"),  # 1000 - 400
        ((600, 1000), "paid", "fully_paid", "0"),  # 1000 - 1000
        ((600, 1200), "paid", "overpaid", "-200"),  # 1000 - 1200
    ],
)
def test_refunding_one_of_two_payments_follows_what_is_left(
    client, api_token, setup_invoice, amounts, expected_status, expected_payment_status, expected_outstanding
):
    invoice_id = _sent_invoice(setup_invoice)
    first, _second = [_pay(client, api_token, invoice_id, amount) for amount in amounts]

    _change_payment(client, api_token, first, status="refunded")

    invoice = _reload(invoice_id)
    assert (invoice.status, invoice.payment_status) == (expected_status, expected_payment_status)
    assert invoice.outstanding_amount == Decimal(expected_outstanding)


def test_refund_leaves_an_overdue_invoice_overdue(client, api_token, setup_invoice):
    invoice_id = _sent_invoice(setup_invoice, due_in_days=-30)
    payment_id = _pay(client, api_token, invoice_id, 300)
    _reload(invoice_id).status = "overdue"
    db.session.commit()

    _change_payment(client, api_token, payment_id, status="refunded")

    invoice = _reload(invoice_id)
    assert (invoice.status, invoice.payment_status) == ("overdue", "unpaid")


def test_other_currency_is_a_conflict(client, api_token, setup_invoice):
    """1,000 GEL does not pay 1,000 EUR; without a currency the payment is in the one of the invoice"""
    invoice_id = _sent_invoice(setup_invoice)
    body = {"invoice_id": invoice_id, "amount": 1000}

    r = client.post("/api/v1/payments", headers=_auth(api_token), json={**body, "currency": "GEL"})
    assert (r.status_code, r.get_json()["error_code"]) == (409, "currency_mismatch")
    assert _reload(invoice_id).amount_paid == Decimal("0")

    url = f"/api/v1/payments/{_pay(client, api_token, invoice_id, 1000)}"
    r = client.patch(url, headers=_auth(api_token), json={"currency": "GEL"})
    assert (r.status_code, r.get_json()["error_code"]) == (409, "currency_mismatch")
    r = client.patch(url, headers=_auth(api_token), json={"currency": "", "notes": "Checked"})
    assert (r.status_code, r.get_json()["payment"]["currency"]) == (200, "EUR")
