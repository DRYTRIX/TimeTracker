"""Day-of-month anchoring for recurring invoice / cost next_run_date (issue #1044)."""

from datetime import date

import pytest

from app.models import RecurringInvoice, RecurringProjectCost


pytestmark = [pytest.mark.unit]


def _invoice(frequency="monthly", interval=1, next_run=None, start=None):
    next_run = next_run or date(2026, 1, 31)
    return RecurringInvoice(
        name="Test",
        project_id=1,
        client_id=1,
        frequency=frequency,
        next_run_date=next_run,
        start_date=start or next_run,
        created_by=1,
        interval=interval,
        client_name="Client",
    )


def _cost(frequency="monthly", interval=1, next_run=None, start=None):
    next_run = next_run or date(2026, 1, 31)
    return RecurringProjectCost(
        project_id=1,
        user_id=1,
        description="Hosting",
        category="other",
        amount=10,
        frequency=frequency,
        next_run_date=next_run,
        start_date=start or next_run,
        interval=interval,
    )


class TestRecurringInvoiceDayAnchor:
    def test_monthly_31st_recovers_after_february(self):
        """Issue #1044: 01-31 → 02-28 → 03-31 → 04-30 → 05-31 → 06-30 → 07-31."""
        ri = _invoice()
        expected = [
            date(2026, 2, 28),
            date(2026, 3, 31),
            date(2026, 4, 30),
            date(2026, 5, 31),
            date(2026, 6, 30),
            date(2026, 7, 31),
        ]
        day = date(2026, 1, 31)
        for want in expected:
            day = ri.calculate_next_run_date(day)
            assert day == want

    def test_monthly_30th_across_february(self):
        ri = _invoice(next_run=date(2026, 1, 30), start=date(2026, 1, 30))
        assert ri.calculate_next_run_date(date(2026, 1, 30)) == date(2026, 2, 28)
        assert ri.calculate_next_run_date(date(2026, 2, 28)) == date(2026, 3, 30)

    def test_monthly_29th_leap_year(self):
        ri = _invoice(next_run=date(2024, 1, 29), start=date(2024, 1, 29))
        assert ri.calculate_next_run_date(date(2024, 1, 29)) == date(2024, 2, 29)
        assert ri.calculate_next_run_date(date(2024, 2, 29)) == date(2024, 3, 29)

    def test_monthly_interval_two(self):
        ri = _invoice(interval=2, next_run=date(2026, 1, 31), start=date(2026, 1, 31))
        assert ri.calculate_next_run_date(date(2026, 1, 31)) == date(2026, 3, 31)
        assert ri.calculate_next_run_date(date(2026, 3, 31)) == date(2026, 5, 31)

    def test_yearly_preserves_month_and_day(self):
        ri = _invoice(frequency="yearly", next_run=date(2024, 2, 29), start=date(2024, 2, 29))
        assert ri.calculate_next_run_date(date(2024, 2, 29)) == date(2025, 2, 28)
        assert ri.calculate_next_run_date(date(2025, 2, 28)) == date(2026, 2, 28)
        assert ri.calculate_next_run_date(date(2026, 2, 28)) == date(2027, 2, 28)
        assert ri.calculate_next_run_date(date(2027, 2, 28)) == date(2028, 2, 29)

    def test_drifted_next_run_still_uses_start_day(self):
        """Already stuck on the 28th recovers the 31st once start_date is Jan 31."""
        ri = _invoice(next_run=date(2026, 7, 28), start=date(2026, 1, 31))
        assert ri.calculate_next_run_date(date(2026, 7, 28)) == date(2026, 8, 31)


class TestRecurringProjectCostDayAnchor:
    def test_monthly_31st_recovers_after_february(self):
        cost = _cost()
        day = date(2026, 1, 31)
        assert cost.calculate_next_run_date(day) == date(2026, 2, 28)
        assert cost.calculate_next_run_date(date(2026, 2, 28)) == date(2026, 3, 31)
