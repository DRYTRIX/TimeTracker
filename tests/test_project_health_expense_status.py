"""Project health: a rejected expense does not use up the budget.

Worked example, budget 10,000:

    6 days x 10 h x 100    6,000  ->  60 %, healthy
    expense                5,000
                          ------
    together              11,000  -> 110 %, critical

Once the expense is rejected, 6,000 (60 %) is left.
"""

import re
from datetime import date, datetime, timedelta

import pytest

from app import db
from app.models import Expense, Project, TimeEntry

pytestmark = [pytest.mark.unit, pytest.mark.routes]


@pytest.fixture
def website(test_client, user):
    project = _project(test_client, user, "Website")
    for day in range(6):
        start = datetime(2026, 3, 2 + day, 8, 0)
        db.session.add(
            TimeEntry(
                user_id=user.id,
                project_id=project.id,
                start_time=start,
                end_time=start + timedelta(hours=10),
                billable=True,
            )
        )
    db.session.commit()
    return project


def _project(client, owner, name):
    project = Project(name=name, client_id=client.id, hourly_rate=100, budget_amount=10000, created_by=owner.id)
    project.status = "active"
    db.session.add(project)
    db.session.commit()
    return project


def _expense(project, amount, status="pending", **kwargs):
    expense = Expense(
        user_id=project.created_by,
        project_id=project.id,
        title="Trade fair stand",
        category="services",
        amount=amount,
        expense_date=date(2026, 3, 10),
        status=status,
        **kwargs,
    )
    db.session.add(expense)
    db.session.commit()
    return expense


def _page(client, project_id):
    """Budget burn and status as the health page shows them."""
    response = client.get(f"/projects/{project_id}/health")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    burn = re.search(r"Budget burn</h3>\s*<p[^>]*>([^<]*)</p>", html).group(1)
    return burn, re.findall(r">(Healthy|At risk|Critical)</span>", html)


def _api(client, project_id):
    response = client.get(f"/api/v1/projects/{project_id}/health")
    assert response.status_code == 200
    health = response.get_json()["health"]
    return health["budget"]["consumed"], health["budget"]["burn_percent"], health["status"]


def test_rejecting_an_expense_frees_the_budget_on_the_page(admin_authenticated_client, website):
    client, project_id = admin_authenticated_client, website.id
    expense_id = _expense(website, 5000).id
    assert _page(client, project_id) == ("110.0%", ["Critical"])

    client.post(f"/expenses/{expense_id}/reject", data={"rejection_reason": "Not agreed"})

    db.session.expire_all()
    assert db.session.get(Expense, expense_id).status == "rejected"
    assert _page(client, project_id) == ("60.0%", ["Healthy"])


def test_rejected_expense_does_not_reach_the_warning_threshold(admin_authenticated_client, website):
    """6,000 + 2,500 would be 85 %, over the default threshold of 80 %."""
    _expense(website, 2500, "rejected")

    assert _page(admin_authenticated_client, website.id) == ("60.0%", ["Healthy"])


@pytest.mark.parametrize(
    "status, expected",
    [
        ("pending", (11000.0, 110.0, "red")),
        ("approved", (11000.0, 110.0, "red")),
        ("reimbursed", (11000.0, 110.0, "red")),
        ("rejected", (6000.0, 60.0, "green")),
    ],
)
def test_only_rejected_expenses_are_left_out(client_with_token, website, status, expected):
    _expense(website, 5000, status)

    assert _api(client_with_token, website.id) == expected


def test_mixed_expenses_with_tax(client_with_token, website, test_client, user):
    """6,000 + (1,000 + 190) + 500 + 250 = 7,940; the rejected 5,950 and the other project's 700 are left out."""
    _expense(website, 1000, "pending", tax_amount=190)
    _expense(website, 500, "approved", billable=True)
    _expense(website, 250, "reimbursed")
    _expense(website, 5000, "rejected", tax_amount=950, billable=True)
    _expense(_project(test_client, user, "Shop"), 700, "approved")

    assert _api(client_with_token, website.id) == (7940.0, 79.4, "green")
