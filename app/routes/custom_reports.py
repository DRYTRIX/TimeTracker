"""
Routes for custom report builder.
"""

import json
from datetime import datetime, timedelta

from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, session, url_for
from flask_babel import gettext as _
from flask_login import current_user, login_required

from app import db
from app.models import Client, Expense, Invoice, Project, SavedReportView, SharedReportLink, Task, TimeEntry, User
from app.services.shared_report_service import SharedReportService
from app.services.unpaid_hours_service import UnpaidHoursService
from app.utils.db import safe_commit
from app.utils.error_handling import DEFAULT_CLIENT_ERROR, client_error_payload, client_error_response
from app.utils.module_helpers import module_enabled
from app.utils.support_report_generation import record_report_generation_for_current_user

custom_reports_bp = Blueprint("custom_reports", __name__)

# Maximum rows returned by report preview/data endpoints to avoid heavy in-memory processing
REPORT_DATA_LIMIT = 2000


@custom_reports_bp.route("/reports/builder")
@custom_reports_bp.route("/reports/builder/<int:view_id>/edit")
@login_required
@module_enabled("custom_reports")
def report_builder(view_id=None):
    """Custom report builder page. If view_id is provided, load that saved view for editing."""
    # Also check for view_id in query parameters as fallback
    if not view_id:
        view_id = request.args.get("view_id", type=int)

    saved_views = SavedReportView.query.filter_by(owner_id=current_user.id).all()

    # Load saved view if editing
    saved_view = None
    if view_id:
        saved_view = SavedReportView.query.get_or_404(view_id)
        # Check access
        if saved_view.owner_id != current_user.id and saved_view.scope == "private":
            flash(_("You do not have permission to edit this report."), "error")
            return redirect(url_for("custom_reports.report_builder"))

        # Parse config
        try:
            config = json.loads(saved_view.config_json)
        except (json.JSONDecodeError, TypeError, ValueError) as e:
            current_app.logger.warning(f"Failed to parse saved_view config_json: {e}")
            config = {}
    else:
        config = {}

    # Get available data sources
    data_sources = [
        {"id": "time_entries", "name": "Time Entries", "icon": "clock"},
        {"id": "projects", "name": "Projects", "icon": "folder"},
        {"id": "tasks", "name": "Tasks", "icon": "tasks"},
        {"id": "invoices", "name": "Invoices", "icon": "file-invoice"},
        {"id": "expenses", "name": "Expenses", "icon": "receipt"},
    ]

    from app.utils.scope_filter import get_active_clients_for_user

    # Get available clients for custom field filtering
    clients = get_active_clients_for_user(current_user)

    # Extract unique custom field keys from clients
    custom_field_keys = set()
    for client in clients:
        if client.custom_fields:
            custom_field_keys.update(client.custom_fields.keys())

    return render_template(
        "reports/builder.html",
        saved_views=saved_views,
        data_sources=data_sources,
        custom_field_keys=sorted(list(custom_field_keys)),
        saved_view=saved_view,
        config=config,
    )


