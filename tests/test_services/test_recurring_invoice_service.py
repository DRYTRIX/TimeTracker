"""
Tests for RecurringInvoiceService.
"""

from datetime import date, datetime, timezone
from unittest.mock import MagicMock

import pytest
from freezegun import freeze_time

from app import db
from app.models import Settings
from app.services.recurring_invoice_service import RecurringInvoiceService
from app.utils.timezone import now_in_app_timezone


class TestRecurringInvoiceService:
    """Tests for RecurringInvoiceService."""

    pytestmark = [pytest.mark.unit]

    def test_generate_invoice_returns_none_when_should_not_generate(self):
        """When should_generate_today() is False, generate_invoice returns None."""
        service = RecurringInvoiceService()
        recurring = MagicMock()
        recurring.should_generate_today.return_value = False

        result = service.generate_invoice(recurring)

        assert result is None
        recurring.should_generate_today.assert_called_once()


@pytest.mark.integration
def test_should_generate_today_uses_app_timezone_east_of_utc(app, recurring_invoice):
    """App-local today wins when UTC calendar day still lags (issue #965)."""
    settings = Settings.get_settings()
    settings.timezone = "Asia/Tokyo"
    db.session.commit()

    # 23:00 UTC on 23 Nov is already 08:00 on 24 Nov in Tokyo (UTC+9).
    with freeze_time(datetime(2026, 11, 23, 23, 0, 0, tzinfo=timezone.utc)):
        app_today = now_in_app_timezone().date()
        assert app_today == date(2026, 11, 24)
        assert datetime.utcnow().date() == date(2026, 11, 23)

        recurring_invoice.next_run_date = app_today
        recurring_invoice.start_date = app_today
        recurring_invoice.is_active = True
        db.session.commit()

        assert recurring_invoice.should_generate_today() is True

        invoice = RecurringInvoiceService().generate_invoice(recurring_invoice)
        assert invoice is not None
        assert invoice.issue_date == app_today
        assert invoice.id is not None


@pytest.mark.integration
def test_generate_advances_from_scheduled_date_not_issue_date(app, recurring_invoice):
    """Late run keeps cadence from next_run_date and start_date day (issue #1044)."""
    settings = Settings.get_settings()
    settings.timezone = "UTC"
    db.session.commit()

    recurring_invoice.frequency = "monthly"
    recurring_invoice.interval = 1
    recurring_invoice.next_run_date = date(2026, 1, 31)
    recurring_invoice.start_date = date(2026, 1, 31)
    recurring_invoice.is_active = True
    recurring_invoice.auto_include_time_entries = False
    db.session.commit()

    # Job runs three days late
    with freeze_time(datetime(2026, 2, 3, 12, 0, 0, tzinfo=timezone.utc)):
        invoice = RecurringInvoiceService().generate_invoice(recurring_invoice)
        assert invoice is not None
        assert invoice.issue_date == date(2026, 2, 3)
        # Next is Feb 28 (Jan 31 + 1 month, day=31), not Mar 3
        assert recurring_invoice.next_run_date == date(2026, 2, 28)
        assert recurring_invoice.start_date == date(2026, 1, 31)

    # Subsequent step restores the 31st
    assert recurring_invoice.calculate_next_run_date(date(2026, 2, 28)) == date(2026, 3, 31)


@pytest.mark.integration
def test_generate_force_advances_from_real_schedule(app, recurring_invoice):
    """Manual generate with force=True does not re-anchor from today."""
    settings = Settings.get_settings()
    settings.timezone = "UTC"
    db.session.commit()

    recurring_invoice.frequency = "monthly"
    recurring_invoice.next_run_date = date(2026, 3, 31)
    recurring_invoice.start_date = date(2026, 1, 31)
    recurring_invoice.is_active = True
    recurring_invoice.auto_include_time_entries = False
    db.session.commit()

    with freeze_time(datetime(2026, 3, 10, 12, 0, 0, tzinfo=timezone.utc)):
        # Not due yet (due Mar 31), but force generates early
        assert recurring_invoice.should_generate_today() is False
        invoice = RecurringInvoiceService().generate_invoice(recurring_invoice, force=True)
        assert invoice is not None
        assert invoice.issue_date == date(2026, 3, 10)
        assert recurring_invoice.next_run_date == date(2026, 4, 30)
