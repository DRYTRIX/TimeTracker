"""Next run times for cron expressions: minute hour day month weekday."""

import re
from datetime import datetime, timedelta

from apscheduler.triggers.cron import CronTrigger

WEEKDAYS = ("sun", "mon", "tue", "wed", "thu", "fri", "sat", "sun")


def _named_weekdays(field: str) -> str:
    """Weekday numbers as names. Cron counts from Sunday (0 or 7), APScheduler from Monday (0)."""
    names = []
    for part in field.split(","):
        if not re.search(r"\d", part):
            names.append(part)
            continue
        match = re.fullmatch(r"(?:\*|([0-7])(?:-([0-7]))?)(?:/([1-7]))?", part)
        if not match or (match[1] and match[3] and not match[2]):
            raise ValueError(f"Invalid weekday: {part}")
        first = int(match[1] or 0)
        last = int(match[2] or match[1] or 6)
        if first > last:
            raise ValueError(f"Invalid weekday range: {part}")
        names.extend(WEEKDAYS[first : last + 1 : int(match[3] or 1)])
    return ",".join(names)


def next_cron_run(expression: str, after: datetime) -> datetime:
    """
    First time after *after* (timezone-aware) that matches the expression, in the same timezone.

    Raises ValueError if the expression is invalid or never matches.
    """
    fields = expression.split()
    if len(fields) != 5:
        raise ValueError("A cron expression has five fields")
    minute, hour, day, month, weekday = fields
    dates = [{"day": day, "day_of_week": _named_weekdays(weekday)}]
    if not day.startswith("*") and not weekday.startswith("*"):
        # Cron runs on either of the two, APScheduler only when both match
        dates = [{"day": day}, {"day_of_week": dates[0]["day_of_week"]}]

    start = after + timedelta(seconds=1)
    triggers = [CronTrigger(minute=minute, hour=hour, month=month, timezone=after.tzinfo, **d) for d in dates]
    runs = [run for run in (trigger.get_next_fire_time(None, start) for trigger in triggers) if run]
    if not runs:
        raise ValueError("The cron expression never matches")
    return min(runs)
