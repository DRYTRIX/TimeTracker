"""The budget page's cost trend compares whole weeks, months or days only.

Hand-computed example, 200 every working day, seen on Monday 15 June 2026.
90 days back is Tuesday 17 March, so the window cuts off its first week:

    week of 16 March   Tuesday to Friday    800   cut off by the window
    12 weeks           5 x 200            1,000   whole
    week of 15 June    Monday               200   still running

    first to last of all weeks:     800 ->   200   -75%
    first to last of whole weeks: 1,000 -> 1,000     0%
"""

import re
from datetime import date, datetime, time, timedelta
from decimal import Decimal

import pytest
from flask import g

from app import db
from app.models import Client, Project, ProjectCost, Settings, TimeEntry
from app.utils.budget_forecasting import analyze_cost_trends

pytestmark = [pytest.mark.unit, pytest.mark.routes]

MONDAY = date(2026, 6, 15)


@pytest.fixture(autouse=True)
def monday_noon(app, time_freezer):
    time_freezer("2026-06-15 12:00:00")


@pytest.fixture
def project(app, client, admin_user):
    settings = Settings.get_settings()
    settings.currency = "EUR"
    settings.timezone = "UTC"
    acme = Client(name="Acme")
    db.session.add(acme)
    db.session.flush()
    project = Project(name="Site", client_id=acme.id, hourly_rate=100, budget_amount=100000)
    db.session.add(project)
    db.session.commit()

    g.pop("_login_user", None)
    with client.session_transaction() as sess:
        sess["_user_id"] = str(admin_user.id)
        sess["_fresh"] = True
    return project


@pytest.fixture
def log_time(project, admin_user):
    """Log two hours, worth 200, on every day from first to last."""

    def _log(first, last, weekdays=5):
        for offset in range((last - first).days + 1):
            start = datetime.combine(first + timedelta(days=offset), time(8))
            if start.weekday() < weekdays:
                db.session.add(
                    TimeEntry(
                        user_id=admin_user.id,
                        project_id=project.id,
                        start_time=start,
                        end_time=start + timedelta(hours=2),
                        billable=True,
                    )
                )
        db.session.commit()

    return _log


@pytest.fixture
def add_costs(project, admin_user):
    """Add direct costs, given as {date: amount}."""

    def _add(costs):
        for day, amount in costs.items():
            db.session.add(
                ProjectCost(
                    project_id=project.id,
                    user_id=admin_user.id,
                    description="Subcontractor",
                    category="services",
                    amount=Decimal(amount),
                    cost_date=day,
                    billable=True,
                    currency_code="EUR",
                )
            )
        db.session.commit()

    return _add


def _weekly(first_monday, amounts):
    """One cost on the Wednesday of each week, starting with the week of first_monday."""
    return {first_monday + timedelta(weeks=i, days=2): amount for i, amount in enumerate(amounts)}


def _change(trends):
    return trends["trend_percentage"], trends["trend_direction"]


@pytest.mark.parametrize(
    "now, last_logged, weekdays",
    [
        # Monday: 800 in the first week, 200 so far in the last one
        ("2026-06-15 12:00:00", date(2026, 6, 15), 5),
        # Friday morning: 800 so far this week, nothing logged today yet
        ("2026-06-12 07:00:00", date(2026, 6, 11), 5),
        # Sunday morning, work on all seven days: 1,200 so far this week, 1,400 in the others
        ("2026-06-14 07:00:00", date(2026, 6, 13), 7),
        # Monday 11 January 2027: the window runs from 2026-W42 over 2026-W53 to 2027-W02
        ("2027-01-11 12:00:00", date(2027, 1, 11), 5),
    ],
    ids=["monday", "friday", "sunday", "year-end"],
)
def test_steady_spending_is_no_change(project, log_time, time_freezer, now, last_logged, weekdays):
    time_freezer(now)
    log_time(last_logged - timedelta(days=120), last_logged, weekdays)

    assert _change(analyze_cost_trends(project.id)) == (0.0, "stable")


def test_steady_spending_is_no_change_in_auckland(project, log_time, time_freezer):
    """Wednesday 17 June 08:00 in Auckland, still Tuesday in UTC. Nothing logged today yet."""
    time_freezer("2026-06-16 20:00:00")
    Settings.get_settings().timezone = "Pacific/Auckland"
    db.session.commit()
    log_time(date(2026, 3, 1), date(2026, 6, 16))

    assert _change(analyze_cost_trends(project.id)) == (0.0, "stable")


def test_direction_ignores_the_running_week(project, log_time):
    """30 days: 1,000 in each of four weeks, then 200 on Monday. That is not a decrease."""
    log_time(date(2026, 5, 1), MONDAY)

    assert _change(analyze_cost_trends(project.id, days=30)) == (0.0, "stable")


def test_cut_off_and_running_week_are_still_listed(project, log_time):
    log_time(date(2026, 3, 1), MONDAY)

    trends = analyze_cost_trends(project.id)

    assert [p["cost"] for p in trends["periods"]] == [800.0] + [1000.0] * 12 + [200.0]
    assert (trends["periods"][0]["period"], trends["periods"][-1]["period"]) == ("2026-W12", "2026-W25")
    assert trends["period_count"] == 14
    assert trends["average_cost_per_period"] == 928.57  # 13,000 / 14, over all listed weeks


