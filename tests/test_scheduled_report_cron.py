"""When "Custom (Cron)" report schedules run."""

import json
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from factories import UserFactory
from freezegun import freeze_time

from app import db
from app.models import ReportEmailSchedule, SavedReportView, Settings
from app.services.scheduled_report_service import ScheduledReportService
from app.utils.cron import next_cron_run
from app.utils.scheduled_tasks import process_scheduled_reports

BERLIN = ZoneInfo("Europe/Berlin")
MONDAY = datetime(2026, 12, 28, 8, tzinfo=BERLIN)


def runs(expression, count=3, after=MONDAY):
    found = []
    for _ in range(count):
        after = next_cron_run(expression, after)
        assert after.tzinfo is BERLIN
        found.append(after.strftime("%a %Y-%m-%d %H:%M"))
    return found


@pytest.mark.parametrize(
    "expression,expected",
    [
        ("0 8 * * *", ["Tue 2026-12-29 08:00", "Wed 2026-12-30 08:00", "Thu 2026-12-31 08:00"]),
        ("0 8 * * 1", ["Mon 2027-01-04 08:00", "Mon 2027-01-11 08:00", "Mon 2027-01-18 08:00"]),
        ("0 8 1 1,4,7,10 *", ["Fri 2027-01-01 08:00", "Thu 2027-04-01 08:00", "Thu 2027-07-01 08:00"]),
        ("30 17 31 * *", ["Thu 2026-12-31 17:30", "Sun 2027-01-31 17:30", "Wed 2027-03-31 17:30"]),
        ("0 9,18 * * 5", ["Fri 2027-01-01 09:00", "Fri 2027-01-01 18:00", "Fri 2027-01-08 09:00"]),
    ],
)
def test_runs_at_the_times_entered(expression, expected):
    assert runs(expression) == expected


@pytest.mark.parametrize(
    "weekday,expected",
    [
        ("0", "Sun"),
        ("7", "Sun"),
        ("SUN", "Sun"),
        ("6", "Sat"),
        ("1-5", "Tue Wed Thu Fri Mon"),
        ("mon-fri", "Tue Wed Thu Fri Mon"),
        ("5-7", "Fri Sat Sun"),
        ("0-1", "Sun Mon"),
        ("1,3", "Wed Mon"),
        ("*/2", "Tue Thu Sat Sun"),
        ("1-5/2", "Wed Fri Mon"),
    ],
)
def test_weekdays_count_from_sunday(weekday, expected):
    days = expected.split()
    assert [run[:3] for run in runs(f"0 8 * * {weekday}", count=len(days) * 2)] == days * 2


def test_day_and_weekday_together_mean_either():
    assert runs("0 8 1 * 1", count=4) == [
        "Fri 2027-01-01 08:00",
        "Mon 2027-01-04 08:00",
        "Mon 2027-01-11 08:00",
        "Mon 2027-01-18 08:00",
    ]


def test_keeps_its_local_time_when_the_clocks_change():
    assert runs("0 8 * * 0", count=2, after=datetime(2027, 3, 22, 8, tzinfo=BERLIN)) == [
        "Sun 2027-03-28 08:00",
        "Sun 2027-04-04 08:00",
    ]


INVALID = ["", "0 8 * *", "0 8 * * * *", "60 8 * * *", "0 8 * * 8", "0 8 * * 5-1", "0 8 * * 5/2", "0 8 31 2 *", "daily"]


@pytest.mark.parametrize("expression", INVALID)
def test_refuses_an_invalid_expression(expression):
    with pytest.raises(ValueError):
        next_cron_run(expression, MONDAY)


@pytest.fixture
def view(app):
    with app.app_context():
        user = UserFactory()
        db.session.commit()
        view = SavedReportView(
            name="Hours", owner_id=user.id, scope="private", config_json=json.dumps({"data_source": "time_entries"})
        )
        db.session.add(view)
        db.session.commit()
        yield view


