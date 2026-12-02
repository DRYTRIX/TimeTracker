"""Defaults a new invoice takes from the client's earlier invoices: payment terms and the due date.

Every client has its own payment period and terms, and they repeat from invoice to invoice. So a
new invoice copies them from that client's invoices, newest first:

- due date: the issue date plus as many days as the latest invoice that gives a period. Cancelled
  invoices and invoices with no due date or due on the issue date (0 days: often moved from another
  system or typed by hand) say nothing about the client's period and are passed over. None left:
  30 days;
- terms: the latest invoice's terms that is not cancelled, else the seller entity's default terms,
  else Settings.

Notes have no default: they differ on every invoice.
"""

from datetime import date, timedelta

from app import db

DEFAULT_DUE_DAYS = 30


def _invoices_by_client(client_ids):
    """{client_id: [(terms, issue_date, due_date, client_name, status), newest first]}."""
    from app.models import Invoice

    if not client_ids:
        return {}
    rows = (
        db.session.query(
            Invoice.client_id, Invoice.terms, Invoice.issue_date, Invoice.due_date, Invoice.client_name, Invoice.status
        )
        .filter(Invoice.client_id.in_(client_ids))
        .order_by(Invoice.issue_date.desc(), Invoice.id.desc())
        .all()
    )
    out = {}
    for client_id, terms, issued, due, name, status in rows:
        out.setdefault(client_id, []).append((terms, issued, due, name, status))
    return out


def _days(issued, due):
    """Days from issue to due date; None for no period (no dates, due before or on the issue date)."""
    if not issued or not due or due <= issued:
        return None
    return (due - issued).days


def client_defaults(client_ids):
    """{client_id: {"terms", "days", "client"}} for clients that have invoices.

    ``terms`` is "" when the latest invoice that is not cancelled has none; ``days`` comes from the
    latest invoice that is not cancelled and gives a period, None when no invoice does.
    """
    from app.models import Client

    invoices = _invoices_by_client(client_ids)
    names = {c.id: c.name for c in Client.query.filter(Client.id.in_(list(invoices))).all()} if invoices else {}
    out = {}
    for client_id, rows in invoices.items():
        kept = [row for row in rows if row[4] != "cancelled"]
        days = next((d for d in (_days(issued, due) for _t, issued, due, _n, _s in kept) if d is not None), None)
        out[client_id] = {
            "terms": (kept[0][0] or "").strip() if kept else "",
            "days": days,
            "client": names.get(client_id) or rows[0][3] or "",
        }
    return out


def due_days_for(client_id):
    """Days from issue to due date for a new invoice of this client."""
    days = client_defaults([client_id]).get(client_id, {}).get("days") if client_id else None
    return DEFAULT_DUE_DAYS if days is None else days


def due_date_for(client_id, issue_date=None):
    """Due date for a new invoice of this client issued on ``issue_date`` (default: today)."""
    return (issue_date or date.today()) + timedelta(days=due_days_for(client_id))


def terms_for(client_id, entity=None, settings=None):
    """Terms for a new invoice: the client's latest invoice, else the seller entity, else Settings."""
    terms = client_defaults([client_id]).get(client_id, {}).get("terms") if client_id else ""
    if terms:
        return terms
    if entity is not None and (entity.default_terms or "").strip():
        return entity.default_terms.strip()
    if settings is not None and (settings.invoice_terms or "").strip():
        return settings.invoice_terms.strip()
    return None
