"""The client filter on time entry pages must include time logged on the client's projects.

Entries used below, all billable and not on an invoice:

    Acme  project "Site", rate 100   admin  5 h  ->  500
    Acme  no project, client rate 80 admin  2 h  ->  160
    Beta  project "App",  rate 100   admin  3 h  ->  300
    Acme  project "Site", rate 100   user   4 h  ->  400

Acme is 11 h / 1,060 for an admin and 4 h / 400 for the other user.
"""

import csv
import io
from datetime import datetime
from decimal import Decimal

import pytest
from flask import g

from app import db
from app.models import Client, Project, Settings, TimeEntry
from app.services import TimeTrackingService
from app.services.unpaid_hours_service import UnpaidHoursService

pytestmark = [pytest.mark.unit, pytest.mark.routes]

PERIOD = {"start_date": "2026-06-01", "end_date": "2026-06-30"}


@pytest.fixture(autouse=True)
def midday(app, time_freezer):
    time_freezer("2026-06-15 12:00:00")


def _log(user, day, hours, notes, **target):
    result = TimeTrackingService().create_manual_entry(
        user_id=user.id,
        start_time=datetime(2026, 6, day, 8),
        end_time=datetime(2026, 6, day, 8 + hours),
        notes=notes,
        billable=True,
        **target,
    )
    assert result["success"], result
    return result["entry"]


@pytest.fixture
def acme(app, user, admin_user):
    acme = Client(name="Acme", default_hourly_rate=Decimal("80"))
    beta = Client(name="Beta")
    db.session.add_all([acme, beta])
    db.session.flush()
    site = Project(name="Site", client_id=acme.id, hourly_rate=100, created_by=user.id)
    other = Project(name="App", client_id=beta.id, hourly_rate=100)
    db.session.add_all([site, other])
    db.session.commit()

    on_project = _log(admin_user, 1, 5, "acme-project", project_id=site.id)
    _log(admin_user, 2, 2, "acme-direct", client_id=acme.id)
    _log(admin_user, 3, 3, "beta-project", project_id=other.id)
    _log(user, 4, 4, "acme-colleague", project_id=site.id)
    # The reason for the filter: project time does not carry the client itself
    assert on_project.client_id is None
    return acme


def _login(client, user):
    # The app fixture keeps one app context open, where Flask-Login caches the previous user.
    g.pop("_login_user", None)
    with client.session_transaction() as sess:
        sess["_user_id"] = str(user.id)
        sess["_fresh"] = True


def _get(client, user, url, **query):
    _login(client, user)
    response = client.get(url, query_string={**PERIOD, **query})
    assert response.status_code == 200
    return response


def _unpaid(client, user, **query):
    data = _get(client, user, "/reports/unpaid-hours", format="json", **query).get_json()
    return data["summary"]["total_unpaid_hours"], data["summary"]["total_estimated_amount"], len(data["client_data"])


def _csv_notes(client, user, **query):
    text = _get(client, user, "/time-entries/export/csv", **query).get_data(as_text=True)
    return sorted(row["Notes"] for row in csv.DictReader(io.StringIO(text.lstrip("\ufeff"))))


def test_unpaid_hours_report_for_one_client(client, admin_user, acme):
    assert _unpaid(client, admin_user, client_id=acme.id) == (11.0, 1060.0, 1)


def test_unpaid_hours_report_without_client_is_unchanged(client, admin_user, acme):
    assert _unpaid(client, admin_user) == (14.0, 1360.0, 2)


def test_unpaid_hours_report_keeps_own_entries_only(client, user, acme):
    assert _unpaid(client, user, client_id=acme.id) == (4.0, 400.0, 1)


def test_time_entries_page_for_one_client(client, admin_user, acme):
    html = _get(client, admin_user, "/time-entries", client_id=acme.id).get_data(as_text=True)
    assert "acme-project" in html
    assert "acme-direct" in html
    assert "acme-colleague" in html
    assert "beta-project" not in html


def test_time_entries_page_with_the_app_locked_to_one_client(client, admin_user, acme):
    Settings.get_settings().locked_client_id = acme.id
    db.session.commit()
    g.pop("_locked_client_id", None)
    html = _get(client, admin_user, "/time-entries").get_data(as_text=True)
    assert "acme-project" in html
    assert "beta-project" not in html


def test_time_entries_csv_for_one_client(client, admin_user, user, acme):
    assert _csv_notes(client, admin_user, client_id=acme.id) == ["acme-colleague", "acme-direct", "acme-project"]
    assert _csv_notes(client, user, client_id=acme.id) == ["acme-colleague"]


def test_time_entries_pdf_for_one_client(client, admin_user, acme, monkeypatch):
    seen = []

    def fake_pdf(entries, *args, **kwargs):
        seen.extend(sorted(entry.notes for entry in entries))
        return b"%PDF-1.4"

    monkeypatch.setattr("app.utils.time_entries_pdf.build_time_entries_pdf", fake_pdf)
    _get(client, admin_user, "/time-entries/export/pdf", client_id=acme.id)
    assert seen == ["acme-colleague", "acme-direct", "acme-project"]


def test_unpaid_entries_for_report_builder(app, acme):
    entries = UnpaidHoursService().get_unpaid_time_entries(client_id=acme.id)
    assert sorted(entry.notes for entry in entries) == ["acme-colleague", "acme-direct", "acme-project"]


def test_client_without_time_matches_nothing(app, acme):
    empty = Client(name="Empty")
    db.session.add(empty)
    db.session.commit()
    assert TimeEntry.query.filter(TimeEntry.for_client(empty.id)).count() == 0
