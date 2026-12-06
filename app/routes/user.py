"""User profile and settings routes"""

import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_babel import gettext as _
from flask_login import current_user, login_required

from app import db
from app.models import Activity, Settings, User
from app.utils.db import safe_commit
from app.utils.donate_hide_code import system_id_log_prefix, verify_supporter_code
from app.utils.error_handling import DEFAULT_CLIENT_ERROR, client_error_payload, client_error_response
from app.utils.license_utils import is_license_activated
from app.utils.safe_redirect import safe_redirect, safe_redirect_target
from app.utils.timezone import get_available_timezones

HEX_COLOR_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")

user_bp = Blueprint("user", __name__)


@user_bp.route("/profile")
@login_required
def profile():
    """User profile page"""
    # Get user statistics
    total_hours = current_user.total_hours
    active_timer = current_user.active_timer
    recent_entries = current_user.get_recent_entries(limit=10)

    # Get recent activities
    recent_activities = Activity.get_recent(user_id=current_user.id, limit=20)

    return render_template(
        "user/profile.html",
        user=current_user,
        total_hours=total_hours,
        active_timer=active_timer,
        recent_entries=recent_entries,
        recent_activities=recent_activities,
    )


@user_bp.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    """User settings and preferences page"""
    if request.method == "POST":
        try:
            # Notification preferences
            current_user.email_notifications = "email_notifications" in request.form
            current_user.notification_overdue_invoices = "notification_overdue_invoices" in request.form
            current_user.notification_task_assigned = "notification_task_assigned" in request.form
            current_user.notification_task_comments = "notification_task_comments" in request.form
            current_user.notification_weekly_summary = "notification_weekly_summary" in request.form
            current_user.notification_remind_to_log = "notification_remind_to_log" in request.form
            current_user.notification_missed_clock_in = "notification_missed_clock_in" in request.form
            reminder_time = request.form.get("reminder_to_log_time", "").strip()
            if reminder_time and len(reminder_time) <= 5:
                import re

                if re.match(r"^([01]?\d|2[0-3]):[0-5]\d$", reminder_time):
                    current_user.reminder_to_log_time = reminder_time
                else:
                    current_user.reminder_to_log_time = None
            else:
                current_user.reminder_to_log_time = None

            # Smart in-app notifications (separate from email remind-to-log)
            current_user.smart_notifications_enabled = "smart_notifications_enabled" in request.form
            current_user.smart_notify_no_tracking = "smart_notify_no_tracking" in request.form
            current_user.smart_notify_long_timer = "smart_notify_long_timer" in request.form
            current_user.smart_notify_daily_summary = "smart_notify_daily_summary" in request.form
            current_user.smart_notify_browser = "smart_notify_browser" in request.form
            current_user.smart_notify_break_reminder = "smart_notify_break_reminder" in request.form
            current_user.smart_notify_end_of_day = "smart_notify_end_of_day" in request.form
            current_user.smart_notify_missed_clock_in = "smart_notify_missed_clock_in" in request.form
            for form_key, attr in (
                ("smart_notify_no_tracking_after", "smart_notify_no_tracking_after"),
                ("smart_notify_summary_at", "smart_notify_summary_at"),
                ("smart_notify_end_of_day_time", "smart_notify_end_of_day_time"),
                ("smart_notify_missed_clock_in_at", "smart_notify_missed_clock_in_at"),
            ):
                raw = (request.form.get(form_key) or "").strip()
                if raw and len(raw) <= 5:
                    if re.match(r"^([01]?\d|2[0-3]):[0-5]\d$", raw):
                        setattr(current_user, attr, raw)
                    else:
                        setattr(current_user, attr, None)
                else:
                    setattr(current_user, attr, None)
            try:
                raw_interval = (request.form.get("smart_notify_break_interval_minutes") or "").strip()
                if raw_interval:
                    parsed_interval = int(raw_interval)
                    current_user.smart_notify_break_interval_minutes = max(15, min(240, parsed_interval))
            except (TypeError, ValueError):
                pass

            # Profile information
            full_name = request.form.get("full_name", "").strip()
            if full_name:
                current_user.full_name = full_name

            email = request.form.get("email", "").strip()
            if email:
                current_user.email = email

            slack_user_id = request.form.get("slack_user_id", "").strip()
            if slack_user_id:
                existing = User.query.filter(
                    User.slack_user_id == slack_user_id,
                    User.id != current_user.id,
                ).first()
                if existing:
                    flash(_("That Slack user ID is already linked to another account."), "error")
                    return redirect(url_for("user.settings"))
                current_user.slack_user_id = slack_user_id
            else:
                current_user.slack_user_id = None

            # Display preferences
            theme_preference = request.form.get("theme_preference")
            if theme_preference in ["light", "dark", None, ""]:
                current_user.theme_preference = theme_preference if theme_preference else None

            current_user.expand_time_entry_details = "expand_time_entry_details" in request.form

            # Regional settings
            timezone = request.form.get("timezone")
            if timezone is not None:
                timezone = timezone.strip()
                if timezone == "auto":
                    # Follow the device: the browser reports its IANA zone on page load
                    current_user.timezone_source = "auto"
                elif timezone == "":
                    current_user.timezone = None
                    current_user.timezone_source = "auto"
                else:
                    try:
                        # Validate timezone
                        ZoneInfo(timezone)
                        current_user.timezone = timezone
                        current_user.timezone_source = "manual"
                    except (ZoneInfoNotFoundError, KeyError):
                        flash(_("Invalid timezone selected"), "error")
                        return redirect(url_for("user.settings"))

            date_format = request.form.get("date_format")
            if date_format is not None:
                allowed_date = {"YYYY-MM-DD", "MM/DD/YYYY", "DD/MM/YYYY", "DD.MM.YYYY"}
                current_user.date_format = date_format if date_format in allowed_date else None

            time_format = request.form.get("time_format")
            if time_format is not None:
                current_user.time_format = time_format if time_format in ("12h", "24h") else None

            week_start_day = request.form.get("week_start_day", type=int)
            if week_start_day is not None and 0 <= week_start_day <= 6:
                current_user.week_start_day = week_start_day

            # Calendar default view
            calendar_default_view = request.form.get("calendar_default_view") or None
            if calendar_default_view is not None and calendar_default_view not in ("day", "week", "month"):
                calendar_default_view = None
            current_user.calendar_default_view = calendar_default_view

            # Language preference
            preferred_language = request.form.get("preferred_language")
            if preferred_language is not None:  # Allow empty string to clear preference
                current_user.preferred_language = preferred_language if preferred_language else None
                # Also update session for immediate effect
                from flask import session

                if preferred_language:
                    session["preferred_language"] = preferred_language
                    session.permanent = True
                    session.modified = True
                else:
                    session.pop("preferred_language", None)
                    session.modified = True

            # Time rounding preferences (ignored while admin enforces a global policy)
            from app.utils.time_rounding import get_global_rounding_policy

            if not get_global_rounding_policy()["enforced"]:
                current_user.time_rounding_enabled = "time_rounding_enabled" in request.form

                time_rounding_minutes = request.form.get("time_rounding_minutes", type=int)
                if time_rounding_minutes and time_rounding_minutes in [1, 5, 10, 15, 30, 60]:
                    current_user.time_rounding_minutes = time_rounding_minutes

                time_rounding_method = request.form.get("time_rounding_method")
                if time_rounding_method in ["nearest", "up", "down", "boundary"]:
                    current_user.time_rounding_method = time_rounding_method

                time_rounding_minimum = request.form.get("time_rounding_minimum_minutes", type=int)
                if time_rounding_minimum is not None and time_rounding_minimum in [0, 5, 10, 15, 30, 60]:
                    current_user.time_rounding_minimum_minutes = time_rounding_minimum

            # Pomodoro / focus defaults
            for form_key, attr, lo, hi, default in (
                ("pomodoro_length", "pomodoro_length", 5, 120, 25),
                ("pomodoro_short_break", "pomodoro_short_break", 1, 60, 5),
                ("pomodoro_long_break", "pomodoro_long_break", 5, 60, 15),
                ("pomodoro_long_break_interval", "pomodoro_long_break_interval", 2, 10, 4),
            ):
                raw = request.form.get(form_key, type=int)
                if raw is not None and lo <= raw <= hi:
                    setattr(current_user, attr, raw)
                elif raw is None and hasattr(current_user, attr):
                    pass

            # Overtime settings
            standard_hours_per_day = request.form.get("standard_hours_per_day", type=float)
            if standard_hours_per_day is not None:
                # Validate range (0.5 to 24 hours)
                if 0.5 <= standard_hours_per_day <= 24:
                    current_user.standard_hours_per_day = standard_hours_per_day
                else:
                    flash(_("Standard hours per day must be between 0.5 and 24"), "error")
                    return redirect(url_for("user.settings"))
            if hasattr(current_user, "overtime_include_weekends"):
                current_user.overtime_include_weekends = request.form.get("overtime_include_weekends") == "on"
            overtime_mode = request.form.get("overtime_calculation_mode")
            if overtime_mode in ("daily", "weekly"):
                current_user.overtime_calculation_mode = overtime_mode
            if hasattr(current_user, "standard_hours_per_week"):
                standard_hours_per_week = request.form.get("standard_hours_per_week", type=float)
                if standard_hours_per_week is not None:
                    if 1 <= standard_hours_per_week <= 168:
                        current_user.standard_hours_per_week = standard_hours_per_week
                    else:
                        flash(_("Standard hours per week must be between 1 and 168"), "error")
                        return redirect(url_for("user.settings"))
                elif getattr(current_user, "overtime_calculation_mode", "daily") == "weekly":
                    # Allow clearing to use derived default (daily * 5)
                    current_user.standard_hours_per_week = None

            # Working time limit overrides (empty = use global settings)
            if hasattr(current_user, "daily_hour_limit_override"):
                daily_override = request.form.get("daily_hour_limit_override", "").strip()
                if daily_override:
                    val = float(daily_override)
                    if 1 <= val <= 24:
                        current_user.daily_hour_limit_override = val
                    else:
                        flash(_("Daily hour limit must be between 1 and 24"), "error")
                        return redirect(url_for("user.settings"))
                else:
                    current_user.daily_hour_limit_override = None
            if hasattr(current_user, "weekly_hour_limit_override"):
                weekly_override = request.form.get("weekly_hour_limit_override", "").strip()
                if weekly_override:
                    val = float(weekly_override)
                    if 1 <= val <= 168:
                        current_user.weekly_hour_limit_override = val
                    else:
                        flash(_("Weekly hour limit must be between 1 and 168"), "error")
                        return redirect(url_for("user.settings"))
                else:
                    current_user.weekly_hour_limit_override = None

            if hasattr(current_user, "has_other_employers"):
                current_user.has_other_employers = request.form.get("has_other_employers") == "on"
                note = (request.form.get("other_employers_note") or "").strip() or None
                current_user.other_employers_note = note
                if current_user.has_other_employers and not current_user.other_employers_declared_at:
                    from app.models.time_entry import local_now

                    current_user.other_employers_declared_at = local_now()

            # Save changes
            if safe_commit(db.session):
                # Log activity
                Activity.log(
                    user_id=current_user.id,
                    action="updated",
                    entity_type="user",
                    entity_id=current_user.id,
                    entity_name=current_user.username,
                    description="Updated user settings",
                )

                flash(_("Settings saved successfully"), "success")
            else:
                flash(_("Error saving settings"), "error")

        except Exception as e:
            flash(_("Error saving settings. Please try again."), "error")
            db.session.rollback()

        return redirect(url_for("user.settings"))

    # Get all available timezones
    timezones = get_available_timezones()

    # Get available languages from config
    from flask import current_app

    languages = current_app.config.get(
        "LANGUAGES",
        {"en": "English", "nl": "Nederlands", "de": "Deutsch", "fr": "Français", "it": "Italiano", "fi": "Suomi"},
    )

    # Get time rounding options
    from app.utils.time_rounding import (
        get_available_minimum_durations,
        get_available_rounding_intervals,
        get_available_rounding_methods,
        get_global_rounding_policy,
        get_user_rounding_settings,
    )

    rounding_intervals = get_available_rounding_intervals()
    rounding_methods = get_available_rounding_methods()
    rounding_minimums = get_available_minimum_durations()
    rounding_policy = get_user_rounding_settings(current_user)
    rounding_enforced = get_global_rounding_policy()["enforced"]

    return render_template(
        "user/settings.html",
        user=current_user,
        timezones=timezones,
        languages=languages,
        rounding_intervals=rounding_intervals,
        rounding_methods=rounding_methods,
        rounding_minimums=rounding_minimums,
        rounding_policy=rounding_policy,
        rounding_enforced=rounding_enforced,
    )


