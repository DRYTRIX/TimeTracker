"""The organization's currencies: one list in System Settings, offered by the invoice, expense and cost forms."""

import json
import re
from datetime import date
from decimal import Decimal

import pytest

from app import db
from app.models import Currency, Expense, Invoice, ProjectCost, RecurringProjectCost, Settings
from app.utils.invoice_currency import (
    known_currencies,
    organization_currencies,
    save_organization_currencies,
    suggested_invoice_currency,
)

pytestmark = [pytest.mark.integration]


def _save(*codes, default):
    settings = Settings.get_settings()
    settings.currency = default
    save_organization_currencies(codes, default)
    db.session.commit()
    return settings


def _offered(html, select="currency_code"):
    """([codes], selected code or None) of a currency select."""
    body = re.search(rf'<select[^>]*name="{select}".*?</select>', html, re.S).group(0)
    codes = [c for c in re.findall(r'<option value="([^"]*)"', body) if c]
    selected = re.search(r'<option value="([^"]*)" selected', body)
    return codes, selected.group(1) if selected else None


def _expense(user, currency, **extra):
    expense = Expense(
        user_id=user.id,
        title="Taxi",
        category="travel",
        amount=Decimal("21600"),
        expense_date=date.today(),
        currency_code=currency,
        **extra,
    )
    db.session.add(expense)
    db.session.commit()
    return expense


def _cost(project, user, currency):
    cost = ProjectCost(
        project_id=project.id,
        user_id=user.id,
        description="Hosting",
        category="services",
        amount=Decimal("10"),
        cost_date=date.today(),
        currency_code=currency,
    )
    db.session.add(cost)
    db.session.commit()
    return cost


# The list


def test_before_the_first_save_nothing_in_use_is_missing(app, invoice, user, project):
    invoice.currency_code = "GEL"
    _expense(user, "RUB")
    _cost(project, user, "PLN")
    settings = Settings.get_settings()
    settings.currency = "AMD"
    db.session.commit()
    assert organization_currencies(settings) == ["AMD", "CHF", "EUR", "GBP", "GEL", "PLN", "RUB", "USD"]


def test_a_saved_list_is_the_only_source(app, invoice):
    invoice.currency_code = "RUB"
    db.session.commit()
    settings = _save("USD", "GEL", default="EUR")
    assert organization_currencies(settings) == ["EUR", "GEL", "USD"]
    gel = db.session.get(Currency, "GEL")
    assert (gel.name, gel.decimal_places) == ("Georgian Lari", 2)


def test_a_removed_currency_keeps_its_row(app):
    _save("USD", "GEL", default="EUR")
    settings = _save("USD", default="EUR")
    assert organization_currencies(settings) == ["EUR", "USD"]
    assert db.session.get(Currency, "GEL").is_active is False
    assert organization_currencies(_save("USD", "GEL", default="EUR")) == ["EUR", "GEL", "USD"]


def test_known_currencies_are_the_current_ones(app):
    codes = known_currencies()
    assert {"EUR", "USD", "GEL", "RUB", "AMD", "KZT", "XNO"} <= set(codes)
    assert not {"DEM", "SUR", "XAU"} & set(codes)


# System Settings


def test_settings_page_shows_the_list(app, admin_authenticated_client):
    _save("USD", "GEL", default="EUR")
    html = admin_authenticated_client.get("/admin/settings").get_data(as_text=True)
    assert "Currencies we work with" in html
    shown = html.split('id="currencyRowTemplate"')[0]
    assert re.findall(r'name="currencies" value="(\w+)"', shown) == ["EUR", "GEL", "USD"]
    assert 'name="currency" id="currency" value="EUR"' in html
    assert "Georgian Lari" in html


def test_settings_page_saves_the_list_and_the_default(app, admin_authenticated_client):
    _save("USD", "EUR", default="EUR")
    resp = admin_authenticated_client.post("/admin/settings", data={"currency": "GEL", "currencies": ["GEL", "USD"]})
    assert resp.status_code == 302
    settings = Settings.get_settings()
    assert settings.currency == "GEL"
    assert organization_currencies(settings) == ["GEL", "USD"]


def test_settings_post_without_the_list_leaves_it(app, admin_authenticated_client):
    _save("USD", "GEL", default="EUR")
    admin_authenticated_client.post("/admin/settings", data={"currency": "not a code"})
    settings = Settings.get_settings()
    assert settings.currency == "EUR"
    assert organization_currencies(settings) == ["EUR", "GEL", "USD"]


