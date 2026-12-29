"""Nano (XNO) payment provider: quotes, ledger matching and settlement.

The node and the exchange rate are faked, so these tests need no network.
"""

import json
import time
from decimal import Decimal
from unittest.mock import patch

import pytest

pytestmark = [pytest.mark.integration]

from app import db
from app.models import Payment
from app.models.payment_gateway import PaymentGateway, PaymentTransaction
from app.payments.nano_provider import NanoProvider, unique_raw_amount
from app.services import nano_checkout
from app.services.checkout_service import CheckoutService
from app.utils.nano_currency import RAW_PER_MICRO_XNO, normalize_account, payment_uri, raw_to_xno_str

SHOP = "nano_3t6k35gi95xu6tergt6p69ck76ogmitsa8mnijtpxm9fkcm736xtoncuohr3"
PAYER = "nano_1ipx847tk8o46pwxt5qjdbncjqcbwcc1rrmqnkztrfjy5k7z4imsrata9est"
SEND_A = "A" * 64
SEND_B = "B" * 64


class FakeNode:
    """Answers receivable / account_history / block_info from in-memory sends."""

    def __init__(self):
        self.sends = {}  # hash -> dict(amount, to, pocketed, confirmed, seen_at)
        self.calls = 0

    def add(self, block_hash, amount, to=SHOP, pocketed=False, confirmed=True, seen_at=None):
        self.sends[block_hash] = {
            "amount": str(amount),
            "to": to,
            "pocketed": pocketed,
            "confirmed": confirmed,
            "seen_at": int(seen_at if seen_at is not None else time.time()),
        }

    def __call__(self, provider, body):
        self.calls += 1
        action = body["action"]
        if action == "receivable":
            return {
                "blocks": {
                    h: {"amount": s["amount"], "source": PAYER}
                    for h, s in self.sends.items()
                    if s["to"] == body["account"] and not s["pocketed"]
                }
            }
        if action == "account_history":
            return {
                "history": [
                    {
                        "type": "state",
                        # pocketed="open": the receive that opened the account
                        "subtype": "open" if s["pocketed"] == "open" else "receive",
                        "amount": s["amount"],
                        "link": h,
                        "hash": "R" + h[1:],
                    }
                    for h, s in self.sends.items()
                    if s["to"] == body["account"] and s["pocketed"]
                ]
            }
        if action == "block_info":
            s = self.sends.get(body["hash"])
            if not s:
                return {"error": "Block not found"}
            return {
                "block_account": PAYER,
                "amount": s["amount"],
                "confirmed": "true" if s["confirmed"] else "false",
                "subtype": "send",
                "local_timestamp": str(s["seen_at"]),
                "contents": {"type": "state", "link_as_account": s["to"]},
            }
        raise AssertionError(action)


@pytest.fixture
def node():
    fake = FakeNode()
    with patch.object(NanoProvider, "_rpc", lambda self, body: fake(self, body)), patch.object(
        NanoProvider, "xno_rate", lambda self, currency: Decimal("0.50") if currency.upper() == "EUR" else None
    ):
        yield fake


@pytest.fixture
def nano_gateway(app):
    gw = PaymentGateway(
        name="nano",
        provider="nano",
        config=json.dumps({"address": SHOP}),
        is_active=True,
        is_test_mode=False,
    )
    db.session.add(gw)
    db.session.commit()
    return gw


@pytest.fixture
def eur_invoice(app, invoice_with_items):
    invoice, _items = invoice_with_items
    invoice.currency_code = "EUR"
    db.session.commit()
    return invoice


def _start(app, invoice):
    with app.test_request_context():
        return CheckoutService().start_checkout(
            invoice, success_endpoint="payment_gateways.payment_success", cancel_endpoint="invoices.view_invoice"
        )


def _quote(invoice):
    tx = PaymentTransaction.query.filter_by(invoice_id=invoice.id, payment_method="nano").first()
    return tx, int(tx.gateway_response["nano"]["amount_raw"])


# --- helpers ---------------------------------------------------------------


def test_account_checksum():
    assert normalize_account(SHOP) == SHOP
    assert normalize_account(SHOP.replace("nano_", "xrb_")) == SHOP
    assert normalize_account("  " + SHOP.upper() + " ") == SHOP
    assert normalize_account(SHOP[:-1] + "4") is None  # one character off: checksum fails
    assert normalize_account("nano_123") is None
    assert normalize_account(None) is None