@user_bp.route("/settings/license", methods=["GET", "POST"])
@login_required
def license():
    """License management: supporter key validation (sets donate_ui_hidden / supporter instance flag)."""
    settings_obj = Settings.get_settings()
    if request.method == "POST":
        if is_license_activated(settings_obj):
            flash(_("This instance is already licensed."), "info")
            return redirect(url_for("user.license"))
        code = (request.form.get("license_key") or request.form.get("code") or "").strip()
        system_id = Settings.get_system_instance_id()
        sid_prefix = system_id_log_prefix(system_id)
        valid, reason = verify_supporter_code(
            code,
            system_id,
            public_key_pem=current_app.config.get("DONATE_HIDE_PUBLIC_KEY_PEM") or "",
            secret=current_app.config.get("DONATE_HIDE_UNLOCK_SECRET") or "",
        )
        if not valid:
            current_app.logger.warning("License verify failed: %s (system_id_prefix=%s)", reason, sid_prefix)
            flash(_("Invalid code."), "error")
            return redirect(url_for("user.license"))
        settings_obj.donate_ui_hidden = True
        if safe_commit(db.session):
            current_app.logger.info("License activated (system_id_prefix=%s)", sid_prefix)
            flash(_("License activated. Thank you for supporting TimeTracker!"), "success")
        else:
            current_app.logger.warning("License verify failed: save_error (system_id_prefix=%s)", sid_prefix)
            flash(_("Error saving settings."), "error")
        return redirect(url_for("user.license"))
    return render_template(
        "user/license.html",
        is_license_activated=is_license_activated(settings_obj),
        system_instance_id=Settings.get_system_instance_id(),
    )


