"""The local payout reviewer is off by default and limited to admins and approved weekly periods."""

import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest

from app import db
from app.models.timesheet_period import TimesheetPeriod, TimesheetPeriodStatus

WEEK = "/workforce?start_date=2026-03-02&end_date=2026-03-08"


@pytest.mark.skipif(shutil.which("node") is None, reason="Payroll CSV checks require Node.js")
def test_payroll_csv_review():
    script = Path(__file__).with_name("usdc-payroll.test.cjs")
    subprocess.run(["node", "--test", str(script)], check=True, timeout=30)


def test_reviewer_is_opt_in_and_requires_exact_week(app, admin_authenticated_client, user, monkeypatch):
    client = admin_authenticated_client
    monkeypatch.setitem(app.config, "ENABLE_USDC_PAYROLL_EXPORT", False)
    response = client.get(WEEK)
    assert response.status_code == 200
    assert b'id="usdc-payroll"' not in response.data
    assert b"bitpont.com" not in response.data

    monkeypatch.setitem(app.config, "ENABLE_USDC_PAYROLL_EXPORT", True)
    monday = date(2026, 3, 2)
    period = TimesheetPeriod(
        user_id=user.id,
        period_start=monday,
        period_end=monday + timedelta(days=6),
        period_type="weekly",
        status=TimesheetPeriodStatus.SUBMITTED,
    )
    db.session.add(period)
    db.session.commit()
    assert b"usdc-payroll.js" not in client.get(WEEK).data
    period.status = TimesheetPeriodStatus.APPROVED
    db.session.commit()

    page = client.get(WEEK).get_data(as_text=True)
    assert "usdc-payroll.js" in page
    assert "https://www.bitpont.com/treasury/base/bulk-payments/" in page
    assert 'href="https://www.bitpont.com/swap/base/eth/usdc/#swap-workspace"' in page
    assert 'href="https://www.bitpont.com/bridge/ethereum/usdc/base/usdc/#bridgeTicket"' in page
    assert "data-fund hidden" in page
    assert "data-pay hidden" in page
    assert "usdc-payroll.js" not in client.get(WEEK.replace("03-08", "03-07")).get_data(as_text=True)

    user.is_active = False
    db.session.commit()
    assert b"usdc-payroll.js" not in client.get(WEEK).data


def test_reviewer_hidden_from_non_admin(app, authenticated_client, monkeypatch):
    monkeypatch.setitem(app.config, "ENABLE_USDC_PAYROLL_EXPORT", True)
    response = authenticated_client.get(WEEK)
    assert response.status_code == 200
    assert b'id="usdc-payroll"' not in response.data
    assert b"usdc-payroll.js" not in response.data
    assert b"bitpont.com" not in response.data
