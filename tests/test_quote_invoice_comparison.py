from datetime import date
from decimal import Decimal

from app import db
from app.models import Invoice, Quote
from app.routes.quotes import _quote_invoice_comparison


def test_compares_accessible_linked_invoices_without_mixing_currencies(
    app, user, admin_user, project, test_client, admin_authenticated_client
):
    quote = Quote(quote_number="Q-COMPARE", client_id=test_client.id, title="Relaunch", created_by=user.id)
    quote.status = "accepted"
    quote.currency_code = "EUR"
    quote.total_amount = Decimal("100.00")
    db.session.add(quote)
    db.session.flush()

    def add_invoice(number, value, status, *, currency="EUR", owner=user, link=True):
        invoice = Invoice(
            invoice_number=number,
            project_id=project.id,
            client_name=test_client.name,
            due_date=date(2026, 12, 20),
            created_by=owner.id,
            client_id=test_client.id,
            quote_id=quote.id if link else None,
            currency_code=currency,
            total_amount=value,
        )
        invoice.status = status
        db.session.add(invoice)

    add_invoice("INV-ISSUED", "60.10", "issued")
    add_invoice("INV-PAID", "40.00", "paid")
    add_invoice("INV-DRAFT", "30.00", "draft")
    add_invoice("INV-VOID", "40.00", "cancelled")
    add_invoice("INV-UNLINKED", "50.00", "issued", link=False)
    add_invoice("INV-OTHER-OWNER", "80.01", "sent", currency="USD", owner=admin_user)
    db.session.flush()

    visible = _quote_invoice_comparison(quote, user)
    assert [invoice.invoice_number for invoice in visible["invoices"]] == ["INV-ISSUED", "INV-PAID"]
    assert visible["gap"] == Decimal("0.10")

    everything = _quote_invoice_comparison(quote, admin_user)
    assert everything["totals"] == [("EUR", Decimal("100.10")), ("USD", Decimal("80.01"))]
    assert everything["gap"] is None

    db.session.commit()
    response = admin_authenticated_client.get(f"/quotes/{quote.id}")
    assert response.status_code == 200
    assert b"Quote to invoice comparison" in response.data
    assert b"INV-OTHER-OWNER" in response.data
    assert b"INV-DRAFT" not in response.data
    assert b"Linked invoices minus quote" not in response.data
