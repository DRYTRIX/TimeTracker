"""The organization's currencies in the quote, deal, lead, goods, inventory, mileage, per diem and bank account forms."""

import re
from datetime import date

import pytest

from app import db
from app.models import (
    BillingEntity,
    Deal,
    ExtraGood,
    Lead,
    Mileage,
    PaymentAccount,
    PerDiemRate,
    PurchaseOrder,
    Quote,
    QuoteTemplate,
    Settings,
    StockItem,
    Supplier,
)
from app.utils.invoice_currency import organization_currencies, save_organization_currencies

pytestmark = [pytest.mark.integration]

TODAY = date.today()
MODULES = ("deals", "leads", "inventory", "mileage", "per_diem", "quotes", "billing_entities")


@pytest.fixture
def web(app, admin_authenticated_client):
    """An administrator's client, with every module these forms belong to switched on."""
    settings = Settings.get_settings()
    settings.disabled_module_ids = [m for m in (settings.disabled_module_ids or []) if m not in MODULES]
    db.session.commit()
    return admin_authenticated_client


@pytest.fixture
def entity(app):
    return _add(BillingEntity(short_name="Epoch", legal_name="Epoch LLC"))


@pytest.fixture
def supplier(app, admin_user):
    return _add(Supplier(code="SUP", name="Supplier", created_by=admin_user.id))


def _add(record):
    db.session.add(record)
    db.session.commit()
    return record


def _save(*codes, default):
    settings = Settings.get_settings()
    settings.currency = default
    save_organization_currencies(codes, default)
    db.session.commit()
    return settings


def _offered(html, select):
    """([codes], selected code or None) of a currency select."""
    body = re.search(rf'<select[^>]*name="{select}".*?</select>', html, re.S).group(0)
    codes = re.findall(r'<option value="([^"]+)"', body)
    selected = re.search(r'<option value="([^"]*)" selected', body)
    return codes, selected.group(1) if selected else None


# kind: (create url, name of the select, other fields the form posts)
def _forms(project, test_client, supplier, entity):
    return {
        "good": (f"/projects/{project.id}/goods/add", "currency_code", {"name": "Licence", "unit_price": "10"}),
        "quote": (
            "/quotes/create",
            "currency_code",
            {"title": "Website", "client_id": test_client.id, "tax_rate": "0"},
        ),
        "quote template": ("/quotes/templates/create", "default_currency_code", {"name": "Standard"}),
        "deal": ("/deals/create", "currency_code", {"name": "Big one", "value": "100", "probability": "50"}),
        "lead": ("/leads/create", "currency_code", {"first_name": "Ann", "last_name": "Lee"}),
        "stock item": ("/inventory/items/new", "currency_code", {"sku": "SKU1", "name": "Cable"}),
        "supplier": ("/inventory/suppliers/new", "currency_code", {"code": "ACME", "name": "Acme"}),
        "purchase order": (
            "/inventory/purchase-orders/new",
            "currency_code",
            {"supplier_id": supplier.id, "order_date": TODAY.isoformat()},
        ),
        "mileage": (
            "/mileage/create",
            "currency_code",
            {
                "trip_date": TODAY.isoformat(),
                "purpose": "Visit",
                "start_location": "A",
                "end_location": "B",
                "distance_km": "10",
                "rate_per_km": "0.3",
            },
        ),
        "per diem rate": (
            "/per-diem/rates/create",
            "currency_code",
            {
                "country": "Georgia",
                "full_day_rate": "50",
                "half_day_rate": "25",
                "effective_from": TODAY.isoformat(),
            },
        ),
        "bank account": (f"/admin/legal-entities/{entity.id}/accounts/new", "currency", {"iban": "GE00TB01"}),
    }


MODELS = {
    "good": ExtraGood,
    "quote": Quote,
    "quote template": QuoteTemplate,
    "deal": Deal,
    "lead": Lead,
    "stock item": StockItem,
    "supplier": Supplier,
    "purchase order": PurchaseOrder,
    "mileage": Mileage,
    "per diem rate": PerDiemRate,
    "bank account": PaymentAccount,
}

EDIT_URLS = {
    "good": "/projects/{project}/goods/{id}/edit",
    "quote": "/quotes/{id}/edit",
    "deal": "/deals/{id}/edit",
    "lead": "/leads/{id}/edit",
    "stock item": "/inventory/items/{id}/edit",
    "supplier": "/inventory/suppliers/{id}/edit",
    "purchase order": "/inventory/purchase-orders/{id}/edit",
    "mileage": "/mileage/{id}/edit",
    "per diem rate": "/per-diem/rates/{id}/edit",
    "bank account": "/admin/legal-entities/{entity}/accounts/{id}",
}


def _latest(kind):
    model = MODELS[kind]
    return model.query.order_by(model.id.desc()).first()


@pytest.mark.parametrize("kind", list(MODELS))
def test_new_records_offer_the_list_and_open_with_the_default(web, project, test_client, supplier, entity, kind):
    _save("USD", "EUR", default="GEL")
    url, select, _fields = _forms(project, test_client, supplier, entity)[kind]
    assert _offered(web.get(url).get_data(as_text=True), select) == (["EUR", "GEL", "USD"], "GEL")


@pytest.mark.parametrize("kind", list(MODELS))
def test_the_chosen_currency_is_saved(web, project, test_client, supplier, entity, kind):
    _save("USD", "EUR", default="GEL")
    url, select, fields = _forms(project, test_client, supplier, entity)[kind]
    web.post(url, data={**fields, select: "USD"})
    assert getattr(_latest(kind), select) == "USD"


@pytest.mark.parametrize("kind", list(EDIT_URLS))
def test_a_record_in_a_removed_currency_keeps_it(web, project, test_client, supplier, entity, kind):
    _save("USD", "RUB", default="EUR")
    create_url, select, fields = _forms(project, test_client, supplier, entity)[kind]
    web.post(create_url, data={**fields, select: "RUB"})
    record = _latest(kind)
    assert getattr(record, select) == "RUB"
    _save("USD", default="EUR")

    url = EDIT_URLS[kind].format(id=record.id, project=project.id, entity=entity.id)
    assert _offered(web.get(url).get_data(as_text=True), select) == (["EUR", "RUB", "USD"], "RUB")
    for posted, stored in (("RUB", "RUB"), ("USD", "USD")):
        web.post(url, data={**fields, select: posted})
        db.session.refresh(record)
        assert getattr(record, select) == stored


def test_a_quote_shown_again_after_an_error_keeps_the_chosen_currency(web):
    _save("USD", "GEL", default="EUR")
    html = web.post("/quotes/create", data={"title": "", "currency_code": "USD"}).get_data(as_text=True)
    assert _offered(html, "currency_code") == (["EUR", "GEL", "USD"], "USD")


def test_before_the_first_save_currencies_of_these_records_are_offered(app, admin_user, entity):
    _add(Lead(first_name="Ann", last_name="Lee", created_by=admin_user.id, currency_code="RUB"))
    _add(Supplier(code="S", name="S", created_by=admin_user.id, currency_code="GEL"))
    _add(PaymentAccount(billing_entity_id=entity.id, currency="AMD", iban="AM1"))
    _add(QuoteTemplate(name="T", created_by=admin_user.id, default_currency_code=None))
    settings = Settings.get_settings()
    settings.currency = "EUR"
    db.session.commit()
    assert organization_currencies(settings) == ["AMD", "CHF", "EUR", "GBP", "GEL", "RUB", "USD"]