@custom_reports_bp.route("/reports/builder/save", methods=["POST"])
@login_required
@module_enabled("custom_reports")
def save_report_view():
    """Save a custom report view."""
    try:
        # Check if request has JSON data
        if not request.is_json:
            return jsonify({"success": False, "message": "Request must be JSON"}), 400

        data = request.get_json(silent=False)
        if data is None:
            return jsonify({"success": False, "message": "Invalid JSON in request body"}), 400

        name = data.get("name")
        config = data.get("config", {})
        scope = data.get("scope", "private")
        view_id = data.get("view_id")  # For editing existing reports

        if not name or not name.strip():
            return jsonify({"success": False, "message": "Report name is required"}), 400

        name = name.strip()

        # Validate config is a dictionary
        if not isinstance(config, dict):
            return jsonify({"success": False, "message": "Config must be a dictionary"}), 400

        # Extract iterative report generation settings
        iterative_report_generation = data.get("iterative_report_generation", False)
        iterative_custom_field_name_raw = data.get("iterative_custom_field_name")
        iterative_custom_field_name = (
            (iterative_custom_field_name_raw or "").strip() or None if iterative_custom_field_name_raw else None
        )

        # If view_id is provided, update existing report
        if view_id:
            existing = SavedReportView.query.get(view_id)
            if not existing:
                return jsonify({"success": False, "message": "Report not found"}), 404

            # Check permission
            if existing.owner_id != current_user.id and existing.scope == "private":
                return jsonify({"success": False, "message": "You do not have permission to edit this report"}), 403

            # Update existing
            existing.name = name
            existing.config_json = json.dumps(config)
            existing.scope = scope
            existing.iterative_report_generation = iterative_report_generation
            existing.iterative_custom_field_name = iterative_custom_field_name
            existing.updated_at = datetime.utcnow()
            saved_view = existing
            action = "updated"
        else:
            # Check if name already exists (for new reports)
            existing = SavedReportView.query.filter_by(name=name, owner_id=current_user.id).first()
            if existing:
                # Update existing with same name
                existing.config_json = json.dumps(config)
                existing.scope = scope
                existing.updated_at = datetime.utcnow()
                saved_view = existing
                action = "updated"
            else:
                # Create new
                saved_view = SavedReportView(
                    name=name,
                    owner_id=current_user.id,
                    scope=scope,
                    config_json=json.dumps(config),
                    iterative_report_generation=iterative_report_generation,
                    iterative_custom_field_name=iterative_custom_field_name,
                )
                db.session.add(saved_view)
                action = "created"

        if safe_commit("save_report_view", {"user_id": current_user.id}):
            return jsonify(
                {
                    "success": True,
                    "message": _("Report %(action)s successfully", action=action),
                    "view_id": saved_view.id,
                    "action": action,
                }
            )
        else:
            db.session.rollback()
            return jsonify({"success": False, "message": "Failed to save report due to a database error"}), 500

    except json.JSONDecodeError as e:
        return jsonify({"success": False, **client_error_payload(key="message")}), 400
    except Exception as e:
        db.session.rollback()
        from flask import current_app

        current_app.logger.error(f"Error saving report view: {str(e)}", exc_info=True)
        return jsonify({"success": False, **client_error_payload(key="message")}), 500


@custom_reports_bp.route("/reports/builder/<int:view_id>")
@login_required
@module_enabled("custom_reports")
def view_custom_report(view_id):
    """View a custom report. Supports iterative generation if enabled."""
    saved_view = SavedReportView.query.get_or_404(view_id)

    # Check access
    if saved_view.owner_id != current_user.id and saved_view.scope == "private":
        flash(_("You do not have permission to view this report."), "error")
        return redirect(url_for("custom_reports.report_builder"))

    # Parse config
    try:
        config = json.loads(saved_view.config_json)
    except (json.JSONDecodeError, TypeError, ValueError) as e:
        from flask import current_app

        current_app.logger.warning(f"Failed to parse saved_view config_json: {e}")
        config = {}

    # Check if iterative report generation is enabled
    if saved_view.iterative_report_generation and saved_view.iterative_custom_field_name:
        # Generate reports for each custom field value
        record_report_generation_for_current_user()
        return _generate_iterative_reports(saved_view, config, current_user.id)

    # Generate single report data based on config
    report_data = generate_report_data(config, current_user.id)

    record_report_generation_for_current_user()
    return render_template("reports/custom_view.html", saved_view=saved_view, config=config, report_data=report_data)


@custom_reports_bp.route("/reports/builder/preview", methods=["POST"])
@login_required
@module_enabled("custom_reports")
def preview_report():
    """Preview report data based on configuration."""
    try:
        # Validate JSON request
        if not request.is_json:
            return jsonify({"success": False, "message": "Request must be JSON"}), 400

        data = request.get_json(silent=False)
        if data is None:
            return jsonify({"success": False, "message": "Invalid JSON in request body"}), 400

        config = data.get("config", {})

        # Validate that config is a dictionary
        if not isinstance(config, dict):
            return jsonify({"success": False, "message": "Config must be a dictionary"}), 400

        # Generate report data
        report_data = generate_report_data(config, current_user.id)

        return jsonify({"success": True, "data": report_data})
    except Exception as e:
        # Log the error for debugging
        from flask import current_app

        current_app.logger.error(f"Error in preview_report: {str(e)}", exc_info=True)
        return jsonify({"success": False, **client_error_payload(key="message")}), 500


