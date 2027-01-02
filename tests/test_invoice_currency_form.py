"""Choosing an invoice's currency in step 1.

Step 1 offers a Currency select. It opens with the currency of the client's latest invoice; for a
client without invoices the user has to choose one. A draft invoice can change its currency in step 1; a sent or paid one
cannot.
"""

import pytest

from app import db
from app.models import Settings

pytestmark = [pytest.mark.integration]


def _create_form(project, test_client, **extra):
    """Step 1 of a new invoice for the project, this month, without hours."""
    from datetime import date, timedelta

    data = {
        "client_id": test_client.id,
        "period": "this_month",
        "project_ids": [project.id],
        "projects_touched": "1",
        "hours_layout": "none",
        "due_date": (date.today() + timedelta(days=30)).strftime("%Y-%m-%d"),
        "tax_rate": "0",
    }
    data.update(extra)
    return data


def _usd_settings():
    settings = Settings.get_settings()
    settings.currency = "USD"
    db.session.commit()


def _newest_invoice():
    from app.models import Invoice

    return Invoice.query.order_by(Invoice.id.desc()).first()


def test_create_form_offers_currency_select(app, authenticated_client, project, invoice):
    _usd_settings()
    invoice.currency_code = "USD"
    db.session.commit()
    resp = authenticated_client.get(f"/invoices/new?project_id={project.id}")
    html = resp.get_data(as_text=True)
    assert resp.status_code == 200
    assert 'name="currency_code"' in html
    assert '<option value="USD" selected>' in html  # the currency of the client's last invoice


def test_create_uses_chosen_currency(app, authenticated_client, project, test_client):
    _usd_settings()
    resp = authenticated_client.post("/invoices/new", data=_create_form(project, test_client, currency_code="eur"))
    assert resp.status_code in (200, 302)
    assert _newest_invoice().currency_code == "EUR"


def test_create_defaults_to_clients_latest_invoice_currency(app, authenticated_client, project, test_client, invoice):
    _usd_settings()
    invoice.currency_code = "RUB"
    db.session.commit()
    authenticated_client.post("/invoices/new", data=_create_form(project, test_client))
    newest = _newest_invoice()
    assert newest.id != invoice.id
    assert newest.currency_code == "RUB"


@pytest.mark.parametrize("code", ["", "bad!"])
def test_create_without_a_currency_is_refused(app, authenticated_client, project, test_client, code):
    _usd_settings()
    resp = authenticated_client.post("/invoices/new", data=_create_form(project, test_client, currency_code=code))
    assert resp.status_code == 400
    assert "Choose the currency of this invoice." in resp.get_data(as_text=True)
    assert _newest_invoice() is None


def test_create_without_the_field_uses_settings_currency(app, authenticated_client, project, test_client):
    _usd_settings()
    authenticated_client.post("/invoices/new", data=_create_form(project, test_client))
    assert _newest_invoice().currency_code == "USD"


def test_edit_draft_changes_currency(app, authenticated_client, invoice):
    _usd_settings()
    resp = authenticated_client.get(f"/invoices/{invoice.id}/step-1")
    assert 'name="currency_code"' in resp.get_data(as_text=True)
    resp = authenticated_client.post(
        f"/invoices/{invoice.id}/step-1",
        data={
            "period": "this_month",
            "project_ids": [invoice.project_id],
            "hours_layout": "none",
            "due_date": invoice.due_date.strftime("%Y-%m-%d"),
            "tax_rate": "0",
            "currency_code": "GEL",
        },
    )
    assert resp.status_code == 302, resp.get_data(as_text=True)[:2000]
    db.session.refresh(invoice)
    assert invoice.currency_code == "GEL"


def test_edit_sent_invoice_keeps_currency(app, authenticated_client, invoice):
    invoice.status = "sent"
    invoice.currency_code = "EUR"
    db.session.commit()
    resp = authenticated_client.get(f"/invoices/{invoice.id}/edit")
    html = resp.get_data(as_text=True)
    assert 'id="stillEditable"' in html  # what can still change: due date, notes, terms
    assert 'name="currency_code"' not in html
    authenticated_client.post(
        f"/invoices/{invoice.id}/edit",
        data={"due_date": invoice.due_date.strftime("%Y-%m-%d"), "notes": "x", "currency_code": "USD"},
    )
    db.session.refresh(invoice)
    assert invoice.currency_code == "EUR"


def test_currency_helpers(app, invoice):
    from app.utils.invoice_currency import (
        currency_choices,
        default_currencies_by_client,
        default_currency_for_client,
        normalize_currency_code,
    )

    assert normalize_currency_code(" eur ") == "EUR"
    assert normalize_currency_code("euro") is None
    invoice.currency_code = "RUB"
    db.session.commit()
    settings = Settings.get_settings()
    assert default_currency_for_client(invoice.client_id, settings) == "RUB"
    assert default_currencies_by_client(settings)[invoice.client_id] == "RUB"
    assert "RUB" in currency_choices(settings)
