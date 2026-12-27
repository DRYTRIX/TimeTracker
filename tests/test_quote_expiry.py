"""Tests for expiring lapsed quotes and the quote acceptance rate."""

from datetime import timedelta
from unittest.mock import MagicMock, patch

import pytest

from app import db
from app.models import Quote
from app.services.quote_service import QuoteService
from app.utils.timezone import local_now

pytestmark = [pytest.mark.unit]


@pytest.fixture
def frozen_today(time_freezer):
    """Freeze the clock at midday and return today's date in the app timezone."""
    time_freezer("2026-03-10 12:00:00")
    return local_now().date()


def _make_quote(client_id, user_id, number, status, valid_until=None):
    quote = Quote(
        quote_number=number,
        client_id=client_id,
        title=f"Quote {number}",
        created_by=user_id,
        valid_until=valid_until,
    )
    quote.status = status
    db.session.add(quote)
    db.session.commit()
    return quote


def _status(quote_id):
    db.session.expire_all()
    return db.session.get(Quote, quote_id).status


def test_lapsed_sent_quote_expires_and_notifies_once(app, user, test_client, frozen_today):
    from app.utils.scheduled_tasks import expire_lapsed_quotes

    lapsed = _make_quote(test_client.id, user.id, "Q-LAPSED", "sent", frozen_today - timedelta(days=1))

    with patch("app.utils.scheduled_tasks.send_quote_expired_notification") as notify:
        expire_lapsed_quotes()
        assert _status(lapsed.id) == "expired"
        assert notify.call_count == 1
        notified_quote, notified_user = notify.call_args.args
        assert notified_quote.id == lapsed.id
        assert notified_user.id == user.id

        # A second run finds nothing to expire and sends nothing more
        expire_lapsed_quotes()
        assert _status(lapsed.id) == "expired"
        assert notify.call_count == 1


def test_expired_notification_email_is_built_and_sent(app, user, test_client, frozen_today):
    from app.utils.scheduled_tasks import expire_lapsed_quotes

    lapsed = _make_quote(test_client.id, user.id, "Q-MAIL", "sent", frozen_today - timedelta(days=1))

    with patch("app.utils.email.send_email") as send_email:
        expire_lapsed_quotes()

    assert _status(lapsed.id) == "expired"
    assert send_email.call_count == 1
    subject, recipient, text_body, html_body = send_email.call_args.args
    assert subject == "Quote Q-MAIL has expired"
    assert recipient == user.email
    assert "Q-MAIL" in html_body


def test_quote_valid_until_today_is_not_expired(app, user, test_client, frozen_today):
    from app.utils.scheduled_tasks import expire_lapsed_quotes

    last_day = _make_quote(test_client.id, user.id, "Q-TODAY", "sent", frozen_today)
    no_date = _make_quote(test_client.id, user.id, "Q-NODATE", "sent", None)

    with patch("app.utils.scheduled_tasks.send_quote_expired_notification") as notify:
        expire_lapsed_quotes()

    assert _status(last_day.id) == "sent"
    assert _status(no_date.id) == "sent"
    notify.assert_not_called()


def test_decided_and_draft_quotes_past_date_are_untouched(app, user, test_client, frozen_today):
    from app.utils.scheduled_tasks import expire_lapsed_quotes

    past = frozen_today - timedelta(days=30)
    accepted = _make_quote(test_client.id, user.id, "Q-ACC", "accepted", past)
    rejected = _make_quote(test_client.id, user.id, "Q-REJ", "rejected", past)
    draft = _make_quote(test_client.id, user.id, "Q-DRAFT", "draft", past)

    with patch("app.utils.scheduled_tasks.send_quote_expired_notification") as notify:
        expire_lapsed_quotes()

    assert _status(accepted.id) == "accepted"
    assert _status(rejected.id) == "rejected"
    assert _status(draft.id) == "draft"
    notify.assert_not_called()


def test_expiry_task_is_scheduled(app):
    from app.utils.scheduled_tasks import register_scheduled_tasks

    scheduler = MagicMock()
    register_scheduled_tasks(scheduler, app=app)

    job_ids = [c.kwargs.get("id") for c in scheduler.add_job.call_args_list]
    assert "expire_lapsed_quotes" in job_ids


def _acceptance_rate():
    analytics = QuoteService()._calculate_analytics(user_id=None, is_admin=True)
    return analytics["acceptance_rate"]


def test_acceptance_rate_counts_decided_quotes(app, user, test_client, frozen_today):
    past = frozen_today - timedelta(days=5)
    future = frozen_today + timedelta(days=5)
    for i in range(3):
        _make_quote(test_client.id, user.id, f"Q-A{i}", "accepted", past)
    _make_quote(test_client.id, user.id, "Q-R", "rejected", past)
    _make_quote(test_client.id, user.id, "Q-E", "expired", past)
    _make_quote(test_client.id, user.id, "Q-OPEN", "sent", future)
    _make_quote(test_client.id, user.id, "Q-D", "draft", None)

    # 3 accepted out of 5 decided (3 accepted + 1 rejected + 1 expired); open and draft quotes excluded
    assert _acceptance_rate() == 60.0


def test_acceptance_rate_after_lapsed_quote_is_expired(app, user, test_client, frozen_today):
    from app.utils.scheduled_tasks import expire_lapsed_quotes

    past = frozen_today - timedelta(days=5)
    future = frozen_today + timedelta(days=5)
    for i in range(3):
        _make_quote(test_client.id, user.id, f"Q-A{i}", "accepted", past)
    _make_quote(test_client.id, user.id, "Q-R", "rejected", past)
    _make_quote(test_client.id, user.id, "Q-LAPSED", "sent", past)
    _make_quote(test_client.id, user.id, "Q-OPEN", "sent", future)

    with patch("app.utils.scheduled_tasks.send_quote_expired_notification"):
        expire_lapsed_quotes()

    assert _acceptance_rate() == 60.0


def test_acceptance_rate_without_decided_quotes_is_zero(app, user, test_client, frozen_today):
    _make_quote(test_client.id, user.id, "Q-OPEN", "sent", frozen_today + timedelta(days=5))
    _make_quote(test_client.id, user.id, "Q-D", "draft", None)

    assert _acceptance_rate() == 0
