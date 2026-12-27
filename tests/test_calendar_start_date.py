"""The calendar page opens on the date the server sends, in every time zone."""

import json
import os
import subprocess
from pathlib import Path

import pytest

CALENDAR_JS = Path(__file__).resolve().parent.parent / "app" / "static" / "calendar.js"

SCRIPT = """
const fs = require('fs');
globalThis.window = { calendarData: { newEventUrl: '/calendar/event/new' }, location: {} };
globalThis.document = { getElementById: () => null, addEventListener: () => {} };
const source = fs.readFileSync(process.argv[1], 'utf8');
const Calendar = new Function(source + '; return Calendar;')();
Calendar.prototype.init = () => {};

const calendar = new Calendar({ viewType: 'month', currentDate: '2026-12-01' });
const month = calendar.getDateRange();

// Click on December 5 in the month view.
let click;
const cell = { dataset: { date: '2026-12-05' }, addEventListener: (type, handler) => { click = handler; } };
calendar.container = { querySelectorAll: (selector) => (selector === '.month-cell' ? [cell] : []) };
calendar.renderMonthView();
click({ target: { classList: { contains: (name) => name === 'month-cell' } } });

console.log(JSON.stringify([
  calendar.formatLocalDate(calendar.currentDate),
  calendar.formatLocalDate(month.start),
  window.location.href,
]));
"""


@pytest.mark.parametrize("tz", ["America/New_York", "UTC", "Asia/Tokyo"])
def test_calendar_uses_the_dates_as_local_days(tz):
    result = subprocess.run(
        ["node", "-e", SCRIPT, str(CALENDAR_JS)],
        env={**os.environ, "TZ": tz},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == ["2026-12-01", "2026-12-01", "/calendar/event/new?date=2026-12-05"]
