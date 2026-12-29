"""Nano (XNO) payment provider.

Nano has no hosted checkout and no webhook. The customer pays an exact amount from any
Nano wallet to the gateway's own account, and TimeTracker confirms it by asking a Nano
node. The gateway never holds a key and never sends funds: it only reads the ledger.

Flow:
  * ``create_checkout_session`` turns the invoice amount into an XNO quote (XNO invoices
    as-is, EUR/USD at Kraken's last trade price). ``CheckoutService`` stores the quote
    on a pending ``PaymentTransaction`` with a unique amount and shows a pay page.
  * ``find_payment`` looks for a confirmed send of exactly that amount to the account,
    in ``receivable`` (not yet pocketed) and ``account_history`` (already pocketed), and
    always returns the *send* block hash, so one payment can be claimed only once.
"""

import logging
from decimal import Decimal, InvalidOperation
from typing import Callable, Dict, Optional

import requests

from app.payments.base import CheckoutResult, PaymentProvider, WebhookResult
from app.utils.nano_currency import RAW_PER_MICRO_XNO, micro_xno_ceil, normalize_account

logger = logging.getLogger(__name__)

DEFAULT_NODE_URL = "https://rainstorm.city/api"
DEFAULT_QUOTE_MINUTES = 30
KRAKEN_PAIRS = {"EUR": "NANOEUR", "USD": "NANOUSD"}
SUPPORTED_CURRENCIES = ("XNO", "EUR", "USD")
_HEADERS = {"User-Agent": "TimeTracker-Nano/1.0", "Content-Type": "application/json"}