@custom_reports_bp.route("/reports/builder/<int:view_id>/data", methods=["GET"])
@login_required
@module_enabled("custom_reports")
def get_report_data(view_id):
    """Get report data as JSON."""
    saved_view = SavedReportView.query.get_or_404(view_id)

    # Check access
    if saved_view.owner_id != current_user.id and saved_view.scope == "private":
        return jsonify({"error": "Access denied"}), 403

    # Parse config
    try:
        config = json.loads(saved_view.config_json)
    except (json.JSONDecodeError, TypeError, ValueError) as e:
        from flask import current_app

        current_app.logger.warning(f"Failed to parse saved_view config_json: {e}")
        config = {}

    # Generate report data
    report_data = generate_report_data(config, current_user.id)

    return jsonify(report_data)


def generate_report_data(config, user_id=None):
    """Generate report data based on configuration."""
    data_source = config.get("data_source", "time_entries")
    filters = config.get("filters", {})
    columns = config.get("columns", [])
    grouping = config.get("grouping", {})

    # Parse date filters
    start_date = filters.get("start_date")
    end_date = filters.get("end_date")

    # Validate and parse start_date with stricter validation
    import re

    from flask import current_app

    from app.utils.validation import sanitize_input

    start_dt = None
    end_dt = None

    if start_date and isinstance(start_date, str) and start_date.strip():
        try:
            # Sanitize input and validate date format strictly
            sanitized_date = sanitize_input(start_date.strip(), max_length=10)
            # Validate date format: YYYY-MM-DD
            if not re.match(r"^\d{4}-\d{2}-\d{2}$", sanitized_date):
                raise ValueError(f"Invalid date format. Expected YYYY-MM-DD, got: {sanitized_date}")
            start_dt = datetime.strptime(sanitized_date, "%Y-%m-%d")
        except (ValueError, AttributeError, TypeError) as e:
            current_app.logger.warning(f"Invalid start_date format: {start_date}, using default. Error: {e}")
            start_dt = datetime.utcnow() - timedelta(days=30)
    else:
        start_dt = datetime.utcnow() - timedelta(days=30)

    # Validate and parse end_date with stricter validation
    if end_date and isinstance(end_date, str) and end_date.strip():
        try:
            # Sanitize input and validate date format strictly
            sanitized_date = sanitize_input(end_date.strip(), max_length=10)
            # Validate date format: YYYY-MM-DD
            if not re.match(r"^\d{4}-\d{2}-\d{2}$", sanitized_date):
                raise ValueError(f"Invalid date format. Expected YYYY-MM-DD, got: {sanitized_date}")
            end_dt = datetime.strptime(sanitized_date, "%Y-%m-%d") + timedelta(days=1) - timedelta(seconds=1)
            # Validate date range
            if end_dt <= start_dt:
                current_app.logger.warning(f"end_date must be after start_date, adjusting")
                end_dt = start_dt + timedelta(days=1)
        except (ValueError, AttributeError, TypeError) as e:
            current_app.logger.warning(f"Invalid end_date format: {end_date}, using default. Error: {e}")
            end_dt = datetime.utcnow()
    else:
        end_dt = datetime.utcnow()

    # Generate data based on source
    if data_source == "time_entries":
        # Check if unpaid hours filter is enabled
        unpaid_only = filters.get("unpaid_only", False)
        custom_field_filter = filters.get("custom_field_filter")  # e.g., {"salesman": "MM"}

        if unpaid_only:
            # Scope unpaid entries like unpaid_hours_report: non-admins without
            # view_all_time_entries only see their own entries / allowed projects.
            requesting_user = User.query.get(user_id) if user_id else None
            can_view_all = bool(
                requesting_user
                and (requesting_user.is_admin or requesting_user.has_permission("view_all_time_entries"))
            )
            filter_user_id = filters.get("user_id") if can_view_all else user_id

            unpaid_service = UnpaidHoursService()
            entries = unpaid_service.get_unpaid_time_entries(
                start_date=start_dt,
                end_date=end_dt,
                project_id=filters.get("project_id"),
                client_id=filters.get("client_id"),
                user_id=filter_user_id,
                custom_field_filter=custom_field_filter,
            )
            if requesting_user and not can_view_all:
                from app.utils.scope_filter import get_allowed_project_ids

                allowed_project_ids = get_allowed_project_ids(requesting_user)
                if allowed_project_ids is not None:
                    allowed = set(allowed_project_ids or [])
                    entries = [e for e in entries if e.project_id in allowed]
        else:
            # Standard query
            query = TimeEntry.query.filter(
                TimeEntry.end_time.isnot(None), TimeEntry.start_time >= start_dt, TimeEntry.start_time <= end_dt
            )

            # Filter by user if not admin or if user_id is specified
            if user_id:
                user = User.query.get(user_id)
                if not user:
                    # User not found, return empty results
                    return {"success": False, "message": f"User {user_id} not found", "data": []}
                if not user.is_admin:
                    query = query.filter(TimeEntry.user_id == user_id)

            project_id = filters.get("project_id")
            if project_id:
                # Convert to int if it's a string
                try:
                    project_id = int(project_id) if isinstance(project_id, str) else project_id
                    query = query.filter(TimeEntry.project_id == project_id)
                except (ValueError, TypeError):
                    from flask import current_app

                    current_app.logger.warning(f"Invalid project_id: {project_id}, ignoring filter")

            if filters.get("user_id"):
                query = query.filter(TimeEntry.user_id == filters["user_id"])

            # Apply custom field filter if provided
            if custom_field_filter:
                # Get entries with limit, then filter by custom fields
                all_entries = query.order_by(TimeEntry.start_time.desc()).limit(REPORT_DATA_LIMIT).all()
                entries = []
                for entry in all_entries:
                    client = None
                    if entry.project and entry.project.client_obj:
                        client = entry.project.client_obj
                    elif entry.client:
                        client = entry.client

                    if client and client.custom_fields:
                        matches = True
                        for field_name, field_value in custom_field_filter.items():
                            client_value = client.custom_fields.get(field_name)
                            if str(client_value).upper().strip() != str(field_value).upper().strip():
                                matches = False
                                break
                        if matches:
                            entries.append(entry)
            else:
                entries = query.order_by(TimeEntry.start_time.desc()).limit(REPORT_DATA_LIMIT).all()

        # Summary: use SQL aggregate when standard path (no unpaid_only, no custom_field_filter)
        if not unpaid_only and not custom_field_filter:
            from sqlalchemy import func

            summary_query = db.session.query(
                func.count(TimeEntry.id).label("total_entries"),
                func.coalesce(func.sum(TimeEntry.duration_seconds), 0).label("total_seconds"),
            ).filter(
                TimeEntry.end_time.isnot(None),
                TimeEntry.start_time >= start_dt,
                TimeEntry.start_time <= end_dt,
            )
            if user_id:
                from app.models import User as U

                u = U.query.get(user_id)
                if u and not u.is_admin:
                    summary_query = summary_query.filter(TimeEntry.user_id == user_id)
            if project_id:
                summary_query = summary_query.filter(TimeEntry.project_id == project_id)
            if filters.get("user_id"):
                summary_query = summary_query.filter(TimeEntry.user_id == filters["user_id"])
            total_count, total_seconds = summary_query.one()
            summary_total_entries = total_count
            summary_total_hours = round((total_seconds or 0) / 3600, 2)
        else:
            summary_total_entries = len(entries)
            summary_total_hours = round(sum(e.duration_hours or 0 for e in entries), 2)

        # Build response data
        client_data = {}
        data_list = []

        for entry in entries:
            client = None
            if entry.project and entry.project.client_obj:
                client = entry.project.client_obj
            elif entry.client:
                client = entry.client

            client_name = client.name if client else "Unknown"
            salesman = None
            if client and client.custom_fields:
                salesman = client.custom_fields.get("salesman")

            entry_data = {
                "id": entry.id,
                "date": entry.start_time.strftime("%Y-%m-%d") if entry.start_time else "",
                "project": entry.project.name if entry.project else "",
                "client": client_name,
                "salesman": salesman or "",
                "user": entry.user.username if entry.user else "",
                "duration": entry.duration_hours,
                "notes": entry.notes or "",
                "billable": entry.billable,
                "paid": entry.paid,
            }

            data_list.append(entry_data)

            # Group by client for summary
            if client_name not in client_data:
                client_data[client_name] = {"hours": 0, "entries": []}
            client_data[client_name]["hours"] += entry.duration_hours or 0
            client_data[client_name]["entries"].append(entry_data)

        return {
            "data": data_list,
            "summary": {
                "total_entries": summary_total_entries,
                "total_hours": summary_total_hours,
                "unpaid_only": unpaid_only,
                "by_client": client_data,
            },
            "truncated": len(entries) >= REPORT_DATA_LIMIT,
            "limit": REPORT_DATA_LIMIT,
        }

    elif data_source == "projects":
        from app.utils.scope_filter import apply_project_scope

        requesting_user = User.query.get(user_id) if user_id else None
        if not requesting_user:
            # Without a user apply_project_scope would not filter anything
            return {"success": False, "message": f"User {user_id} not found", "data": []}
        query = apply_project_scope(Project, Project.query, requesting_user)

        if filters.get("status"):
            query = query.filter(Project.status == filters["status"])

        projects = query.limit(REPORT_DATA_LIMIT).all()

        return {
            "data": [
                {
                    "id": p.id,
                    "name": p.name,
                    "client": p.client_obj.name if p.client_obj else "",
                    "status": p.status,
                    "total_hours": sum(e.duration_hours or 0 for e in p.time_entries if e.end_time),
                }
                for p in projects
            ],
            "summary": {"total_projects": len(projects)},
        }

    elif data_source == "expenses":
        from sqlalchemy.orm import joinedload

        start_date = start_dt.date() if hasattr(start_dt, "date") else start_dt
        end_date = end_dt.date() if hasattr(end_dt, "date") else end_dt

        query = Expense.query.filter(
            Expense.expense_date >= start_date,
            Expense.expense_date <= end_date,
        )

        if user_id:
            user = User.query.get(user_id)
            if not user:
                return {"success": False, "message": f"User {user_id} not found", "data": []}
            if not user.is_admin:
                query = query.filter(Expense.user_id == user_id)

        if filters.get("project_id"):
            try:
                pid = int(filters["project_id"]) if isinstance(filters["project_id"], str) else filters["project_id"]
                query = query.filter(Expense.project_id == pid)
            except (ValueError, TypeError):
                pass

        expenses = (
            query.options(
                joinedload(Expense.project),
                joinedload(Expense.user),
                joinedload(Expense.client),
            )
            .order_by(Expense.expense_date.desc())
            .limit(REPORT_DATA_LIMIT)
            .all()
        )

        data_list = [
            {
                "id": e.id,
                "date": e.expense_date.isoformat() if e.expense_date else "",
                "title": e.title,
                "category": e.category,
                "amount": float(e.amount),
                "total_amount": float(e.total_amount),
                "currency_code": e.currency_code,
                "status": e.status,
                "project": e.project.name if e.project else "",
                "client": e.client.name if e.client else "",
                "user": e.user.username if e.user else "",
                "billable": e.billable,
                "vendor": e.vendor or "",
                "notes": e.notes or "",
            }
            for e in expenses
        ]

        return {
            "data": data_list,
            "summary": {
                "total_expenses": len(expenses),
                "total_amount": round(sum(float(e.total_amount) for e in expenses), 2),
            },
        }

    elif data_source == "invoices":
        from sqlalchemy.orm import joinedload

        start_date = start_dt.date() if hasattr(start_dt, "date") else start_dt
        end_date = end_dt.date() if hasattr(end_dt, "date") else end_dt

        query = Invoice.query.filter(
            Invoice.issue_date >= start_date,
            Invoice.issue_date <= end_date,
        )

        if user_id:
            user = User.query.get(user_id)
            if not user:
                return {"success": False, "message": f"User {user_id} not found", "data": []}
            if not user.is_admin:
                query = query.filter(Invoice.created_by == user_id)

        if filters.get("project_id"):
            try:
                pid = int(filters["project_id"]) if isinstance(filters["project_id"], str) else filters["project_id"]
                query = query.filter(Invoice.project_id == pid)
            except (ValueError, TypeError):
                pass

        if filters.get("client_id"):
            try:
                cid = int(filters["client_id"]) if isinstance(filters["client_id"], str) else filters["client_id"]
                query = query.filter(Invoice.client_id == cid)
            except (ValueError, TypeError):
                pass

        invoices = (
            query.options(
                joinedload(Invoice.project),
                joinedload(Invoice.client),
            )
            .order_by(Invoice.issue_date.desc())
            .limit(REPORT_DATA_LIMIT)
            .all()
        )

        data_list = [
            {
                "id": inv.id,
                "invoice_number": inv.invoice_number,
                "issue_date": inv.issue_date.isoformat() if inv.issue_date else None,
                "due_date": inv.due_date.isoformat() if inv.due_date else None,
                "client_name": inv.display_client_name,
                "status": inv.status,
                "total_amount": float(inv.total_amount),
                "currency_code": inv.currency_code,
                "project": inv.project.name if inv.project else "",
                "is_paid": inv.is_paid,
            }
            for inv in invoices
        ]

        return {
            "data": data_list,
            "summary": {
                "total_invoices": len(invoices),
                "total_amount": round(sum(float(inv.total_amount) for inv in invoices), 2),
            },
        }

    # Add more data sources as needed
    return {"data": [], "summary": {}}


