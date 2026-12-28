"""The dates a monthly scheduled report covers with "Use previous calendar month as date range"."""

import json
from datetime import datetime, timedelta

import pytest
from factories import ClientFactory, ProjectFactory, UserFactory
from freezegun import freeze_time

from app import db
from app.models import ReportEmailSchedule, SavedReportView, TimeEntry
from app.services.scheduled_report_service import ScheduledReportService

NOVEMBER = {"start_date": "2026-11-01", "end_date": "2026-11-30"}


@pytest.fixture
def send_report(app, monkeypatch):
    """Send a schedule's report on a day at 08:00. Returns the hours in the e-mails and the saved view's config."""

    def _send(on, filters, use_last_month=True, cadence="monthly", split=False, split_in_view=False):
        user = UserFactory()
        client = ClientFactory(custom_fields={"salesman": "MM"})
        project = ProjectFactory(client_id=client.id)
        db.session.commit()
        day = datetime(2026, 11, 1, 9)
        while day < datetime(2027, 3, 2):  # 8 hours on every weekday
            if day.weekday() < 5:
                end = day + timedelta(hours=8)
                db.session.add(TimeEntry(user_id=user.id, project_id=project.id, start_time=day, end_time=end))
            day += timedelta(days=1)
        config = {"data_source": "time_entries", **({} if filters is None else {"filters": filters})}
        view = SavedReportView(
            name="Hours",
            owner_id=user.id,
            scope="private",
            config_json=json.dumps(config),
            iterative_report_generation=split_in_view,
            iterative_custom_field_name="salesman" if split_in_view else None,
        )
        db.session.add(view)
        db.session.commit()
        schedule = ReportEmailSchedule(
            saved_view_id=view.id,
            recipients="lead@example.com",
            cadence=cadence,
            next_run_at=on,
            active=True,
            created_by=user.id,
            split_by_salesman=split,
            salesman_field_name="salesman" if split else None,
            email_distribution_mode="single",
            use_last_month_dates=use_last_month,
        )
        db.session.add(schedule)
        db.session.commit()

        mails = []
        monkeypatch.setattr("app.services.scheduled_report_service.send_email", lambda **mail: mails.append(mail))
        reports = []
        monkeypatch.setattr(
            "flask.render_template", lambda _name, **values: reports.append(values["report_data"]) or "report"
        )
        with freeze_time(on):
            result = ScheduledReportService().generate_and_send_report(schedule.id)
        assert result["success"], result
        assert len(mails) == len(reports) == 1
        db.session.refresh(view)
        assert json.loads(view.config_json) == config
        return reports[0]["summary"]["total_hours"]

    with app.app_context():
        yield _send


@pytest.mark.parametrize("filters", [None, {}, NOVEMBER])
@pytest.mark.parametrize("how", [{}, {"split": True}, {"split_in_view": True}])
def test_it_covers_every_day_of_the_previous_month(send_report, filters, how):
    assert send_report(datetime(2027, 1, 1, 8), filters, **how) == 184  # 23 weekdays in December


def test_february_has_28_days(send_report):
    assert send_report(datetime(2027, 3, 1, 8), {}) == 160


@pytest.mark.parametrize("options", [{"use_last_month": False}, {"cadence": "weekly"}])
@pytest.mark.parametrize("filters,hours", [({}, 176), (NOVEMBER, 168)])
def test_other_schedules_keep_their_dates(send_report, options, filters, hours):
    assert send_report(datetime(2027, 1, 1, 8), filters, **options) == hours


def test_the_month_is_the_one_in_the_app_time_zone(send_report, monkeypatch):
    monkeypatch.setattr("app.utils.timezone.get_app_timezone", lambda: "Pacific/Auckland")
    # 20:00 UTC on 31 January is already 1 February in Auckland: 21 weekdays in January
    assert send_report(datetime(2027, 1, 31, 20), {}) == 168
