"""
Initial setup routes for TimeTracker

Handles first-time setup and telemetry opt-in.
"""

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_babel import _

from app import db, log_event
from app.models import Settings
from app.utils.db import safe_commit
from app.utils.installation import get_installation_config
from app.utils.module_registry import ModulePreset, ModuleRegistry
from app.utils.timezone import get_available_timezones

setup_bp = Blueprint("setup", __name__)

ALLOWED_DATE_FORMATS = ("YYYY-MM-DD", "MM/DD/YYYY", "DD/MM/YYYY", "DD.MM.YYYY")
ROUNDING_MINUTES_MIN, ROUNDING_MINUTES_MAX = 1, 60
IDLE_TIMEOUT_MIN, IDLE_TIMEOUT_MAX = 1, 480


@setup_bp.route("/setup", methods=["GET", "POST"])
def initial_setup():
    """Initial setup page for first-time users (guided wizard)."""
    from flask import current_app

    # Public demos never use the first-run wizard
    if current_app.config.get("DEMO_MODE"):
        return redirect(url_for("auth.login"))

    installation_config = get_installation_config()

    # If setup is already complete, redirect to dashboard
    if installation_config.is_setup_complete():
        return redirect(url_for("main.dashboard"))

    if request.method == "POST":
        # Validation (use defaults when not provided for backwards compatibility)
        timezone = (request.form.get("timezone") or "").strip()
        if not timezone:
            timezone = "UTC"
        try:
            from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

            ZoneInfo(timezone)
        except (ZoneInfoNotFoundError, KeyError):
            flash(_("Invalid timezone: %(timezone)s", timezone=timezone or "(empty)"), "error")
            return _render_setup(Settings.get_settings(), get_available_timezones())

        date_fmt = request.form.get("date_format", "YYYY-MM-DD")
        if date_fmt not in ALLOWED_DATE_FORMATS:
            date_fmt = "YYYY-MM-DD"
        time_fmt = request.form.get("time_format", "24h")
        if time_fmt not in ("24h", "12h"):
            time_fmt = "24h"
        currency = (request.form.get("currency") or "").strip() or "EUR"

        try:
            rounding = int(request.form.get("rounding_minutes", 1))
            rounding = max(ROUNDING_MINUTES_MIN, min(ROUNDING_MINUTES_MAX, rounding))
        except (TypeError, ValueError):
            rounding = 1
        try:
            idle_timeout = int(request.form.get("idle_timeout_minutes", 30))
            idle_timeout = max(IDLE_TIMEOUT_MIN, min(IDLE_TIMEOUT_MAX, idle_timeout))
        except (TypeError, ValueError):
            idle_timeout = 30

        telemetry_enabled = request.form.get("telemetry_enabled") == "on"
        settings = Settings.get_settings()

        # Region & time
        settings.timezone = timezone
        settings.date_format = date_fmt
        settings.time_format = time_fmt
        settings.currency = currency

        # Company
        settings.company_name = request.form.get("company_name", "").strip() or getattr(
            settings, "company_name", "Your Company Name"
        )
        settings.company_address = request.form.get("company_address", "").strip() or getattr(
            settings, "company_address", "Your Company Address"
        )
        settings.company_email = request.form.get("company_email", "").strip() or getattr(
            settings, "company_email", "info@yourcompany.com"
        )
        settings.company_phone = (request.form.get("company_phone") or "").strip() or getattr(
            settings, "company_phone", ""
        )
        settings.company_website = (request.form.get("company_website") or "").strip() or getattr(
            settings, "company_website", ""
        )

        # Module preset: switch off whole areas the user says they will not use.
        # Only applied on first run; Admin -> Modules remains the way to change it later.
        preset = (request.form.get("module_preset") or ModulePreset.EVERYTHING.value).strip()
        if hasattr(settings, "disabled_module_ids"):
            settings.disabled_module_ids = ModuleRegistry.get_disabled_ids_for_preset(preset)

        # System
        settings.allow_self_register = request.form.get("allow_self_register") == "on"
        settings.rounding_minutes = rounding
        rounding_method = request.form.get("rounding_method", "nearest")
        if rounding_method in ("nearest", "up", "down", "boundary"):
            settings.rounding_method = rounding_method
        try:
            rounding_minimum = int(request.form.get("rounding_minimum_minutes", 0))
        except (TypeError, ValueError):
            rounding_minimum = 0
        if rounding_minimum in (0, 5, 10, 15, 30, 60):
            settings.rounding_minimum_minutes = rounding_minimum
        settings.rounding_enforce_global = request.form.get("rounding_enforce_global") == "on"
        # DB partial unique index always enforces one active timer per user
        settings.single_active_timer = True
        settings.idle_timeout_minutes = idle_timeout

        # Google Calendar OAuth
        google_client_id = request.form.get("google_calendar_client_id", "").strip()
        google_client_secret = request.form.get("google_calendar_client_secret", "").strip()
        if google_client_id:
            settings.google_calendar_client_id = google_client_id
        if google_client_secret:
            settings.set_secret("google_calendar_client_secret", google_client_secret)

        if settings not in db.session:
            db.session.add(settings)
        if not safe_commit("setup_wizard"):
            flash(_("Could not save settings. Please check server logs."), "error")
            return _render_setup(settings, get_available_timezones())

        installation_config.mark_setup_complete(telemetry_enabled=telemetry_enabled)

        log_event(
            "setup.completed",
            telemetry_enabled=telemetry_enabled,
            oauth_configured=bool(google_client_id),
        )

        if telemetry_enabled:
            try:
                from app.utils.telemetry import send_census_on_opt_in

                send_census_on_opt_in()
            except Exception:
                pass
            flash(_("Setup complete! Thank you for helping us improve TimeTracker."), "success")
        else:
            flash(
                _("Setup complete! Anonymous usage statistics are off. You can enable them later under Admin."),
                "success",
            )
        if google_client_id:
            flash(_("Google Calendar OAuth credentials have been configured."), "success")

        return redirect(url_for("main.dashboard"))

    return _render_setup(Settings.get_settings(), get_available_timezones())


