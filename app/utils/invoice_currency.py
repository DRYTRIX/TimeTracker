"""Currencies the organization works with, and the currency choice of forms in the web UI.

An administrator keeps one list of currencies in System Settings, and the forms offer only those. New
records open with the default currency (Settings.currency). An invoice opens with the currency of the
client's latest invoice; without one the user picks it, so nobody is billed in a currency by accident.
"""

import re
from decimal import Decimal

from app import db

_CODE = re.compile(r"^[A-Z]{3}$")
_COMMON = ("EUR", "USD", "GBP", "CHF")
_EXTRA_NAMES = {"XNO": "Nano"}  # not an ISO 4217 currency, so Babel does not know it


def normalize_currency_code(value):
    """Return an ISO-4217-looking code (3 letters, upper case) or None."""
    code = (value or "").strip().upper()
    return code if _CODE.match(code) else None


def same_currency(first, second):
    """Whether two stored codes name one currency. A record without a code counts as the same one."""
    first, second = ((code or "").strip().upper() for code in (first, second))
    return not first or not second or first == second


def billed_rows(invoice, name):
    """``items`` or ``expenses`` the invoice's PDF and CSV print: on a draft without those in another currency.

    ``invoice`` may be a stand-in with plain lists (a template preview).
    """
    billed = getattr(type(invoice), f"billed_{name}", None)
    if billed is not None:
        return billed(invoice)
    rows = getattr(invoice, name, None)
    return list(rows.all() if hasattr(rows, "all") else rows or [])


def settings_currency(settings):
    return normalize_currency_code(getattr(settings, "currency", None)) or "USD"


def organization_currencies(settings):
    """Codes the organization works with (Admin → System Settings), sorted; every currency select offers these.

    The list is the active Currency rows plus the default currency. While no row is active the list was never
    saved: then it is the common currencies plus the ones invoices, expenses and project costs already use.
    """
    from app.models import Currency, Expense, Invoice, ProjectCost, RecurringProjectCost

    codes = {code for (code,) in db.session.query(Currency.code).filter(Currency.is_active.is_(True)).all()}
    if not codes:
        codes.update(_COMMON)
        for model in (Invoice, Expense, ProjectCost, RecurringProjectCost):
            codes.update(code for (code,) in db.session.query(model.currency_code).distinct().all())
    codes.add(settings_currency(settings))
    return sorted({normalize_currency_code(code) for code in codes} - {None})


def currency_choices(settings, extra=()):
    """Codes for a currency select: the organization's currencies and ``extra``.

    ``extra``: the currency of the record being edited. It is offered as stored, so that saving the form
    does not change it, also when it is no longer in the list.
    """
    return sorted({*organization_currencies(settings), *(code for code in extra if code)})


def currency_form_context(record=None):
    """Template context of a form with a currency select: the codes to offer and the selected one."""
    from app.models import Settings

    settings = Settings.get_settings()
    current = getattr(record, "currency_code", None)
    return {
        "currency_choices": currency_choices(settings, extra=(current,)),
        "current_currency": current or settings_currency(settings),
    }


def posted_currency(form, record=None):
    """``currency_code`` of a posted form; without a valid one the record's own, else the default currency."""
    from app.models import Settings

    current = getattr(record, "currency_code", None)
    posted = (form.get("currency_code") or "").strip()
    if current and posted == current:
        return current
    return normalize_currency_code(posted) or current or settings_currency(Settings.get_settings())


def currency_name(code, locale=None):
    """Name of a currency in the page's language (``locale``: in another one); the code when it has none."""
    from babel.numbers import get_currency_name
    from flask_babel import get_locale

    if code in _EXTRA_NAMES:
        return _EXTRA_NAMES[code]
    return get_currency_name(code, locale=locale or get_locale() or "en")