def test_amount_and_uri_helpers():
    assert raw_to_xno_str(12_345_678 * RAW_PER_MICRO_XNO) == "12.345678"
    assert raw_to_xno_str(10**30) == "1"
    assert payment_uri(SHOP, 10**30) == f"nano:{SHOP}?amount={10**30}"
    base = 5_000_000
    assert unique_raw_amount(base, set()) == base * RAW_PER_MICRO_XNO
    assert unique_raw_amount(base, {base * RAW_PER_MICRO_XNO}) == (base + 1) * RAW_PER_MICRO_XNO


def test_registry_includes_nano():
    from app.payments.registry import PROVIDERS

    assert PROVIDERS["nano"] is NanoProvider


def test_checkout_refuses_bad_address_currency_and_missing_rate():
    common = dict(invoice_id=1, amount=Decimal("10"), success_url="https://x/s", cancel_url="https://x/c")
    assert NanoProvider({"address": SHOP[:-1] + "4"}).create_checkout_session(currency="EUR", **common).success is False
    with patch.object(NanoProvider, "xno_rate", lambda self, c: None):
        result = NanoProvider({"address": SHOP}).create_checkout_session(currency="EUR", **common)
        assert result.success is False and "rate" in result.message
        gbp = NanoProvider({"address": SHOP}).create_checkout_session(currency="GBP", **common)
        assert gbp.success is False and "GBP" in gbp.message
    xno = NanoProvider({"address": SHOP}).create_checkout_session(currency="XNO", **common)
    assert xno.success is True and xno.raw["base_micro_xno"] == 10_000_000


def test_webhook_is_refused():
    assert NanoProvider({"address": SHOP}).verify_webhook(b"{}", {}).valid is False


# --- checkout and settlement ------------------------------------------------


def test_start_checkout_stores_quote_and_reuses_it(app, node, nano_gateway, eur_invoice):
    first = _start(app, eur_invoice)
    assert first["success"] is True and "/pay/nano/" in first["url"]
    tx, raw = _quote(eur_invoice)
    assert tx.status == "pending" and tx.currency == "EUR"
    expected_micro = int((Decimal(tx.amount) / Decimal("0.50")) * 1_000_000)
    assert raw == expected_micro * RAW_PER_MICRO_XNO
    second = _start(app, eur_invoice)
    assert second["url"] == first["url"]
    assert PaymentTransaction.query.filter_by(invoice_id=eur_invoice.id).count() == 1


def test_open_quotes_get_distinct_amounts(app, node, nano_gateway, eur_invoice):
    _start(app, eur_invoice)
    tx, raw = _quote(eur_invoice)
    # Expire the first quote's reuse window but keep it open for late payments.
    nano = dict(tx.gateway_response["nano"], expires_at=int(time.time()) - 1)
    tx.gateway_response = {"nano": nano}
    db.session.commit()
    _start(app, eur_invoice)
    raws = sorted(
        int(t.gateway_response["nano"]["amount_raw"])
        for t in PaymentTransaction.query.filter_by(invoice_id=eur_invoice.id).all()
    )
    assert raws == [raw, raw + RAW_PER_MICRO_XNO]


def test_receivable_payment_settles_invoice(app, node, nano_gateway, eur_invoice):
    _start(app, eur_invoice)
    tx, raw = _quote(eur_invoice)
    assert nano_checkout.check_nano_transaction(tx, force=True) == "pending"
    node.add(SEND_A, raw)
    assert nano_checkout.check_nano_transaction(tx, force=True) == "completed"
    db.session.refresh(tx)
    db.session.refresh(eur_invoice)
    assert tx.transaction_id == SEND_A and tx.status == "completed"
    payment = Payment.query.filter_by(gateway_transaction_id=SEND_A).one()
    assert payment.currency == "EUR" and Decimal(payment.amount) == Decimal(tx.amount)
    assert eur_invoice.payment_status == "fully_paid"


@pytest.mark.parametrize("pocketed", [True, "open"])
def test_already_pocketed_payment_is_found_by_its_send_hash(app, node, nano_gateway, eur_invoice, pocketed):
    _start(app, eur_invoice)
    tx, raw = _quote(eur_invoice)
    node.add(SEND_A, raw, pocketed=pocketed)
    assert nano_checkout.check_nano_transaction(tx, force=True) == "completed"
    assert Payment.query.filter_by(gateway_transaction_id=SEND_A).count() == 1


