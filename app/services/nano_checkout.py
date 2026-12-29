"""Nano (XNO) checkout: stored quotes, the pay page token and on-ledger confirmation.

A quote is a pending ``PaymentTransaction`` (``payment_method="nano"``) whose
``gateway_response["nano"]`` holds the account, the exact raw amount and the quote times.
Its ``transaction_id`` is a placeholder until a payment is found; it then becomes the send
block hash. ``transaction_id`` is unique, so the same Nano payment cannot settle two invoices.
"""

import hmac
import logging
import re
import secrets
import time
from decimal import Decimal
from typing import Optional

import requests
from flask import url_for

from app import db
from app.models import Invoice
from app.models.payment_gateway import PaymentGateway, PaymentTransaction
from app.payments.base import WebhookResult
from app.payments.nano_provider import NanoProvider, unique_raw_amount
from app.payments.registry import get_provider
from app.utils.db import safe_commit
from app.utils.nano_currency import payment_uri, raw_to_xno_str

logger = logging.getLogger(__name__)

QUOTE_PREFIX = "nano-quote-"
# A payment that arrives after the quote expired is still matched for this long.
LATE_PAYMENT_GRACE_SECONDS = 7 * 24 * 3600
# The pay page polls; the node is asked at most once per quote in this window.
CHECK_INTERVAL_SECONDS = 5
_HASH_RE = re.compile(r"^[0-9A-F]{64}$")


def _nano(tx: PaymentTransaction) -> dict:
    return dict((tx.gateway_response or {}).get("nano") or {})


def _set_nano(tx: PaymentTransaction, nano: dict) -> None:
    response = dict(tx.gateway_response or {})
    response["nano"] = nano
    tx.gateway_response = response  # reassign so the JSON column is marked dirty


def public_token(tx: PaymentTransaction) -> str:
    return f"{tx.id}-{_nano(tx).get('token', '')}"


def pay_url(tx: PaymentTransaction) -> str:
    return url_for("payment_gateways.nano_pay", token=public_token(tx), _external=True)


def transaction_for_token(token: str) -> Optional[PaymentTransaction]:
    tx_id, _, secret = (token or "").partition("-")
    if not tx_id.isdigit() or not secret:
        return None
    tx = PaymentTransaction.query.get(int(tx_id))
    if not tx or tx.payment_method != "nano":
        return None
    stored = _nano(tx).get("token") or ""
    if not stored or not hmac.compare_digest(stored, secret):
        return None
    return tx


def _open_quotes(address: str, now: float):
    rows = PaymentTransaction.query.filter_by(payment_method="nano", status="pending").all()
    for tx in rows:
        nano = _nano(tx)
        if nano.get("address") == address and now < float(nano.get("expires_at") or 0) + LATE_PAYMENT_GRACE_SECONDS:
            yield tx, nano


def start_nano_checkout(invoice: Invoice, gateway: PaymentGateway, amount: Decimal, quote: dict) -> dict:
    """Store (or reuse) a quote for ``invoice`` and return the pay page URL."""
    now = time.time()
    address = quote["address"]
    amount = Decimal(amount).quantize(Decimal("0.01"))
    taken = set()
    for tx, nano in _open_quotes(address, now):
        if tx.invoice_id == invoice.id and Decimal(tx.amount) == amount and now < float(nano.get("expires_at") or 0):
            return {"success": True, "url": pay_url(tx), "gateway": gateway, "session_id": tx.transaction_id}
        try:
            taken.add(int(nano.get("amount_raw")))
        except (TypeError, ValueError):
            continue

    raw = unique_raw_amount(int(quote["base_micro_xno"]), taken)
    if raw is None:
        return {"success": False, "message": "Too many open Nano quotes for this amount; try again later."}

    secret = secrets.token_urlsafe(24)
    tx = PaymentTransaction(
        invoice_id=invoice.id,
        gateway_id=gateway.id,
        transaction_id=QUOTE_PREFIX + secret,
        amount=amount,
        currency=(invoice.currency_code or "EUR").upper(),
        status="pending",
        payment_method="nano",
        gateway_response={
            "nano": {
                "token": secret,
                "address": address,
                "amount_raw": str(raw),
                "amount_xno": raw_to_xno_str(raw),
                "rate": quote.get("rate"),
                "rate_source": quote.get("rate_source"),
                "created_at": int(now),
                "expires_at": int(now + 60 * int(quote.get("quote_minutes") or 30)),
                "success_url": quote.get("success_url"),
                "cancel_url": quote.get("cancel_url"),
            }
        },
    )
    db.session.add(tx)
    if not safe_commit("nano_create_quote", {"invoice_id": invoice.id}):
        return {"success": False, "message": "Could not start the Nano payment due to a database error."}
    return {"success": True, "url": pay_url(tx), "gateway": gateway, "session_id": tx.transaction_id}