# Expenses and costs


@pytest.mark.parametrize("path", ["/expenses/create", "/projects/{0}/costs/add", "/projects/{0}/costs/recurring/add"])
def test_new_records_offer_the_list_and_open_with_the_default(app, admin_authenticated_client, project, path):
    _save("USD", "EUR", default="GEL")
    html = admin_authenticated_client.get(path.format(project.id)).get_data(as_text=True)
    assert _offered(html) == (["EUR", "GEL", "USD"], "GEL")


def test_an_expense_in_a_removed_currency_keeps_it(app, admin_authenticated_client, admin_user):
    _save("USD", default="EUR")
    expense = _expense(admin_user, "RUB")
    html = admin_authenticated_client.get(f"/expenses/{expense.id}/edit").get_data(as_text=True)
    assert _offered(html) == (["EUR", "RUB", "USD"], "RUB")
    data = {
        "title": "Taxi to the airport",
        "category": "travel",
        "amount": "21600",
        "expense_date": date.today().isoformat(),
    }
    for posted in ({"currency_code": "RUB"}, {}):
        admin_authenticated_client.post(f"/expenses/{expense.id}/edit", data={**data, **posted})
        db.session.refresh(expense)
        assert (expense.title, expense.currency_code) == ("Taxi to the airport", "RUB")


def test_a_cost_in_a_removed_currency_keeps_it(app, admin_authenticated_client, admin_user, project):
    _save("USD", default="EUR")
    cost = _cost(project, admin_user, "RUB")
    html = admin_authenticated_client.get(f"/projects/{project.id}/costs/{cost.id}/edit").get_data(as_text=True)
    assert _offered(html) == (["EUR", "RUB", "USD"], "RUB")


def test_a_recurring_cost_in_a_removed_currency_keeps_it(app, admin_authenticated_client, admin_user, project):
    _save("USD", default="EUR")
    recurring = RecurringProjectCost(
        project_id=project.id,
        user_id=admin_user.id,
        description="Hosting",
        category="services",
        amount=Decimal("10"),
        frequency="monthly",
        next_run_date=date.today(),
        currency_code="RUB",
    )
    db.session.add(recurring)
    db.session.commit()
    url = f"/projects/{project.id}/costs/recurring/{recurring.id}/edit"
    assert _offered(admin_authenticated_client.get(url).get_data(as_text=True)) == (["EUR", "RUB", "USD"], "RUB")


# The first invoice of a client


def _step_one(client, test_client):
    html = client.get(f"/invoices/new?client_id={test_client.id}").get_data(as_text=True)
    data = re.search(r'<script type="application/json" id="stepOneData"[^>]*>(.*?)</script>', html, re.S).group(1)
    return html, json.loads(data)


def test_first_invoice_has_no_currency_filled_in(app, admin_authenticated_client, project, test_client):
    _save("USD", "GEL", default="EUR")
    html, data = _step_one(admin_authenticated_client, test_client)
    assert _offered(html) == (["EUR", "GEL", "USD"], None)
    assert data["organizationCurrencies"] == ["EUR", "GEL", "USD"]
    assert data["currencies"] == {}


def test_first_invoice_with_one_currency_in_the_list(app, admin_authenticated_client, project, test_client):
    _save(default="GEL")
    html, _data = _step_one(admin_authenticated_client, test_client)
    assert _offered(html) == (["GEL"], "GEL")


def test_invoice_suggestion_follows_the_last_invoice_while_it_is_listed(app, invoice):
    invoice.currency_code = "USD"
    db.session.commit()
    settings = _save("USD", "GEL", default="EUR")
    assert suggested_invoice_currency(invoice.client_id, settings) == "USD"
    settings = _save("GEL", default="EUR")
    assert suggested_invoice_currency(invoice.client_id, settings) is None


def test_a_draft_in_a_removed_currency_keeps_it(app, admin_authenticated_client, invoice):
    invoice.currency_code = "RUB"
    db.session.commit()
    _save("USD", default="EUR")
    html = admin_authenticated_client.get(f"/invoices/{invoice.id}/step-1").get_data(as_text=True)
    assert _offered(html) == (["EUR", "RUB", "USD"], "RUB")
