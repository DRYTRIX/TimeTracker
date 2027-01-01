"""Keeping an idle timer until a given time: times with an offset are converted to the app's timezone."""

from datetime import datetime, timedelta, timezone

import pytest

from app import db
from app.models import ApiToken, Settings, TimeEntry
from app.utils.timezone import now_in_app_timezone

pytestmark = [pytest.mark.integration]


@pytest.fixture
def running_timer(app, user, project):
    Settings.get_settings().timezone = "America/New_York"
    db.session.commit()
    start = now_in_app_timezone().replace(tzinfo=None, microsecond=0) - timedelta(hours=3)
    entry = TimeEntry(user_id=user.id, project_id=project.id, start_time=start)
    db.session.add(entry)
    db.session.commit()
    return entry


@pytest.fixture(params=["/api/timer/review", "/api/v1/timer/review"])
def review(request, authenticated_client, user):
    token, plain = ApiToken.create_token(user_id=user.id, name="t", scopes="read:time_entries,write:time_entries")
    db.session.add(token)
    db.session.commit()
    headers = {"Authorization": f"Bearer {plain}"} if "v1" in request.param else {}
    return lambda end: authenticated_client.post(
        request.param, json={"action": "keep", "end_time": end}, headers=headers
    )


@pytest.mark.parametrize("hours", [0, 9], ids=["Z", "+09:00"])
def test_end_time_with_an_offset(review, running_timer, hours):
    expected = running_timer.start_time + timedelta(hours=1)
    moment = datetime.now(timezone.utc).replace(microsecond=0) - timedelta(hours=2)
    text = moment.astimezone(timezone(timedelta(hours=hours))).isoformat()
    response = review(text if hours else text.replace("+00:00", "Z"))
    assert response.status_code == 200, response.get_json()
    db.session.refresh(running_timer)
    assert abs(running_timer.end_time - expected) < timedelta(minutes=1)


def test_end_time_without_an_offset_is_kept(review, running_timer):
    expected = running_timer.start_time + timedelta(hours=1)
    assert review(expected.isoformat()).status_code == 200
    db.session.refresh(running_timer)
    assert running_timer.end_time == expected


@pytest.mark.parametrize("end", ["tomorrow", 5])
def test_invalid_end_time_is_refused(review, running_timer, end):
    assert review(end).status_code == 400