@user_bp.route("/settings/verify-donate-hide-code", methods=["POST"])
@login_required
def verify_donate_hide_code():
    """Verify code (Ed25519 signature or HMAC) and set ui_show_donate=False."""

    if not getattr(current_user, "ui_show_donate", True):
        return jsonify({"success": True})

    data = request.get_json() or {}
    code = (data.get("code") or "").strip()
    system_id = Settings.get_system_instance_id()
    sid_prefix = system_id_log_prefix(system_id)
    valid, reason = verify_supporter_code(
        code,
        system_id,
        public_key_pem=current_app.config.get("DONATE_HIDE_PUBLIC_KEY_PEM") or "",
        secret=current_app.config.get("DONATE_HIDE_UNLOCK_SECRET") or "",
    )
    if not valid:
        current_app.logger.warning("Donate-hide verify failed: %s (system_id_prefix=%s)", reason, sid_prefix)
        return jsonify({"error": _("Invalid code.")}), 400

    current_user.ui_show_donate = False
    if safe_commit(db.session):
        current_app.logger.info("Donate-hide activated for user (system_id_prefix=%s)", sid_prefix)
        return jsonify({"success": True})
    current_app.logger.warning("Donate-hide verify failed: save_error (system_id_prefix=%s)", sid_prefix)
    return jsonify({"error": _("Error saving settings")}), 500