@custom_reports_bp.route("/reports/builder/saved")
@login_required
@module_enabled("custom_reports")
def list_saved_views():
    """List all saved report views for the current user."""
    from app.utils.timezone import convert_app_datetime_to_user

    saved_views = (
        SavedReportView.query.filter_by(owner_id=current_user.id).order_by(SavedReportView.created_at.desc()).all()
    )
    shared_service = SharedReportService()
    shared_links_by_view = {
        view.id: [link.to_dict() for link in shared_service.list_active_links_for_view(view.id)] for view in saved_views
    }
    return render_template(
        "reports/saved_views_list.html",
        saved_views=saved_views,
        shared_links_by_view=shared_links_by_view,
        convert_app_datetime_to_user=convert_app_datetime_to_user,
    )


@custom_reports_bp.route("/reports/builder/<int:view_id>/edit", methods=["GET"])
@login_required
@module_enabled("custom_reports")
def edit_saved_view(view_id):
    """Edit a saved report view - redirects to builder with view_id in path."""
    saved_view = SavedReportView.query.get_or_404(view_id)

    # Check permission
    if saved_view.owner_id != current_user.id and saved_view.scope == "private":
        flash(_("You do not have permission to edit this report."), "error")
        return redirect(url_for("custom_reports.list_saved_views"))

    # Redirect to builder with edit mode using the /edit path pattern
    return redirect(url_for("custom_reports.report_builder", view_id=view_id))