def page_context(tx: PaymentTransaction) -> dict:
    nano = _nano(tx)
    raw = int(nano.get("amount_raw") or 0)
    return {
        "address": nano.get("address"),
        "amount_raw": raw,
        "amount_xno": nano.get("amount_xno") or raw_to_xno_str(raw),
        "uri": payment_uri(nano.get("address") or "", raw),
        "expires_at": int(nano.get("expires_at") or 0),
        "expired": time.time() >= float(nano.get("expires_at") or 0),
        "success_url": nano.get("success_url"),
        "cancel_url": nano.get("cancel_url"),
        "block_hash": nano.get("block_hash"),
    }


def _is_claimed(block_hash: str) -> bool:
    from app.models import Payment

    if PaymentTransaction.query.filter_by(transaction_id=block_hash).first():
        return True
    return Payment.query.filter_by(gateway_transaction_id=block_hash).first() is not None


def _complete(tx: PaymentTransaction, gateway: PaymentGateway) -> None:
    from app.services.checkout_service import CheckoutService

    checkout = CheckoutService()
    checkout.gateway_service.update_transaction_status(
        transaction_id=tx.transaction_id, status="completed", gateway_response=tx.gateway_response
    )
    webhook = WebhookResult(
        valid=True,
        event_type="nano.send.confirmed",
        transaction_id=tx.transaction_id,
        invoice_id=tx.invoice_id,
        amount=Decimal(tx.amount),
        currency=tx.currency,
        raw=tx.gateway_response or {},
    )
    checkout._ensure_payment_ledger(webhook, gateway)


def check_nano_transaction(tx: PaymentTransaction, force: bool = False) -> str:
    """Look for the payment of a pending quote and settle it.

    Returns "completed", "pending", "expired" (grace over, nothing found) or "error".
    """
    if tx.status == "completed":
        return "completed"
    gateway = PaymentGateway.query.get(tx.gateway_id)
    if not gateway or gateway.provider != "nano":
        return "error"

    if tx.status == "processing" and _HASH_RE.match(tx.transaction_id or ""):
        # Claimed earlier but not completed (e.g. the process stopped): finish it.
        _complete(tx, gateway)
        return "completed"
    if tx.status != "pending":
        return tx.status

    nano = _nano(tx)
    now = time.time()
    if now >= float(nano.get("expires_at") or 0) + LATE_PAYMENT_GRACE_SECONDS:
        return "expired"
    if not force and now - float(nano.get("checked_at") or 0) < CHECK_INTERVAL_SECONDS:
        return "pending"
    nano["checked_at"] = int(now)
    _set_nano(tx, nano)
    safe_commit("nano_check_mark", {"transaction": tx.id})

    provider = get_provider(gateway)
    if not isinstance(provider, NanoProvider) or provider.address != nano.get("address"):
        return "error"
    try:
        found = provider.find_payment(
            int(nano.get("amount_raw") or 0), _is_claimed, not_before=int(nano.get("created_at") or 0) - 60
        )
    except (requests.RequestException, ValueError) as exc:
        logger.warning("Nano node lookup failed for transaction %s: %s", tx.id, exc)
        return "error"
    if not found:
        return "pending"

    block_hash = found["hash"]
    nano["block_hash"] = block_hash
    nano["block_account"] = found["block"].get("block_account")
    # Claim atomically: only one checker moves the quote from pending to processing,
    # and the unique transaction_id refuses a send hash another quote already holds.
    claimed = PaymentTransaction.query.filter_by(id=tx.id, status="pending").update(
        {
            "transaction_id": block_hash,
            "status": "processing",
            "gateway_response": {**(tx.gateway_response or {}), "nano": nano},
        },
        synchronize_session=False,
    )
    if claimed != 1 or not safe_commit("nano_claim_payment", {"transaction": tx.id}):
        db.session.rollback()
        return "pending"
    db.session.refresh(tx)
    _complete(tx, gateway)
    return "completed"


def check_open_nano_payments() -> int:
    """Scheduler entry: check every open Nano quote; returns how many were settled."""
    settled = 0
    rows = PaymentTransaction.query.filter(
        PaymentTransaction.payment_method == "nano", PaymentTransaction.status.in_(("pending", "processing"))
    ).all()
    for tx in rows:
        try:
            if check_nano_transaction(tx, force=True) == "completed":
                settled += 1
        except Exception:  # one bad quote must not stop the others
            db.session.rollback()
            logger.exception("Nano payment check failed for transaction %s", tx.id)
    return settled