def _module_preset_choices():
    """
    Presets offered by the wizard, with the module count each one enables.

    Counts are derived from ModuleRegistry so they stay accurate as modules are added.
    """
    total = len(ModuleRegistry.get_all())
    choices = [
        (
            ModulePreset.SOLO.value,
            _("Focus mode (just me)"),
            _(
                "Timer-first: track time, Focus/Pomodoro sessions, weekly goals, "
                "projects, clients, and invoices. Hides CRM, inventory, and team tools."
            ),
        ),
        (
            ModulePreset.TEAM.value,
            _("A team or agency"),
            _("Adds planning, collaboration and approvals: calendar, Kanban, Gantt, chat and quotes."),
        ),
        (
            ModulePreset.COMPLIANCE.value,
            _("We have compliance or audit needs"),
            _("Adds approval chains, scheduled and custom reports, mileage, per diem and workflows."),
        ),
        (
            ModulePreset.EVERYTHING.value,
            _("Show me everything"),
            _("Enable every module, including CRM, inventory and kiosk. You can switch things off later."),
        ),
    ]
    return [
        {
            "value": value,
            "label": label,
            "description": description,
            "enabled_count": total - len(ModuleRegistry.get_disabled_ids_for_preset(value)),
            "total_count": total,
        }
        for value, label, description in choices
    ]


def _render_setup(settings, timezones):
    """Render the setup template with settings and timezones."""
    from app.utils.time_rounding import get_available_minimum_durations, get_available_rounding_methods

    return render_template(
        "setup/initial_setup.html",
        settings=settings,
        timezones=timezones,
        module_presets=_module_preset_choices(),
        default_module_preset=ModulePreset.SOLO.value,
        rounding_methods=get_available_rounding_methods(),
        rounding_minimums=get_available_minimum_durations(),
    )