def schedule_report(view, cron, cadence="custom-cron"):
    return ScheduledReportService().create_schedule(
        saved_view_id=view.id,
        recipients="lead@example.com",
        cadence=cadence,
        created_by=view.owner_id,
        cron=cron,
    )


@pytest.fixture
def sent(monkeypatch):
    """Runs the hourly task in a period (UTC) and returns when reports were sent, in the app's timezone."""

    def _run(start, hours, timezone):
        times = []
        monkeypatch.setattr("flask.render_template", lambda *_args, **_values: "report")
        with freeze_time(start) as clock:
            monkeypatch.setattr(
                "app.services.scheduled_report_service.send_email",
                lambda **_mail: times.append(datetime.now(ZoneInfo(timezone)).strftime("%a %m-%d %H:%M")),
            )
            for _ in range(hours):
                clock.tick(timedelta(hours=1))
                process_scheduled_reports()
        return times

    return _run


@pytest.mark.parametrize("timezone", ["America/New_York", "Europe/Berlin", "Asia/Tokyo"])
@pytest.mark.parametrize(
    "cadence,cron,expected",
    [
        ("custom-cron", "0 22 * * 1", ["Mon 01-04 22:00", "Mon 01-11 22:00"]),
        ("weekly", None, ["Mon 01-04 08:00", "Mon 01-11 08:00"]),
    ],
)
def test_sent_once_at_its_time_in_the_app_timezone(view, sent, monkeypatch, timezone, cadence, cron, expected):
    settings = Settings.get_settings()
    settings.timezone = timezone
    db.session.commit()
    start = datetime(2026, 12, 29, 12)
    with freeze_time(start):
        assert schedule_report(view, cron, cadence)["success"]
    assert sent(start, 24 * 14, timezone) == expected


@pytest.mark.parametrize("cron", [None, "every monday"])
def test_a_schedule_with_an_invalid_expression_is_not_created(view, cron):
    result = schedule_report(view, cron)
    assert not result["success"]
    assert "cron" in result["message"]
    assert ReportEmailSchedule.query.count() == 0


def test_an_edit_to_an_invalid_expression_changes_nothing(view):
    schedule = schedule_report(view, "0 8 * * 1")["schedule"]
    before = schedule.next_run_at
    result = ScheduledReportService().update_schedule(
        schedule.id, view.owner_id, cron="0 8 * * 8", recipients="x@example.com"
    )
    assert not result["success"]
    db.session.expire_all()
    assert (schedule.cron, schedule.recipients, schedule.next_run_at) == ("0 8 * * 1", "lead@example.com", before)


def test_an_edit_sets_the_next_run_in_the_app_timezone(view):
    settings = Settings.get_settings()
    settings.timezone = "Asia/Tokyo"
    db.session.commit()
    schedule = schedule_report(view, "0 8 * * 1")["schedule"]
    with freeze_time("2027-01-04 14:00"):  # Monday 23:00 in Tokyo, 15:00 in Rome
        assert ScheduledReportService().update_schedule(
            schedule.id, view.owner_id, recipients="x@example.com", cron="0 22 * * 1"
        )["success"]
    assert (schedule.recipients, schedule.next_run_at) == ("x@example.com", datetime(2027, 1, 11, 22))


def test_an_invalid_expression_saved_earlier_stays_daily(view, sent):
    schedule = schedule_report(view, "0 8 * * 1")["schedule"]
    schedule.cron = "every monday"
    schedule.next_run_at = datetime(2026, 12, 29, 8)
    db.session.commit()
    settings = Settings.get_settings()
    settings.timezone = "Europe/Berlin"
    db.session.commit()
    assert sent(datetime(2026, 12, 28, 12), 72, "Europe/Berlin") == [
        "Tue 12-29 08:00",
        "Wed 12-30 08:00",
        "Thu 12-31 08:00",
    ]
