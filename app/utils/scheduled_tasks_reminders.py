"""Email reminder jobs extracted from scheduled_tasks (remind-to-log, missed clock-in)."""

import logging
from datetime import datetime, timedelta

from flask import current_app

from app import db
from app.models import TimeEntry, User
from app.utils.email import send_missed_clock_in_email, send_remind_to_log_email

logger = logging.getLogger(__name__)


def process_remind_to_log():
    """Send end-of-day reminder to log time to users who have it enabled and have not logged (or logged very little) today.

    Runs every hour; for each user with notification_remind_to_log and reminder_to_log_time set,
    if current time in user's timezone matches the reminder hour and they have < 0.5h logged today (user's local day), send email.
    """
    from datetime import time as dt_time
    from datetime import timezone as tz_utc

    from app.utils.timezone import get_timezone_for_user, now_in_user_timezone

    try:
        users = User.query.filter(
            User.is_active == True,
            User.email_notifications == True,
            User.notification_remind_to_log == True,
            User.reminder_to_log_time.isnot(None),
            User.reminder_to_log_time != "",
        ).all()
        if not users:
            return 0
        sent = 0
        for user in users:
            try:
                if not user.email:
                    continue
                user_now = now_in_user_timezone(user)
                reminder_time = (user.reminder_to_log_time or "").strip()
                if not reminder_time or ":" not in reminder_time:
                    continue
                parts = reminder_time.split(":", 1)
                try:
                    reminder_hour = int(parts[0])
                    reminder_min = int(parts[1]) if len(parts) > 1 else 0
                except (ValueError, IndexError):
                    continue
                if not (user_now.hour == reminder_hour and user_now.minute < 30):
                    continue
                user_tz = get_timezone_for_user(user)
                user_today = user_now.date()
                start_local = datetime.combine(user_today, dt_time.min).replace(tzinfo=user_tz)
                end_local = start_local + timedelta(days=1)
                start_utc = start_local.astimezone(tz_utc)
                end_utc = end_local.astimezone(tz_utc)
                from sqlalchemy import func

                total_seconds = (
                    db.session.query(func.coalesce(func.sum(TimeEntry.duration_seconds), 0))
                    .filter(
                        TimeEntry.user_id == user.id,
                        TimeEntry.start_time >= start_utc,
                        TimeEntry.start_time < end_utc,
                        TimeEntry.end_time.isnot(None),
                    )
                    .scalar()
                    or 0
                )
                today_hours = total_seconds / 3600.0
                if today_hours >= 0.5:
                    continue
                send_remind_to_log_email(user)
                sent += 1
                logger.info("Sent remind-to-log email to %s", user.username)
            except Exception as e:
                logger.error("Failed to process remind-to-log for user %s: %s", getattr(user, "username", user.id), e)
        return sent
    except Exception as e:
        logger.error("Error in process_remind_to_log: %s", e)
        return 0


def process_missed_clock_in():
    """Email users who enabled missed clock-in reminders and have not started workday today."""
    from app.models import Settings
    from app.services.notification_service import (
        _in_time_slot_after,
        has_workday_started_today,
        is_expected_work_day,
        parse_hhmm,
    )
    from app.utils.module_registry import ModuleRegistry
    from app.utils.timezone import now_in_user_timezone

    try:
        if not ModuleRegistry.is_enabled("workday", Settings.get_settings()):
            return 0
        users = User.query.filter(
            User.is_active == True,
            User.email_notifications == True,
            User.notification_missed_clock_in == True,
        ).all()
        if not users:
            return 0
        slot_minutes = int(current_app.config.get("SMART_NOTIFY_SCHEDULER_SLOT_MINUTES") or 30)
        default_at = (current_app.config.get("SMART_NOTIFY_MISSED_CLOCK_IN_AT") or "09:30").strip()
        sent = 0
        for user in users:
            try:
                if not user.email:
                    continue
                user_now = now_in_user_timezone(user)
                reminder_t = parse_hhmm(getattr(user, "smart_notify_missed_clock_in_at", None)) or parse_hhmm(
                    default_at
                )
                if not reminder_t:
                    reminder_t = (9, 30)
                if not _in_time_slot_after(user_now, reminder_t[0], reminder_t[1], slot_minutes):
                    continue
                today = user_now.date()
                if not is_expected_work_day(user.id, today):
                    continue
                if has_workday_started_today(user.id, today):
                    continue
                send_missed_clock_in_email(user)
                sent += 1
                logger.info("Sent missed clock-in email to %s", user.username)
            except Exception as e:
                logger.error(
                    "Failed to process missed-clock-in for user %s: %s",
                    getattr(user, "username", user.id),
                    e,
                )
        return sent
    except Exception as e:
        logger.error("Error in process_missed_clock_in: %s", e)
        return 0
