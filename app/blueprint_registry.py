"""
Centralized blueprint registration for the Flask app.
Extracted from app/__init__.py to reduce bootstrap module size and clarify structure.
"""

from __future__ import annotations

from datetime import datetime, timezone


def _is_dev_fail_fast(app):
    """Re-raise optional blueprint failures only in local development (not testing/production)."""
    return bool(app.debug or app.config.get("FLASK_ENV") == "development")


def _record_blueprint_status(
    app,
    *,
    kind: str,
    module_path: str,
    blueprint_attr: str,
    ok: bool,
    error: str | None = None,
):
    """
    Record which (optional) blueprints loaded at startup.

    Stored on `app.extensions["blueprint_load_status"]` so Admin can surface it.
    """
    try:
        store = app.extensions.setdefault("blueprint_load_status", [])
        store.append(
            {
                "ts": datetime.now(timezone.utc).isoformat(),
                "kind": kind,  # "optional" | "special"
                "module": module_path,
                "attr": blueprint_attr,
                "ok": bool(ok),
                "error": error,
            }
        )
    except Exception:
        # Never let diagnostics break app startup.
        pass


def register_all_blueprints(app, logger=None):
    """Import and register all route blueprints. Optional blueprints log failures; dev may re-raise."""
    _log = logger or app.logger
    # importlib avoids shadowing the Flask `app` parameter (plain `import app.routes...` binds local `app`)
    from importlib import import_module

    from app.routes.admin import admin_bp
    from app.routes.analytics import analytics_bp
    from app.routes.api import api_bp
    from app.routes.api_docs import api_docs_bp, swaggerui_blueprint
    from app.routes.api_v1 import api_v1_bp

    import_module("app.routes.api_v1_workday")
    import_module("app.routes.api_v1_geofences")
    import_module("app.routes.api_v1_attendance")
    import_module("app.routes.api_v1_audit_logs")
    import_module("app.routes.api_v1_exports")

    from app.routes.api_v1_activities import api_v1_activities_bp
    from app.routes.api_v1_ai import api_v1_ai_bp
    from app.routes.api_v1_client_portal import api_v1_client_portal_bp
    from app.routes.api_v1_clients import api_v1_clients_bp
    from app.routes.api_v1_contacts import api_v1_contacts_bp
    from app.routes.api_v1_deals import api_v1_deals_bp
    from app.routes.api_v1_expenses import api_v1_expenses_bp
    from app.routes.api_v1_favorites import api_v1_favorites_bp
    from app.routes.api_v1_gantt import api_v1_gantt_bp
    from app.routes.api_v1_invoices import api_v1_invoices_bp
    from app.routes.api_v1_issues import api_v1_issues_bp
    from app.routes.api_v1_leads import api_v1_leads_bp
    from app.routes.api_v1_mileage import api_v1_mileage_bp
    from app.routes.api_v1_payments import api_v1_payments_bp
    from app.routes.api_v1_project_templates import api_v1_project_templates_bp
    from app.routes.api_v1_projects import api_v1_projects_bp
    from app.routes.api_v1_recurring_tasks import api_v1_recurring_tasks_bp
    from app.routes.api_v1_resource_scheduling import api_v1_resource_scheduling_bp
    from app.routes.api_v1_tasks import api_v1_tasks_bp
    from app.routes.api_v1_team_chat import api_v1_team_chat_bp
    from app.routes.api_v1_time_entries import api_v1_time_entries_bp
    from app.routes.api_v1_weekly_goals import api_v1_weekly_goals_bp
    from app.routes.api_v1_workflows import api_v1_workflows_bp
    from app.routes.auth import auth_bp
    from app.routes.bank_reconciliation import bank_reconciliation_bp
    from app.routes.billing_entities import billing_entities_bp
    from app.routes.budget_alerts import budget_alerts_bp
    from app.routes.calendar import calendar_bp
    from app.routes.client_entities import client_entities_bp
    from app.routes.client_notes import client_notes_bp
    from app.routes.client_portal import client_portal_bp
    from app.routes.clients import clients_bp
    from app.routes.comments import comments_bp
    from app.routes.contacts import contacts_bp
    from app.routes.custom_field_definitions import custom_field_definitions_bp
    from app.routes.custom_reports import custom_reports_bp
    from app.routes.deals import deals_bp
    from app.routes.expense_categories import expense_categories_bp
    from app.routes.expenses import expenses_bp
    from app.routes.gamification import gamification_bp
    from app.routes.import_export import import_export_bp
    from app.routes.inventory import inventory_bp
    from app.routes.invoice_templates import invoice_templates_bp
    from app.routes.invoices import invoices_bp
    from app.routes.issues import issues_bp
    from app.routes.kanban import kanban_bp
    from app.routes.kiosk import kiosk_bp
    from app.routes.leads import leads_bp
    from app.routes.link_templates import link_templates_bp
    from app.routes.main import main_bp
    from app.routes.mileage import mileage_bp
    from app.routes.milestones import milestones_bp
    from app.routes.payments import payments_bp
    from app.routes.per_diem import per_diem_bp
    from app.routes.permissions import permissions_bp
    from app.routes.projects import projects_bp
    from app.routes.quotes import quotes_bp
    from app.routes.recurring_invoices import recurring_invoices_bp
    from app.routes.reports import reports_bp
    from app.routes.resource_scheduling import resource_scheduling_bp
    from app.routes.salesman_reports import salesman_reports_bp
    from app.routes.saved_filters import saved_filters_bp
    from app.routes.settings import settings_bp
    from app.routes.setup import setup_bp
    from app.routes.tasks import tasks_bp
    from app.routes.time_entry_templates import time_entry_templates_bp
    from app.routes.timer import timer_bp
    from app.routes.timesheet import timesheet_bp
    from app.routes.user import user_bp
    from app.routes.webhooks import webhooks_bp
    from app.routes.weekly_goals import weekly_goals_bp
    from app.routes.workday import workday_bp

    try:
        from app.routes.audit_logs import audit_logs_bp

        app.register_blueprint(audit_logs_bp)
        _record_blueprint_status(
            app,
            kind="special",
            module_path="app.routes.audit_logs",
            blueprint_attr="audit_logs_bp",
            ok=True,
        )
    except ImportError:
        _log.warning(
            "Could not register audit_logs blueprint (optional module missing)",
            exc_info=True,
            extra={"event": "blueprint_register_skipped", "blueprint": "audit_logs"},
        )
        _record_blueprint_status(
            app,
            kind="special",
            module_path="app.routes.audit_logs",
            blueprint_attr="audit_logs_bp",
            ok=False,
            error="ImportError: module missing",
        )
    except (AttributeError, RuntimeError):
        _log.exception(
            "Could not register audit_logs blueprint",
            extra={"event": "blueprint_register_failed", "blueprint": "audit_logs"},
        )
        _record_blueprint_status(
            app,
            kind="special",
            module_path="app.routes.audit_logs",
            blueprint_attr="audit_logs_bp",
            ok=False,
            error="audit_logs blueprint failed to register (see server logs)",
        )
        if _is_dev_fail_fast(app):
            raise

    app.register_blueprint(auth_bp)
    try:
        from app.routes.auth_saml import auth_saml_bp

        app.register_blueprint(auth_saml_bp)
        _record_blueprint_status(
            app,
            kind="special",
            module_path="app.routes.auth_saml",
            blueprint_attr="auth_saml_bp",
            ok=True,
        )
    except Exception:
        _log.exception(
            "Could not register auth_saml blueprint",
            extra={"event": "blueprint_register_failed", "blueprint": "auth_saml"},
        )
        _record_blueprint_status(
            app,
            kind="special",
            module_path="app.routes.auth_saml",
            blueprint_attr="auth_saml_bp",
            ok=False,
            error="auth_saml blueprint failed to register (see server logs)",
        )
        if _is_dev_fail_fast(app):
            raise

    try:
        from app.routes.oauth_server import oauth_server_bp

        app.register_blueprint(oauth_server_bp)
        _record_blueprint_status(
            app,
            kind="special",
            module_path="app.routes.oauth_server",
            blueprint_attr="oauth_server_bp",
            ok=True,
        )
    except Exception:
        _log.exception(
            "Could not register oauth_server blueprint",
            extra={"event": "blueprint_register_failed", "blueprint": "oauth_server"},
        )
        _record_blueprint_status(
            app,
            kind="special",
            module_path="app.routes.oauth_server",
            blueprint_attr="oauth_server_bp",
            ok=False,
            error="oauth_server blueprint failed to register (see server logs)",
        )
        if _is_dev_fail_fast(app):
            raise

    app.register_blueprint(main_bp)
    app.register_blueprint(projects_bp)
    app.register_blueprint(milestones_bp)
    app.register_blueprint(resource_scheduling_bp)
    app.register_blueprint(timer_bp)
    app.register_blueprint(timesheet_bp)
    app.register_blueprint(workday_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(api_v1_bp)
    app.register_blueprint(api_v1_ai_bp)
    if app.config.get("SCIM_ENABLED"):
        from app.routes.api_scim import api_scim_bp

        app.register_blueprint(api_scim_bp)
        _record_blueprint_status(
            app,
            kind="special",
            module_path="app.routes.api_scim",
            blueprint_attr="api_scim_bp",
            ok=True,
        )
    app.register_blueprint(api_v1_time_entries_bp)
    app.register_blueprint(api_v1_projects_bp)
    app.register_blueprint(api_v1_tasks_bp)
    app.register_blueprint(api_v1_gantt_bp)
    app.register_blueprint(api_v1_workflows_bp)
    app.register_blueprint(api_v1_resource_scheduling_bp)
    app.register_blueprint(api_v1_team_chat_bp)
    app.register_blueprint(api_v1_weekly_goals_bp)
    app.register_blueprint(api_v1_recurring_tasks_bp)
    app.register_blueprint(api_v1_project_templates_bp)
    app.register_blueprint(api_v1_clients_bp)
    app.register_blueprint(api_v1_invoices_bp)
    app.register_blueprint(api_v1_expenses_bp)
    app.register_blueprint(api_v1_payments_bp)
    app.register_blueprint(api_v1_mileage_bp)
    app.register_blueprint(api_v1_deals_bp)
    app.register_blueprint(api_v1_leads_bp)
    app.register_blueprint(api_v1_contacts_bp)
    app.register_blueprint(api_v1_issues_bp)
    app.register_blueprint(api_v1_client_portal_bp)
    app.register_blueprint(api_v1_favorites_bp)
    app.register_blueprint(api_v1_activities_bp)
    app.register_blueprint(api_docs_bp)
    app.register_blueprint(swaggerui_blueprint)
    app.register_blueprint(analytics_bp)
    app.register_blueprint(tasks_bp)
    app.register_blueprint(issues_bp)
    app.register_blueprint(invoices_bp)
    app.register_blueprint(invoice_templates_bp)
    app.register_blueprint(recurring_invoices_bp)
    app.register_blueprint(payments_bp)
    app.register_blueprint(bank_reconciliation_bp)
    app.register_blueprint(clients_bp)
    app.register_blueprint(client_notes_bp)
    app.register_blueprint(client_entities_bp)
    app.register_blueprint(client_portal_bp)
    app.register_blueprint(comments_bp)
    app.register_blueprint(kanban_bp)
    app.register_blueprint(setup_bp)
    app.register_blueprint(user_bp)
    app.register_blueprint(time_entry_templates_bp)
    app.register_blueprint(saved_filters_bp)
    app.register_blueprint(settings_bp)
    app.register_blueprint(weekly_goals_bp)
    app.register_blueprint(expenses_bp)
    app.register_blueprint(permissions_bp)
    app.register_blueprint(calendar_bp)
    app.register_blueprint(gamification_bp)
    app.register_blueprint(expense_categories_bp)
    app.register_blueprint(billing_entities_bp)
    app.register_blueprint(mileage_bp)
    app.register_blueprint(per_diem_bp)
    app.register_blueprint(budget_alerts_bp)
    app.register_blueprint(import_export_bp)
    app.register_blueprint(webhooks_bp)
    app.register_blueprint(quotes_bp)
    app.register_blueprint(inventory_bp)
    app.register_blueprint(kiosk_bp)
    app.register_blueprint(contacts_bp)
    app.register_blueprint(deals_bp)
    app.register_blueprint(leads_bp)
    app.register_blueprint(link_templates_bp)
    app.register_blueprint(custom_field_definitions_bp)
    app.register_blueprint(custom_reports_bp)
    app.register_blueprint(salesman_reports_bp)

    # Phase 4 – invoice reminder policies
    try:
        from app.routes.reminder_policies import reminder_policies_bp

        app.register_blueprint(reminder_policies_bp)
    except Exception:
        _log.exception("Could not register reminder_policies blueprint")

    # Phase 3 – credit notes
    try:
        from app.routes.credit_notes import credit_notes_bp

        app.register_blueprint(credit_notes_bp)
    except Exception:
        _log.exception("Could not register credit_notes blueprint")

    _register_optional_blueprints(app, _log)


def _register_optional_blueprints(app, logger=None):
    """Register optional/feature blueprints that may be missing in minimal installs."""
    _log = logger or app.logger
    optional = [
        ("app.routes.project_templates", "project_templates_bp"),
        ("app.routes.invoice_approvals", "invoice_approvals_bp"),
        ("app.routes.payment_gateways", "payment_gateways_bp"),
        ("app.routes.scheduled_reports", "scheduled_reports_bp"),
        ("app.routes.integrations", "integrations_bp"),
        ("app.routes.integrations_webhooks", "integrations_webhooks_bp"),
        ("app.routes.push_notifications", "push_bp"),
        ("app.routes.gantt", "gantt_bp"),
        ("app.routes.workflows", "workflows_bp"),
        ("app.routes.time_approvals", "time_approvals_bp"),
        ("app.routes.activity_feed", "activity_feed_bp"),
        ("app.routes.workforce", "workforce_bp"),
        ("app.routes.recurring_tasks", "recurring_tasks_bp"),
        ("app.routes.team_chat", "team_chat_bp"),
        ("app.routes.client_portal_customization", "client_portal_customization_bp"),
    ]
    for module_path, attr in optional:
        try:
            mod = __import__(module_path, fromlist=[attr])
            bp = getattr(mod, attr)
            app.register_blueprint(bp)
            _record_blueprint_status(
                app,
                kind="optional",
                module_path=module_path,
                blueprint_attr=attr,
                ok=True,
            )
        except Exception:
            _log.exception(
                "Could not register optional blueprint",
                extra={
                    "event": "optional_blueprint_register_failed",
                    "blueprint_module": module_path,
                    "blueprint_attr": attr,
                },
            )
            _record_blueprint_status(
                app,
                kind="optional",
                module_path=module_path,
                blueprint_attr=attr,
                ok=False,
                error="optional blueprint failed to register (see server logs)",
            )
            if _is_dev_fail_fast(app):
                raise
