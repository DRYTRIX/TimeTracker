"""Budget used must include project costs, as the burn rate and the docs already do.

Worked example, budget EUR 10,000, all within the last 30 days:

    6 days x 10 h x EUR 100    6,000
    subcontractor, billable    5,000
                              ------
    budget used               11,000  -> 110%, over budget
"""

import re
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from flask import g

from app import db
from app.models import BudgetAlert, Client, Project, ProjectCost, Settings, TimeEntry
from app.services.project_health_service import ProjectHealthService

pytestmark = [pytest.mark.unit, pytest.mark.routes]

TODAY = date(2026, 6, 15)


@pytest.fixture(autouse=True)
def midday(app, time_freezer):
    time_freezer("2026-06-15 12:00:00")


@pytest.fixture
def project(app, client, admin_user):
    Settings.get_settings().currency = "EUR"
    acme = Client(name="Acme")
    db.session.add(acme)
    db.session.flush()
    project = Project(name="Site", client_id=acme.id, hourly_rate=100, budget_amount=10000)
    db.session.add(project)
    db.session.flush()
    for days in range(1, 7):
        start = datetime(2026, 6, 15, 8) - timedelta(days=days)
        db.session.add(
            TimeEntry(
                user_id=admin_user.id,
                project_id=project.id,
                start_time=start,
                end_time=start + timedelta(hours=10),
                billable=True,
            )
        )
    db.session.commit()

    g.pop("_login_user", None)
    with client.session_transaction() as sess:
        sess["_user_id"] = str(admin_user.id)
        sess["_fresh"] = True
    return project


def _cost(project, amount, currency="EUR", billable=True):
    db.session.add(
        ProjectCost(
            project_id=project.id,
            user_id=project.time_entries.first().user_id,
            description="Subcontractor",
            category="services",
            amount=amount,
            cost_date=TODAY - timedelta(days=1),
            billable=billable,
            currency_code=currency,
        )
    )
    db.session.commit()


def _get(client, url):
    response = client.get(url)
    assert response.status_code == 200
    return response


def test_status_includes_billable_costs(client, project):
    _cost(project, "5000")
    status = _get(client, f"/api/budget/status/{project.id}").get_json()
    assert status["consumed_amount"] == 11000.0
    assert status["remaining_amount"] == -1000.0
    assert status["consumed_percentage"] == 110.0
    assert status["status"] == "over_budget"
    assert status["costs_not_counted"] == {}


def test_costs_can_trigger_the_over_budget_alert(client, project):
    _cost(project, "5000")
    response = client.post(f"/api/budget/check-alerts/{project.id}")
    assert response.status_code == 200
    alert = BudgetAlert.query.filter_by(project_id=project.id).one()
    assert alert.alert_type == "over_budget"
    assert alert.consumed_amount == Decimal("11000.00")


def test_completion_estimate_uses_the_same_costs_on_both_sides(client, project):
    """Budget 20,000 - 11,000 used = 9,000; 9,000 / (11,000 / 30 per day) = 24.5 days."""
    project.budget_amount = Decimal("20000")
    _cost(project, "5000")
    estimate = _get(client, f"/api/budget/completion-estimate/{project.id}").get_json()
    assert estimate["consumed_amount"] == 11000.0
    assert estimate["remaining_budget"] == 9000.0
    assert estimate["days_remaining"] == 24


def test_project_list_shows_the_same_percentage(client, project):
    _cost(project, "5000")
    html = _get(client, "/projects").get_data(as_text=True)
    assert re.search(r">\s*110(\.0)?%\s*<", html)
    assert not re.search(r">\s*60(\.0)?%\s*<", html)


def test_non_billable_costs_are_left_out(client, project):
    _cost(project, "900", billable=False)
    status = _get(client, f"/api/budget/status/{project.id}").get_json()
    assert status["consumed_amount"] == 6000.0
    assert status["costs_not_counted"] == {}


def test_other_currencies_are_listed_and_never_added(client, project):
    _cost(project, "1000", currency="eur")
    _cost(project, "400", currency="USD")
    _cost(project, "50", currency="GBP")

    status = _get(client, f"/api/budget/status/{project.id}").get_json()
    assert status["consumed_amount"] == 7000.0
    assert status["costs_not_counted"] == {"GBP": 50.0, "USD": 400.0}

    burn = _get(client, f"/api/budget/burn-rate/{project.id}").get_json()
    assert burn["period_total"] == 7000.0

    trends = _get(client, f"/api/budget/cost-trends/{project.id}").get_json()
    assert sum(period["cost"] for period in trends["periods"]) == 7000.0

    html = _get(client, f"/budget/project/{project.id}").get_data(as_text=True)
    note = re.search(r"Project costs in other currencies are not included:(.*?)</p>", html, re.S).group(1)
    assert note.split() == ["GBP", "50.00", "+", "USD", "400.00"]


def test_page_has_no_currency_note_without_such_costs(client, project):
    _cost(project, "5000")
    html = _get(client, f"/budget/project/{project.id}").get_data(as_text=True)
    assert "Project costs in other currencies" not in html


def test_budget_currency_follows_settings(client, project):
    Settings.get_settings().currency = "USD"
    _cost(project, "400", currency="USD")
    _cost(project, "5000", currency="EUR")
    status = _get(client, f"/api/budget/status/{project.id}").get_json()
    assert status["consumed_amount"] == 6400.0
    assert status["costs_not_counted"] == {"EUR": 5000.0}


def test_project_health_does_not_count_costs_twice(app, project):
    """The health panel adds costs itself: 6,000 + 5,000, as before."""
    _cost(project, "5000")
    assert ProjectHealthService.get_health(project)["budget"]["consumed"] == 11000.0