@custom_reports_bp.route("/api/reports/builder/custom-field-values", methods=["GET"])
@login_required
@module_enabled("custom_reports")
def get_custom_field_values():
    """Get unique values for a custom field from clients."""
    custom_field_name = request.args.get("field_name")
    if not custom_field_name:
        return jsonify({"success": False, "message": "field_name parameter is required"}), 400

    from app.utils.scope_filter import get_active_clients_for_user

    clients = get_active_clients_for_user(current_user)
    unique_values = set()

    for client in clients:
        if client.custom_fields and custom_field_name in client.custom_fields:
            value = client.custom_fields[custom_field_name]
            if value:
                unique_values.add(str(value).strip())

    return jsonify({"success": True, "field_name": custom_field_name, "values": sorted(list(unique_values))})


@custom_reports_bp.route("/reports/builder/<int:view_id>/delete", methods=["POST"])
@login_required
@module_enabled("custom_reports")
def delete_saved_view(view_id):
    """Delete a saved report view."""
    saved_view = SavedReportView.query.get_or_404(view_id)

    # Check permission
    if saved_view.owner_id != current_user.id and not current_user.is_admin:
        flash(_("You do not have permission to delete this report view."), "error")
        return redirect(url_for("custom_reports.list_saved_views"))

    view_name = saved_view.name

    # Check if it's used in any schedules
    from app.models import ReportEmailSchedule

    schedules = ReportEmailSchedule.query.filter_by(saved_view_id=view_id).all()
    if schedules:
        flash(
            _("Cannot delete report view: it is used in %(count)d scheduled report(s).", count=len(schedules)), "error"
        )
        return redirect(url_for("custom_reports.list_saved_views"))

    db.session.delete(saved_view)
    if safe_commit("delete_saved_view", {"view_id": view_id}):
        flash(_('Report view "%(name)s" deleted successfully.', name=view_name), "success")
    else:
        flash(_("Could not delete report view due to a database error"), "error")

    return redirect(url_for("custom_reports.list_saved_views"))


