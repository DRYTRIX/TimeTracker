"""Regression tests for deals list status filter and pipeline closed columns (#997)."""

from datetime import timedelta

import pytest

from app import db
from app.models import Deal, Settings
from app.models.deal import local_now

pytestmark = [pytest.mark.unit, pytest.mark.routes]


@pytest.fixture
def deals_module_enabled(app):
    """Ensure the deals module is enabled for the test."""
    settings = Settings.get_settings()
    disabled = list(settings.disabled_module_ids or [])
    if "deals" in disabled:
        settings.disabled_module_ids = [m for m in disabled if m != "deals"]
        db.session.add(settings)
        db.session.commit()


@pytest.fixture
def sample_deals(app, admin_user):
    """Create open, recently closed, and older closed deals."""
    open_deal = Deal(name="Open Deal", created_by=admin_user.id, stage="prospecting", status="open")
    recent_won = Deal(name="Recent Won Deal", created_by=admin_user.id)
    recent_won.close_won()
    recent_lost = Deal(name="Recent Lost Deal", created_by=admin_user.id)
    recent_lost.close_lost(reason="Budget")
    old_won = Deal(name="Old Won Deal", created_by=admin_user.id)
    old_won.close_won()
    old_won.closed_at = local_now() - timedelta(days=45)
    old_won.actual_close_date = old_won.closed_at.date()
    db.session.add_all([open_deal, recent_won, recent_lost, old_won])
    db.session.commit()
    return {
        "open": open_deal,
        "recent_won": recent_won,
        "recent_lost": recent_lost,
        "old_won": old_won,
    }


def test_deals_list_default_shows_open_only(client, admin_user, deals_module_enabled, sample_deals):
    with client.session_transaction() as sess:
        sess["_user_id"] = str(admin_user.id)

    response = client.get("/deals")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Open Deal" in html
    assert "Recent Won Deal" not in html
    assert "Recent Lost Deal" not in html
    assert "Old Won Deal" not in html


def test_deals_list_status_all_includes_won_and_lost(client, admin_user, deals_module_enabled, sample_deals):
    with client.session_transaction() as sess:
        sess["_user_id"] = str(admin_user.id)

    response = client.get("/deals?status=all")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Open Deal" in html
    assert "Recent Won Deal" in html
    assert "Recent Lost Deal" in html
    assert "Old Won Deal" in html


def test_pipeline_shows_recent_closed_not_old(client, admin_user, deals_module_enabled, sample_deals):
    with client.session_transaction() as sess:
        sess["_user_id"] = str(admin_user.id)

    response = client.get("/deals/pipeline")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert "Open Deal" in html
    assert "Recent Won Deal" in html
    assert "Recent Lost Deal" in html
    assert "Old Won Deal" not in html
