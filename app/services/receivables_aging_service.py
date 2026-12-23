"""
Receivables aging: what clients still owe, by how long it is past due.

Invoices carry their own ``currency_code``, and the app does not convert between
currencies for reports, so there is one row per client and currency and amounts
in different currencies are never added together.
"""

from datetime import date
from decimal import Decimal
from typing import Any, Dict, Iterable, Optional

from app.models import Invoice

DEFAULT_CURRENCY = "EUR"

NOT_DUE = "not_due"
BUCKETS = (NOT_DUE, "days_1_30", "days_31_60", "days_61_90", "days_over_90")

# Same selection as the overdue banner on the dashboard, without its due date limit.
OPEN_STATUSES = ("sent", "issued", "overdue")
OPEN_PAYMENT_STATUSES = ("unpaid", "partially_paid")


def bucket_for(due_date: Optional[date], as_of: date) -> str:
    """Bucket for a due date. An invoice due on ``as_of``, or without a due date, is not past due."""
    days = (as_of - due_date).days if due_date else 0
    if days <= 0:
        return NOT_DUE
    if days <= 30:
        return "days_1_30"
    if days <= 60:
        return "days_31_60"
    if days <= 90:
        return "days_61_90"
    return "days_over_90"


def _currency_of(invoice) -> str:
    return (invoice.currency_code or DEFAULT_CURRENCY).strip().upper() or DEFAULT_CURRENCY


def _add(row: Dict[str, Any], bucket: str, amount: Decimal) -> None:
    row["invoice_count"] += 1
    row[bucket] += amount
    row["total"] += amount


def _empty_row(**labels) -> Dict[str, Any]:
    return {**labels, "invoice_count": 0, **{bucket: Decimal("0") for bucket in BUCKETS}, "total": Decimal("0")}


def summarize_receivables(invoices: Iterable, as_of: date) -> Dict[str, Any]:
    """Group open balances by client and currency.

    Only invoices with a positive ``outstanding_amount`` (total plus late fees, less
    payments and credits) count. Returns ``rows``, one per client and currency, and
    ``totals``, one per currency.
    """
    rows: Dict[Any, Dict[str, Any]] = {}
    totals: Dict[str, Dict[str, Any]] = {}
    for invoice in invoices:
        amount = Decimal(str(invoice.outstanding_amount or 0))
        if amount <= 0:
            continue
        currency = _currency_of(invoice)
        bucket = bucket_for(invoice.due_date, as_of)
        key = (invoice.client_id, currency)
        if key not in rows:
            rows[key] = _empty_row(
                client_id=invoice.client_id, client_name=invoice.display_client_name, currency=currency
            )
        if currency not in totals:
            totals[currency] = _empty_row(currency=currency)
        _add(rows[key], bucket, amount)
        _add(totals[currency], bucket, amount)

    return {
        "rows": sorted(rows.values(), key=lambda r: (r["client_name"].casefold(), r["client_id"], r["currency"])),
        "totals": [totals[code] for code in sorted(totals)],
    }


def get_receivables_aging(user_id: int, is_admin: bool, as_of: date) -> Dict[str, Any]:
    """Aging of the invoices this user sees in the invoice list: all for admins, else their own."""
    from sqlalchemy.orm import joinedload

    query = Invoice.query.options(joinedload(Invoice.client)).filter(
        Invoice.status.in_(OPEN_STATUSES), Invoice.payment_status.in_(OPEN_PAYMENT_STATUSES)
    )
    if not is_admin:
        query = query.filter(Invoice.created_by == user_id)
    return summarize_receivables(query.all(), as_of)