@user_bp.route("/api/preferences", methods=["PATCH"])
@login_required
def update_preferences():
    """API endpoint to update user preferences (for AJAX calls)"""
    try:
        data = request.get_json()

        if "theme_preference" in data:
            theme = data["theme_preference"]
            if theme in ["light", "dark", "system", None, ""]:
                current_user.theme_preference = theme if theme and theme != "system" else None

        if "email_notifications" in data:
            current_user.email_notifications = bool(data["email_notifications"])

        if "timezone" in data:
            tz_value = data["timezone"]
            if tz_value in [None, "", "system"]:
                current_user.timezone = None
            else:
                try:
                    ZoneInfo(tz_value)
                    current_user.timezone = tz_value
                except (ZoneInfoNotFoundError, KeyError):
                    return jsonify({"error": "Invalid timezone"}), 400

        if "timezone_source" in data:
            source = data["timezone_source"]
            if source in ["auto", "manual", None, ""]:
                current_user.timezone_source = source or "auto"
            else:
                return jsonify({"error": "Invalid timezone_source: must be auto or manual"}), 400

        for key, attr in (
            ("calendar_color_events", "calendar_color_events"),
            ("calendar_color_tasks", "calendar_color_tasks"),
            ("calendar_color_time_entries", "calendar_color_time_entries"),
        ):
            if key in data:
                val = data[key]
                if val is None or val == "":
                    setattr(current_user, attr, None)
                elif isinstance(val, str) and HEX_COLOR_RE.match(val):
                    setattr(current_user, attr, val)
                else:
                    return jsonify({"error": f"Invalid {key}: must be null or hex color (#RRGGBB)"}), 400

        if "calendar_default_view" in data:
            val = data["calendar_default_view"]
            if val is None or val == "":
                current_user.calendar_default_view = None
            elif val in ("day", "week", "month"):
                current_user.calendar_default_view = val
            else:
                return jsonify({"error": "Invalid calendar_default_view: must be day, week, month, or null"}), 400

        db.session.commit()

        return jsonify({"success": True, "message": _("Preferences updated")})

    except Exception as e:
        db.session.rollback()
        return client_error_response(status=500)