@pytest.mark.parametrize(
    "amounts, expected",
    [
        ([1000] * 6 + [500] * 6, (-50.0, "decreasing")),
        ([1000] * 6 + [1500] * 6, (50.0, "increasing")),
    ],
    ids=["fall", "rise"],
)
def test_real_change_still_shows(project, add_costs, amounts, expected):
    """Twelve whole weeks from 23 March, with a small cut-off and a small running week."""
    add_costs(_weekly(date(2026, 3, 23), amounts))
    add_costs({date(2026, 3, 18): 100, MONDAY: 100})

    assert _change(analyze_cost_trends(project.id)) == expected


def test_first_week_counts_when_the_window_starts_on_its_monday(project, add_costs, time_freezer):
    """Seen on Sunday 14 June, 90 days back is Monday 16 March: that week is whole."""
    time_freezer("2026-06-14 12:00:00")
    add_costs(_weekly(date(2026, 3, 16), [500] + [1000] * 12))

    assert analyze_cost_trends(project.id)["trend_percentage"] == 100.0


def test_last_week_of_the_year_counts_once_it_is_over(project, add_costs, time_freezer):
    """On Tuesday 5 January 2027 the last whole week is 2026-W53, 28 December to 3 January."""
    time_freezer("2027-01-05 12:00:00")
    add_costs(_weekly(date(2026, 11, 30), [1000, 1000, 1000, 1000]))
    add_costs({date(2027, 1, 2): 500, date(2027, 1, 4): 1000})

    trends = analyze_cost_trends(project.id)

    assert [p["period"] for p in trends["periods"][-2:]] == ["2026-W53", "2027-W01"]
    assert trends["trend_percentage"] == -50.0


def test_months_compare_whole_months(project, add_costs):
    """17 March to 15 June: only April and May are whole."""
    add_costs({date(2026, 3, 20): 600, date(2026, 4, 30): 1000, date(2026, 5, 1): 1500, date(2026, 6, 1): 300})

    trends = analyze_cost_trends(project.id, granularity="month")

    assert _change(trends) == (50.0, "increasing")
    assert [p["cost"] for p in trends["periods"]] == [600.0, 1000.0, 1500.0, 300.0]


def test_days_leave_out_today_and_days_without_costs(project, log_time, add_costs):
    """Monday noon, 50 so far today. The weekend has no costs and is not a fall to zero."""
    log_time(date(2026, 3, 1), date(2026, 6, 12))
    add_costs({MONDAY: 50})

    trends = analyze_cost_trends(project.id, days=30, granularity="day")

    assert _change(trends) == (0.0, "stable")
    assert trends["periods"][-2:] == [{"period": "2026-06-12", "cost": 200.0}, {"period": "2026-06-15", "cost": 50.0}]


def test_weeks_without_costs_are_left_out(project, add_costs):
    """Two weeks of holiday in between are neither listed nor counted as 0."""
    add_costs(_weekly(date(2026, 5, 4), [1000, 1000]))
    add_costs(_weekly(date(2026, 6, 1), [1000, 1000]))

    trends = analyze_cost_trends(project.id)

    assert _change(trends) == (0.0, "stable")
    assert [p["period"] for p in trends["periods"]] == ["2026-W19", "2026-W20", "2026-W23", "2026-W24"]


def test_fewer_than_two_whole_weeks_give_no_figure(project, add_costs):
    add_costs({date(2026, 6, 10): 1000, MONDAY: 200})

    trends = analyze_cost_trends(project.id)

    assert _change(trends) == (None, "insufficient_data")
    assert [p["cost"] for p in trends["periods"]] == [1000.0, 200.0]


def test_no_figure_when_the_first_whole_week_costs_nothing(project, log_time, add_costs):
    """Time at a rate of 0 is listed as a week of 0; nothing can be a percentage of that."""
    project.hourly_rate = 0
    log_time(date(2026, 6, 1), date(2026, 6, 5))
    add_costs({date(2026, 6, 10): 1000})

    assert _change(analyze_cost_trends(project.id)) == (None, "increasing")


@pytest.mark.parametrize(
    "timezone, now, expected",
    [
        # Monday 08:00 in Auckland, still Sunday in UTC: last week is over
        ("Pacific/Auckland", "2026-06-14 20:00:00", -50.0),
        # Sunday 22:00 in New York, already Monday in UTC: the week is still running
        ("America/New_York", "2026-06-15 02:00:00", 0.0),
    ],
)
def test_week_ends_in_the_time_zone_from_settings(project, add_costs, time_freezer, timezone, now, expected):
    time_freezer(now)
    Settings.get_settings().timezone = timezone
    db.session.commit()
    add_costs(_weekly(date(2026, 5, 18), [1000, 1000, 1000, 500]))

    assert analyze_cost_trends(project.id)["trend_percentage"] == expected


def _page_change(client, project):
    response = client.get(f"/budget/project/{project.id}")
    assert response.status_code == 200
    return re.search(r"Change:\s*([^<]*?)\s*</span>", response.get_data(as_text=True)).group(1)


def test_page_and_api_with_steady_spending(client, project, log_time):
    log_time(date(2026, 3, 1), MONDAY)

    assert _page_change(client, project) == "0.0%"
    assert client.get(f"/api/budget/cost-trends/{project.id}").get_json()["trend_percentage"] == 0.0


def test_page_and_api_without_a_figure(client, project, add_costs):
    add_costs({date(2026, 6, 10): 1000, MONDAY: 200})

    assert _page_change(client, project) == "N/A"
    assert client.get(f"/api/budget/cost-trends/{project.id}").get_json()["trend_percentage"] is None