def _shared_report_session_key(token: str) -> str:
    return f"shared_report_access_{token}"


def _has_shared_report_access(link: SharedReportLink) -> bool:
    if not link.requires_password:
        return True
    return session.get(_shared_report_session_key(link.token)) is True


@custom_reports_bp.route("/reports/builder/<int:view_id>/share", methods=["POST"])
@login_required
@module_enabled("custom_reports")
def create_shared_report_link(view_id):
    """Create a share link for the current user (session auth for web UI)."""
    saved_view = SavedReportView.query.get_or_404(view_id)
    if saved_view.owner_id != current_user.id and not current_user.is_admin:
        return jsonify({"error": "Access denied"}), 403

    data = request.get_json(silent=True) or {}
    expiry = (data.get("expiry") or "never").lower()
    expires_in_days = None
    if expiry == "7d":
        expires_in_days = 7
    elif expiry == "30d":
        expires_in_days = 30
    elif expiry not in ("never", ""):
        return jsonify({"error": "Invalid expiry option"}), 400

    password = (data.get("password") or "").strip() or None
    service = SharedReportService()
    link = service.create_link(
        saved_view=saved_view,
        created_by_id=current_user.id,
        expires_in_days=expires_in_days,
        password=password,
    )
    if not safe_commit("create_shared_report_link", {"view_id": view_id}):
        return jsonify({"error": "Failed to create share link"}), 500

    return (
        jsonify(
            {
                "success": True,
                "message": _("Share link created successfully"),
                "link": link.to_dict(include_url=True),
                "url": service.get_public_url(link),
            }
        ),
        201,
    )


