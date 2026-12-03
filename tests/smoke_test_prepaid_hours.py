from datetime import datetime, timedelta
from decimal import Decimal

import pytest
from factories import ClientFactory, ProjectFactory, TimeEntryFactory

from app import db


@pytest.mark.smoke
def test_prepaid_hours_summary_display(app, client, admin_user):
    user = admin_user
    """Smoke test to ensure prepaid hours summary renders on step 1 of a new invoice."""
    with client.session_transaction() as sess:
        sess["_user_id"] = str(user.id)
        sess["_fresh"] = True

    prepaid_client = ClientFactory(
        name="Smoke Prepaid", email="smoke@example.com", prepaid_hours_monthly=Decimal("50"), prepaid_reset_day=1
    )
    db.session.commit()

    project = ProjectFactory(
        name="Smoke Project", client_id=prepaid_client.id, billable=True, hourly_rate=Decimal("85.00")
    )
    db.session.commit()

    start = datetime.utcnow() - timedelta(hours=5)
    end = datetime.utcnow()
    TimeEntryFactory(user_id=user.id, project_id=project.id, start_time=start, end_time=end, billable=True)

    response = client.post(
        "/invoices/step-1/summary",
        json={
            "client_id": prepaid_client.id,
            "period": "this_month",
            "project_ids": [project.id],
            "projects_touched": "1",
        },
    )
    assert response.status_code == 200
    hours = response.get_json()["html"]["hours"]
    assert "50.00 h per month, resets on the 1st." in hours
    assert "of 50.00 left" in hours