@pytest.mark.parametrize(
    "kwargs",
    [
        {"amount_delta": 1},
        {"to": PAYER},
        {"confirmed": False},
        {"seen_at": 1_000_000},  # the node saw it long before the quote existed
    ],
)
def test_non_matching_sends_are_ignored(app, node, nano_gateway, eur_invoice, kwargs):
    _start(app, eur_invoice)
    tx, raw = _quote(eur_invoice)
    delta = kwargs.pop("amount_delta", 0)
    node.add(SEND_A, raw + delta, **kwargs)
    assert nano_checkout.check_nano_transaction(tx, force=True) == "pending"
    assert Payment.query.filter_by(invoice_id=eur_invoice.id).count() == 0


def test_a_send_claimed_by_another_quote_is_not_reused(app, node, nano_gateway, eur_invoice):
    _start(app, eur_invoice)
    tx, raw = _quote(eur_invoice)
    other = PaymentTransaction(
        invoice_id=eur_invoice.id,
        gateway_id=nano_gateway.id,
        transaction_id=SEND_A,
        amount=Decimal("1.00"),
        currency="EUR",
        status="completed",
        payment_method="nano",
        gateway_response={},
    )
    db.session.add(other)
    db.session.commit()
    node.add(SEND_A, raw)
    assert nano_checkout.check_nano_transaction(tx, force=True) == "pending"
    node.add(SEND_B, raw)
    assert nano_checkout.check_nano_transaction(tx, force=True) == "completed"
    db.session.refresh(tx)
    assert tx.transaction_id == SEND_B


def test_repeated_checks_record_one_payment_and_one_event(app, node, nano_gateway, eur_invoice):
    _start(app, eur_invoice)
    tx, raw = _quote(eur_invoice)
    node.add(SEND_A, raw)
    with patch("app.services.payment_gateway_service.emit_event") as emitted:
        for _ in range(3):
            nano_checkout.check_nano_transaction(tx, force=True)
        assert nano_checkout.check_open_nano_payments() == 0
    assert Payment.query.filter_by(gateway_transaction_id=SEND_A).count() == 1
    assert emitted.call_count == 1


def test_scheduler_settles_a_closed_page(app, node, nano_gateway, eur_invoice):
    from app.utils.scheduled_tasks import check_nano_payments

    _start(app, eur_invoice)
    _tx, raw = _quote(eur_invoice)
    node.add(SEND_A, raw, pocketed=True)
    assert check_nano_payments() == 1
    assert Payment.query.filter_by(gateway_transaction_id=SEND_A).count() == 1


def test_node_lookups_are_throttled_per_quote(app, node, nano_gateway, eur_invoice):
    _start(app, eur_invoice)
    tx, _raw = _quote(eur_invoice)
    nano_checkout.check_nano_transaction(tx)
    calls = node.calls
    nano_checkout.check_nano_transaction(tx)
    assert node.calls == calls


# --- pay page ----------------------------------------------------------------


def test_pay_page_opens_without_login_and_bad_tokens_404(app, client, node, nano_gateway, eur_invoice):
    _start(app, eur_invoice)
    tx, raw = _quote(eur_invoice)
    token = nano_checkout.public_token(tx)
    page = client.get(f"/pay/nano/{token}")
    assert page.status_code == 200
    body = page.get_data(as_text=True)
    assert raw_to_xno_str(raw) in body and SHOP in body and "<svg" in body
    assert client.get(f"/pay/nano/{tx.id}-wrong").status_code == 404
    assert client.get("/pay/nano/nonsense").status_code == 404
    status = client.get(f"/pay/nano/{token}/status").get_json()
    assert status["paid"] is False


def test_status_endpoint_reports_payment(app, client, node, nano_gateway, eur_invoice):
    _start(app, eur_invoice)
    tx, raw = _quote(eur_invoice)
    node.add(SEND_A, raw)
    status = client.get(f"/pay/nano/{nano_checkout.public_token(tx)}/status").get_json()
    assert status["paid"] is True and status["redirect"]


@patch("app.utils.secret_crypto.encrypt_if_possible", lambda value: value)
def test_gateway_form_validates_the_address(admin_authenticated_client):
    admin_authenticated_client.post(
        "/payment-gateways/create",
        data={"name": "nano", "provider": "nano", "nano_address": SHOP[:-1] + "4"},
    )
    assert PaymentGateway.query.filter_by(name="nano").first() is None
    admin_authenticated_client.post(
        "/payment-gateways/create",
        data={"name": "nano", "provider": "nano", "nano_address": SHOP.replace("nano_", "xrb_")},
    )
    gw = PaymentGateway.query.filter_by(name="nano").one()
    from app.payments.registry import parse_gateway_config

    assert parse_gateway_config(gw)["address"] == SHOP