@custom_reports_bp.route("/reports/builder/<int:view_id>/share/<token>", methods=["DELETE"])
@login_required
@module_enabled("custom_reports")
def revoke_shared_report_link(view_id, token):
    """Revoke a share link for the current user (session auth for web UI)."""
    saved_view = SavedReportView.query.get_or_404(view_id)
    if saved_view.owner_id != current_user.id and not current_user.is_admin:
        return jsonify({"error": "Access denied"}), 403

    service = SharedReportService()
    if not service.revoke_link(view_id, token):
        return jsonify({"error": "Share link not found"}), 404
    return jsonify({"success": True, "message": _("Share link revoked successfully")})


@custom_reports_bp.route("/reports/shared/<token>")
@module_enabled("custom_reports")
def view_shared_report(token):
    """Public shared report page (no login required)."""
    service = SharedReportService()
    link, error = service.resolve_token(token)
    if error:
        return render_template("reports/shared_view.html", token=token, report_name=None, error=error), 404

    needs_password = link.requires_password and not _has_shared_report_access(link)
    return render_template(
        "reports/shared_view.html",
        token=token,
        report_name=link.report_name,
        needs_password=needs_password,
        error=None,
    )


@custom_reports_bp.route("/reports/shared/<token>/verify", methods=["POST"])
@module_enabled("custom_reports")
def verify_shared_report(token):
    """Verify password for a protected shared report link."""
    service = SharedReportService()
    link, error = service.resolve_token(token)
    if error:
        return jsonify({"success": False, "message": error}), 404

    data = request.get_json(silent=True) or {}
    password = data.get("password", "")
    if not link.check_password(password):
        return jsonify({"success": False, "message": _("Invalid password")}), 403

    session[_shared_report_session_key(token)] = True
    return jsonify({"success": True})