class NanoProvider(PaymentProvider):
    provider_name = "nano"

    # --- configuration -------------------------------------------------
    @property
    def address(self) -> Optional[str]:
        return normalize_account(self.config.get("address"))

    @property
    def node_url(self) -> str:
        return (self.config.get("node_url") or "").strip() or DEFAULT_NODE_URL

    @property
    def quote_minutes(self) -> int:
        try:
            minutes = int(self.config.get("quote_minutes") or DEFAULT_QUOTE_MINUTES)
        except (TypeError, ValueError):
            minutes = DEFAULT_QUOTE_MINUTES
        return max(5, min(minutes, 24 * 60))

    # --- pricing -------------------------------------------------------
    def xno_rate(self, currency: str) -> Optional[Decimal]:
        """Price of 1 XNO in ``currency`` (Kraken last trade), or None if unavailable."""
        pair = KRAKEN_PAIRS.get(currency.upper())
        if not pair:
            return None
        try:
            resp = requests.get(
                "https://api.kraken.com/0/public/Ticker", params={"pair": pair}, headers=_HEADERS, timeout=15
            )
            data = resp.json()
            if data.get("error"):
                return None
            ticker = next(iter((data.get("result") or {}).values()))
            rate = Decimal(str(ticker["c"][0]))
        except (requests.RequestException, ValueError, KeyError, IndexError, StopIteration, InvalidOperation):
            logger.warning("Nano rate lookup failed for %s", pair, exc_info=True)
            return None
        return rate if rate > 0 else None

    def quote_micro_xno(self, amount: Decimal, currency: str):
        """Return ``(micro_xno, rate)`` for an invoice amount, or ``(None, message)``."""
        currency = (currency or "").upper()
        if currency not in SUPPORTED_CURRENCIES:
            return None, f"Nano payments support invoices in {', '.join(SUPPORTED_CURRENCIES)}, not {currency}."
        if currency == "XNO":
            return micro_xno_ceil(Decimal(amount)), Decimal(1)
        rate = self.xno_rate(currency)
        if rate is None:
            return None, "The XNO exchange rate is unavailable right now. Please try again in a moment."
        return micro_xno_ceil(Decimal(amount) / rate), rate

    # --- PaymentProvider interface --------------------------------------
    def create_checkout_session(
        self,
        invoice_id: int,
        amount: Decimal,
        currency: str,
        success_url: str,
        cancel_url: str,
        description: Optional[str] = None,
    ) -> CheckoutResult:
        if not self.address:
            return CheckoutResult(success=False, message="Nano account address not configured or invalid")
        micro, rate_or_message = self.quote_micro_xno(Decimal(amount), currency)
        if micro is None:
            return CheckoutResult(success=False, message=rate_or_message)
        if micro <= 0:
            return CheckoutResult(success=False, message="Amount too small for a Nano payment")
        return CheckoutResult(
            success=True,
            url=None,  # CheckoutService stores the quote and builds the pay page URL
            raw={
                "address": self.address,
                "base_micro_xno": micro,
                "rate": str(rate_or_message),
                "rate_source": "XNO" if currency.upper() == "XNO" else f"kraken:{KRAKEN_PAIRS[currency.upper()]}",
                "quote_minutes": self.quote_minutes,
                "success_url": success_url,
                "cancel_url": cancel_url,
            },
        )

    def verify_webhook(self, payload: bytes, headers: Dict[str, str]) -> WebhookResult:
        return WebhookResult(valid=False, message="Nano payments are confirmed from the node, not by webhook")

    # --- ledger lookup -------------------------------------------------
    def _rpc(self, body: dict) -> dict:
        resp = requests.post(self.node_url, json=body, headers=_HEADERS, timeout=20)
        data = resp.json()
        if not isinstance(data, dict):
            raise ValueError("unexpected node response")
        return data

    def _verified_send(self, block_hash: str, raw_amount: int, not_before: int = 0) -> Optional[dict]:
        """Return block_info when ``block_hash`` is a confirmed send of ``raw_amount`` to our account.

        ``not_before`` (unix seconds) rejects a send the node saw before the quote existed, so an
        old unclaimed payment of the same amount is never credited to a new invoice.
        """
        info = self._rpc({"action": "block_info", "json_block": "true", "hash": block_hash})
        contents = info.get("contents") or {}
        if str(info.get("confirmed")) != "true" or info.get("subtype") != "send":
            return None
        if normalize_account(contents.get("link_as_account")) != self.address:
            return None
        if str(info.get("amount")) != str(raw_amount):
            return None
        try:
            seen_at = int(info.get("local_timestamp") or 0)
        except (TypeError, ValueError):
            seen_at = 0
        if not_before and seen_at and seen_at < not_before:
            return None
        return info

    def find_payment(self, raw_amount: int, is_claimed: Callable[[str], bool], not_before: int = 0) -> Optional[dict]:
        """Find an unclaimed, confirmed send of exactly ``raw_amount`` raw to our account.

        Returns ``{"hash": <send block hash>, "block": <block_info>}`` or None.
        Raises ``requests.RequestException`` / ``ValueError`` when the node cannot be read.
        """
        address = self.address
        if not address:
            return None
        candidates = []
        receivable = self._rpc(
            {"action": "receivable", "account": address, "count": "200", "threshold": str(raw_amount), "source": "true"}
        )
        blocks = receivable.get("blocks") or {}
        if isinstance(blocks, dict):
            for block_hash, entry in blocks.items():
                amount = entry.get("amount") if isinstance(entry, dict) else entry
                if str(amount) == str(raw_amount):
                    candidates.append(block_hash)
        history = self._rpc({"action": "account_history", "account": address, "count": "200", "raw": "true"})
        for entry in history.get("history") or []:
            if entry.get("subtype") in ("receive", "open") and str(entry.get("amount")) == str(raw_amount):
                candidates.append(entry.get("link"))  # the send block this receive pocketed
        seen = set()
        for block_hash in candidates:
            block_hash = (block_hash or "").upper()
            if len(block_hash) != 64 or block_hash in seen or is_claimed(block_hash):
                continue
            seen.add(block_hash)
            info = self._verified_send(block_hash, raw_amount, not_before)
            if info is not None:
                return {"hash": block_hash, "block": info}
        return None


def unique_raw_amount(base_micro_xno: int, taken_raw: set, max_offset: int = 999) -> Optional[int]:
    """Smallest ``base + n`` micro-XNO (n = 0..max_offset) whose raw amount is not already quoted."""
    for offset in range(max_offset + 1):
        raw = (base_micro_xno + offset) * RAW_PER_MICRO_XNO
        if raw not in taken_raw:
            return raw
    return None
