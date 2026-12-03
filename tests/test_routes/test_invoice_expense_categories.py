"""Expense and cost categories on an invoice come from the expense categories directory."""

import pytest
from factories import ExpenseCategoryFactory

from app import db

pytestmark = [pytest.mark.unit, pytest.mark.routes, pytest.mark.invoices]


def test_draft_page_names_expense_categories_from_directory(authenticated_client, invoice, expense):
    category = ExpenseCategoryFactory(name="Travel", code="TRAVEL")
    ExpenseCategoryFactory(name="Client gifts", code="gifts")
    expense.mark_as_invoiced(invoice.id)
    db.session.commit()

    resp = authenticated_client.get(f"/invoices/{invoice.id}")
    assert resp.status_code == 200
    html = resp.get_data(as_text=True)
    # The expense's string "travel" matches the category by code, ignoring case
    assert 'data-field="category">Travel</td>' in html

    # The name comes from the directory: renamed there, renamed on the draft
    category.name = "Business travel"
    db.session.commit()
    html = authenticated_client.get(f"/invoices/{invoice.id}").get_data(as_text=True)
    assert 'data-field="category">Business travel</td>' in html


def test_draft_page_keeps_unknown_expense_category(authenticated_client, invoice, expense):
    expense.category = "marketing"
    expense.mark_as_invoiced(invoice.id)
    db.session.commit()

    resp = authenticated_client.get(f"/invoices/{invoice.id}")
    assert resp.status_code == 200
    assert 'data-field="category">Marketing</td>' in resp.get_data(as_text=True)


def test_step_one_shows_cost_category_name(authenticated_client, invoice, project, user):
    from datetime import date
    from decimal import Decimal

    from app.models import ProjectCost

    category = ExpenseCategoryFactory(name="Hosting", code="hosting")
    db.session.commit()
    cost = ProjectCost(
        project_id=project.id,
        user_id=user.id,
        description="Server rent",
        category=None,
        amount=Decimal("30.00"),
        cost_date=date.today(),
    )
    cost.set_category(category)
    db.session.add(cost)
    db.session.commit()

    resp = authenticated_client.post(
        "/invoices/step-1/summary",
        json={
            "client_id": project.client_id,
            "period": "this_month",
            "project_ids": [project.id],
            "projects_touched": "1",
        },
    )
    assert resp.status_code == 200, resp.get_data(as_text=True)[:2000]
    costs = resp.get_json()["html"]["costs"]
    assert "Server rent" in costs
    assert '<td class="p-1">Hosting</td>' in costs
