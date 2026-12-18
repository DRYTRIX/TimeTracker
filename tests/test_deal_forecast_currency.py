"""Deal forecast keeps each currency separate (web page and API v1).

Hand-computed pipeline used below (value x probability = weighted):

    USD 1000 @ 50%  proposal       -> 1000 / 500
    EUR 2000 @ 25%  proposal       -> 2000 / 500
    GBP  400 @ 10%  qualification  ->  400 /  40
    no value (EUR default) @ 50%   -> no amount, still an open deal

Adding these together gives 3400 / 1040, which is not an amount in any currency.
"""

from decimal import Decimal

import pytest

from app import db
from app.models import ApiToken, Deal, Settings

pytestmark = [pytest.mark.unit, pytest.mark.routes]


@pytest.fixture
def deals_module_enabled(app):
    settings = Settings.get_settings()
    disabled = list(settings.disabled_module_ids or [])
    if "deals" in disabled:
        settings.disabled_module_ids = [m for m in disabled if m != "deals"]
        db.session.add(settings)
        db.session.commit()


def _deal(owner, name, value, currency, probability, stage):
    deal = Deal(
        name=name,
        created_by=owner.id,
        owner_id=owner.id,
        currency_code=currency,
        probability=probability,
        stage=stage,
        status="open",
    )
    # Set after construction: the constructor turns a 0 value into None.
    deal.value = Decimal(str(value)) if value is not None else None
    db.session.add(deal)
    return deal


@pytest.fixture
def mixed_pipeline(app, admin_user):
    _deal(admin_user, "US deal", 1000, "USD", 50, "proposal")
    _deal(admin_user, "EU deal", 2000, "EUR", 25, "proposal")
    _deal(admin_user, "UK deal", 400, "GBP", 10, "qualification")
    _deal(admin_user, "No amount yet", None, "EUR", 50, "prospecting")
    db.session.commit()


@pytest.fixture
def usd_pipeline(app, admin_user):
    _deal(admin_user, "US deal A", 1000, "USD", 50, "proposal")
    _deal(admin_user, "US deal B", 2000, "USD", 25, "qualification")
    db.session.commit()


@pytest.fixture
def read_token(app, admin_user):
    token, plain = ApiToken.create_token(user_id=admin_user.id, name="Forecast token", scopes="read:deals")
    db.session.add(token)
    db.session.commit()
    return plain