@custom_reports_bp.route("/api/reports/shared/<token>/data")
@module_enabled("custom_reports")
def shared_report_data(token):
    """JSON report data for a shared link (no login required)."""
    service = SharedReportService()
    link, error = service.resolve_token(token)
    if error:
        return jsonify({"error": error}), 404

    if link.requires_password and not _has_shared_report_access(link):
        return jsonify({"error": _("Password required")}), 403

    try:
        report_data = service.execute_report_with_snapshot(link)
        return jsonify(report_data)
    except Exception as exc:
        current_app.logger.error("Error executing shared report %s: %s", token, exc, exc_info=True)
        return client_error_response(status=500)


def _generate_iterative_reports(saved_view: SavedReportView, config: dict, user_id: int):
    """
    Generate multiple reports, one per custom field value.

    Returns a template with all reports grouped by custom field value.
    """
    from flask import render_template

    from app.models import Client, TimeEntry

    custom_field_name = saved_view.iterative_custom_field_name

    # Get date range from config
    filters = config.get("filters", {})
    start_date = filters.get("start_date")
    end_date = filters.get("end_date")

    try:
        if start_date and isinstance(start_date, str) and start_date.strip():
            start_dt = datetime.strptime(start_date.strip(), "%Y-%m-%d")
        else:
            start_dt = datetime.utcnow() - timedelta(days=30)
    except (ValueError, AttributeError):
        start_dt = datetime.utcnow() - timedelta(days=30)

    try:
        if end_date and isinstance(end_date, str) and end_date.strip():
            end_dt = datetime.strptime(end_date.strip(), "%Y-%m-%d") + timedelta(days=1) - timedelta(seconds=1)
        else:
            end_dt = datetime.utcnow()
    except (ValueError, AttributeError):
        end_dt = datetime.utcnow()

    from app.models import User as ReportUser
    from app.utils.scope_filter import get_active_clients_for_user

    report_user = ReportUser.query.get(user_id)
    clients = get_active_clients_for_user(report_user) if report_user else []
    unique_values = set()

    # Collect unique values from clients
    for client in clients:
        if client.custom_fields and custom_field_name in client.custom_fields:
            value = client.custom_fields[custom_field_name]
            if value:
                unique_values.add(str(value).strip())

    # Also check from time entries in the date range
    time_entries = TimeEntry.query.filter(
        TimeEntry.end_time.isnot(None), TimeEntry.start_time >= start_dt, TimeEntry.start_time <= end_dt
    ).all()

    for entry in time_entries:
        client = None
        if entry.project and entry.project.client_obj:
            client = entry.project.client_obj
        elif entry.client:
            client = entry.client

        if client and client.custom_fields and custom_field_name in client.custom_fields:
            value = client.custom_fields[custom_field_name]
            if value:
                unique_values.add(str(value).strip())

    # Generate report for each value
    iterative_reports = {}
    for field_value in sorted(unique_values):
        # Create modified config with custom field filter
        modified_config = config.copy()
        if "filters" not in modified_config:
            modified_config["filters"] = {}
        modified_config["filters"]["custom_field_filter"] = {custom_field_name: field_value}

        # Generate report data
        report_data = generate_report_data(modified_config, user_id)
        iterative_reports[field_value] = report_data

    return render_template(
        "reports/iterative_view.html",
        saved_view=saved_view,
        config=config,
        iterative_reports=iterative_reports,
        custom_field_name=custom_field_name,
    )