@user_bp.route("/api/theme", methods=["POST"])
@login_required
def set_theme():
    """Quick API endpoint to set theme (for theme switcher)"""
    try:
        data = request.get_json()
        theme = data.get("theme")

        if theme in ["light", "dark", "system", None, ""]:
            current_user.theme_preference = None if (theme == "system" or not theme) else theme
            db.session.commit()

            return jsonify({"success": True, "theme": current_user.theme_preference or "system"})

        return jsonify({"error": "Invalid theme"}), 400

    except Exception as e:
        db.session.rollback()
        return client_error_response(status=500)


@user_bp.route("/api/language", methods=["POST"])
@login_required
def set_language():
    """Quick API endpoint to set language (for language switcher)"""
    from flask import current_app, session

    try:
        data = request.get_json()
        language = data.get("language")

        # Get available languages from config
        available_languages = current_app.config.get("LANGUAGES", {})

        if language in available_languages:
            # Update user preference
            current_user.preferred_language = language
            db.session.commit()

            # Also set in session for immediate effect
            session["preferred_language"] = language

            return jsonify({"success": True, "language": language, "message": _("Language updated successfully")})

        return jsonify({"error": _("Invalid language")}), 400

    except Exception as e:
        db.session.rollback()
        return client_error_response(status=500)


@user_bp.route("/api/timezone", methods=["POST"])
@login_required
def set_timezone_auto():
    """Report the browser-detected IANA timezone.

    Only applied when the user's timezone_source is 'auto' (the default);
    a manually pinned timezone in settings is never overwritten.
    """
    try:
        data = request.get_json(silent=True) or {}
        tz_name = (data.get("timezone") or "").strip()

        if not tz_name:
            return jsonify({"error": _("Missing timezone")}), 400

        try:
            ZoneInfo(tz_name)
        except (ZoneInfoNotFoundError, KeyError):
            return jsonify({"error": _("Invalid timezone")}), 400

        if getattr(current_user, "timezone_source", "auto") != "auto":
            return jsonify({"success": True, "timezone": current_user.timezone, "ignored": "manual"})

        changed = current_user.timezone != tz_name
        if changed:
            current_user.timezone = tz_name
            db.session.commit()

        return jsonify({"success": True, "timezone": tz_name, "changed": changed})

    except Exception as e:
        db.session.rollback()
        return client_error_response(status=500)


@user_bp.route("/set-language/<language>")
def set_language_direct(language):
    """Direct route to set language (for non-JS fallback)"""
    from flask import current_app, session

    # Get available languages from config
    available_languages = current_app.config.get("LANGUAGES", {})

    if language in available_languages:
        # Set in session for immediate effect
        session["preferred_language"] = language

        # If user is logged in, update their preference
        if current_user.is_authenticated:
            current_user.preferred_language = language
            db.session.commit()
            flash(_("Language updated to %(language)s", language=available_languages[language]), "success")

        # Redirect back to referring page or dashboard
        return safe_redirect(request.referrer, allow_absolute_same_host=True)

    flash(_("Invalid language"), "error")
    return redirect(url_for("main.dashboard"))