def _get_forecast(client, token):
    r = client.get("/api/v1/deals/forecast", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200
    return r.get_json()["forecast"]


def _login(client, user):
    with client.session_transaction() as sess:
        sess["_user_id"] = str(user.id)


def test_api_forecast_totals_per_currency(client, deals_module_enabled, mixed_pipeline, read_token):
    forecast = _get_forecast(client, read_token)

    assert forecast["open_deal_count"] == 4
    assert forecast["by_currency"] == {
        "EUR": {"count": 1, "value": 2000.0, "weighted_value": 500.0},
        "GBP": {"count": 1, "value": 400.0, "weighted_value": 40.0},
        "USD": {"count": 1, "value": 1000.0, "weighted_value": 500.0},
    }
    # No single number can stand for three currencies.
    assert forecast["currency"] is None
    assert forecast["total_open_value"] is None
    assert forecast["total_weighted_value"] is None


def test_api_forecast_stage_rows_per_currency(client, deals_module_enabled, mixed_pipeline, read_token):
    by_stage = _get_forecast(client, read_token)["by_stage"]

    proposal = by_stage["proposal"]
    assert proposal["count"] == 2
    assert proposal["by_currency"] == {
        "EUR": {"count": 1, "value": 2000.0, "weighted_value": 500.0},
        "USD": {"count": 1, "value": 1000.0, "weighted_value": 500.0},
    }
    assert proposal["value"] is None
    assert proposal["weighted_value"] is None

    assert by_stage["qualification"]["by_currency"] == {"GBP": {"count": 1, "value": 400.0, "weighted_value": 40.0}}
    # A deal without an amount is counted but does not open a currency bucket.
    assert by_stage["prospecting"]["count"] == 1
    assert by_stage["prospecting"]["by_currency"] == {}
    assert by_stage["negotiation"] == {
        "count": 0,
        "value": None,
        "weighted_value": None,
        "by_currency": {},
    }
    assert "closed_won" not in by_stage


def test_api_forecast_single_currency_keeps_totals(client, deals_module_enabled, usd_pipeline, read_token):
    """Control: with one currency the existing fields keep the same numbers."""
    forecast = _get_forecast(client, read_token)

    assert forecast["open_deal_count"] == 2
    assert forecast["total_open_value"] == 3000.0
    assert forecast["total_weighted_value"] == 1000.0
    assert forecast["by_stage"]["proposal"]["value"] == 1000.0
    assert forecast["by_stage"]["proposal"]["weighted_value"] == 500.0
    assert forecast["by_stage"]["qualification"]["value"] == 2000.0
    assert forecast["by_stage"]["qualification"]["weighted_value"] == 500.0
    assert forecast["by_stage"]["negotiation"]["value"] == 0.0


def test_api_forecast_single_currency_names_the_currency(client, deals_module_enabled, usd_pipeline, read_token):
    forecast = _get_forecast(client, read_token)

    assert forecast["currency"] == "USD"
    assert forecast["by_currency"] == {"USD": {"count": 2, "value": 3000.0, "weighted_value": 1000.0}}


def test_api_forecast_valueless_deal_does_not_make_pipeline_mixed(client, deals_module_enabled, admin_user, read_token):
    """A deal with no amount keeps the default EUR code; it must not hide a USD total."""
    _deal(admin_user, "US deal", 1000, "USD", 50, "proposal")
    _deal(admin_user, "No amount yet", None, "EUR", 50, "prospecting")
    _deal(admin_user, "Zero amount", 0, "GBP", 50, "prospecting")
    db.session.commit()

    forecast = _get_forecast(client, read_token)
    assert forecast["open_deal_count"] == 3
    assert forecast["currency"] == "USD"
    assert forecast["total_open_value"] == 1000.0
    assert forecast["total_weighted_value"] == 500.0


def test_api_forecast_currency_code_case_is_ignored(client, deals_module_enabled, admin_user, read_token):
    """The API stores currency_code as sent, so 'usd' and 'USD' are one currency."""
    _deal(admin_user, "Upper", 1000, "USD", 50, "proposal")
    _deal(admin_user, "Lower", 200, "usd", 100, "negotiation")
    db.session.commit()

    forecast = _get_forecast(client, read_token)
    assert forecast["currency"] == "USD"
    assert forecast["by_currency"] == {"USD": {"count": 2, "value": 1200.0, "weighted_value": 700.0}}
    assert forecast["total_weighted_value"] == 700.0


def test_api_forecast_empty_pipeline(client, deals_module_enabled, read_token):
    forecast = _get_forecast(client, read_token)
    assert forecast["open_deal_count"] == 0
    assert forecast["currency"] is None
    assert forecast["by_currency"] == {}
    assert forecast["total_open_value"] == 0.0
    assert forecast["total_weighted_value"] == 0.0


def test_forecast_page_shows_each_currency(client, admin_user, deals_module_enabled, mixed_pipeline):
    _login(client, admin_user)
    r = client.get("/deals/forecast")
    assert r.status_code == 200
    html = r.get_data(as_text=True)

    for amount in ("USD 1000.00", "EUR 2000.00", "GBP 400.00", "USD 500.00", "EUR 500.00", "GBP 40.00"):
        assert amount in html
    assert "3400.00" not in html
    assert "1040.00" not in html
    assert "3000.00" not in html  # USD + EUR in the proposal row


def test_forecast_page_single_currency_unchanged(client, admin_user, deals_module_enabled, usd_pipeline):
    _login(client, admin_user)
    r = client.get("/deals/forecast")
    assert r.status_code == 200
    html = r.get_data(as_text=True)

    assert "3000.00" in html
    assert "1000.00" in html