def known_currencies():
    """Codes an administrator can add: every currency in use somewhere today, and XNO for the Nano gateway."""
    from babel.core import get_global

    periods = (period for periods in get_global("territory_currencies").values() for period in periods)
    return sorted({code for code, _start, end, tender in periods if end is None and tender} | set(_EXTRA_NAMES))


def save_organization_currencies(codes, default):
    """Make ``codes`` and the default currency the organization's list. Does not commit.

    A currency that leaves the list keeps its row (exchange rates refer to it) and becomes inactive.
    """
    from babel.numbers import get_currency_precision, get_currency_symbol

    from app.models import Currency

    wanted = {normalize_currency_code(code) for code in (*codes, default)} - {None}
    rows = {row.code: row for row in Currency.query.all()}
    for code, row in rows.items():
        row.is_active = code in wanted
    for code in sorted(wanted - set(rows)):
        symbol = get_currency_symbol(code, locale="en")
        db.session.add(
            Currency(
                code=code,
                name=currency_name(code, locale="en")[:64],
                symbol=symbol if symbol != code else None,
                decimal_places=get_currency_precision(code),
                is_active=True,
            )
        )


def default_currency_for_client(client_id, settings):
    """Currency of the client's latest invoice, else the global setting."""
    from app.models import Invoice

    if client_id:
        row = (
            db.session.query(Invoice.currency_code)
            .filter(Invoice.client_id == client_id, Invoice.currency_code.isnot(None))
            .order_by(Invoice.issue_date.desc(), Invoice.id.desc())
            .first()
        )
        if row and normalize_currency_code(row[0]):
            return row[0]
    return settings_currency(settings)


def suggested_invoice_currency(client_id, settings, by_client=None):
    """Currency step 1 fills in for a new invoice, or None when the user has to choose.

    The client's latest invoice decides, as long as its currency is still in the organization's list. With
    one currency in the list there is nothing to choose. ``by_client``: ``default_currencies_by_client``.
    """
    codes = organization_currencies(settings)
    if len(codes) == 1:
        return codes[0]
    by_client = default_currencies_by_client(settings) if by_client is None else by_client
    latest = by_client.get(client_id)
    return latest if latest in codes else None


def default_currencies_by_client(settings):
    """{client_id: currency of that client's latest invoice} (latest by issue date, then id)."""
    from app.models import Invoice

    rows = (
        db.session.query(Invoice.client_id, Invoice.currency_code)
        .filter(Invoice.client_id.isnot(None), Invoice.currency_code.isnot(None))
        .order_by(Invoice.issue_date.asc(), Invoice.id.asc())
        .all()
    )
    out = {}
    for cid, code in rows:  # later rows win
        if normalize_currency_code(code):
            out[cid] = code
    return out


def sum_by_currency(invoices, amounts, currency_of=lambda invoice: invoice.currency_code):
    """Add up invoice amounts per currency; amounts in different currencies are never added together.

    ``amounts``: ``{name: function(invoice) -> amount}``. Returns ``{code: {name: Decimal}}`` sorted by
    code. Next to other currencies, one whose amounts are all zero (a draft with no lines yet) is left out.
    ``currency_of``: how to read the code of a record that is not an invoice, e.g. a payment.
    """
    totals = {}
    for invoice in invoices:
        code = (currency_of(invoice) or "EUR").strip().upper() or "EUR"
        row = totals.setdefault(code, {name: Decimal("0") for name in amounts})
        for name, amount_of in amounts.items():
            amount = amount_of(invoice)
            row[name] += Decimal(str(0 if amount is None else amount))
    if len(totals) > 1:
        totals = {code: row for code, row in totals.items() if any(row.values())}
    return {code: totals[code] for code in sorted(totals)}


def single_currency_totals(by_currency, names):
    """The amounts of ``sum_by_currency`` as single numbers: 0 with no amounts, None with several currencies."""
    if len(by_currency) > 1:
        return {name: None for name in names}
    row = next(iter(by_currency.values()), {})
    return {name: row.get(name, Decimal("0")) for name in names}
