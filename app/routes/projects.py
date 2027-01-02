import csv
import io
import re
from datetime import datetime, timedelta
from decimal import Decimal

from flask import (
    Blueprint,
    Response,
    abort,
    current_app,
    flash,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    url_for,
)
from flask_babel import gettext as _
from flask_babel import ngettext
from flask_login import current_user, login_required

from app import db, log_event, track_event
from app.models import (
    Activity,
    Client,
    ExpenseCategory,
    ExtraGood,
    KanbanColumn,
    Project,
    ProjectAttachment,
    ProjectCost,
    RateOverride,
    RecurringProjectCost,
    Task,
    TimeEntry,
    User,
    UserFavoriteProject,
)
from app.services import ProjectService
from app.utils.db import safe_commit
from app.utils.error_handling import DEFAULT_CLIENT_ERROR, client_error_payload, client_error_response, safe_log
from app.utils.invoice_currency import currency_form_context, posted_currency
from app.utils.permissions import admin_or_permission_required, permission_required
from app.utils.posthog_funnels import (
    track_onboarding_first_project,
    track_project_setup_basic_info,
    track_project_setup_billing_configured,
    track_project_setup_completed,
    track_project_setup_started,
)
from app.utils.safe_redirect import safe_redirect, safe_redirect_target
from app.utils.spreadsheet_safe import csv_writer
from app.utils.timezone import convert_app_datetime_to_user

_project_service = ProjectService()


def _require_project_access(project_id):
    """Abort 403 if the current user cannot access the given project."""
    from app.utils.scope_filter import user_can_access_project

    if not user_can_access_project(current_user, project_id):
        abort(403)


projects_bp = Blueprint("projects", __name__)


@projects_bp.route("/projects")
@login_required
def list_projects():
    """List all projects - REFACTORED to use service layer with eager loading"""
    # Track page view
    from app import track_page_view

    track_page_view("projects_list")

    from app.services import ProjectService

    page = request.args.get("page", 1, type=int)
    # Default to "all" if no status is provided (to show all projects)
    # This allows search to work across all projects by default
    status = request.args.get("status", "all")
    # Handle "all" status - pass None to service to show all statuses
    status_param = None if (status == "all" or not status) else status
    client_name = request.args.get("client", "").strip()
    client_id = request.args.get("client_id", type=int)

    # Enforce locked client (if configured)
    try:
        from app.utils.client_lock import get_locked_client

        locked_client = get_locked_client()
        if locked_client:
            client_name = locked_client.name
            client_id = locked_client.id
    except Exception as e:
        safe_log(current_app.logger, "debug", "Could not get locked client: %s", e)
    search = request.args.get("search", "").strip()
    favorites_only = request.args.get("favorites", "").lower() == "true"

    # Get custom field filters
    # Format: custom_field_<field_key>=value
    client_custom_field = {}
    from app.services.custom_field_service import CustomFieldService

    active_definitions = CustomFieldService().get_definitions("project")
    for definition in active_definitions:
        field_value = request.args.get(f"custom_field_{definition.field_key}", "").strip()
        if field_value:
            client_custom_field[definition.field_key] = field_value

    # Debug logging
    current_app.logger.debug(
        f"Projects list filters - search: '{search}', status: '{status}', client: '{client_name}', client_id: {client_id}, custom_fields: {client_custom_field}, favorites: {favorites_only}"
    )

    project_service = ProjectService()

    from app.utils.scope_filter import apply_client_scope_to_model, get_allowed_project_ids

    scope_project_ids = get_allowed_project_ids(current_user)

    # Use service layer to get projects (prevents N+1 queries)
    result = project_service.list_projects(
        status=status_param,
        client_name=client_name if client_name else None,
        client_id=client_id,
        client_custom_field=client_custom_field if client_custom_field else None,
        search=search if search else None,
        favorites_only=favorites_only,
        user_id=current_user.id if favorites_only else None,
        page=page,
        per_page=20,
        scope_project_ids=scope_project_ids,
    )

    # Get user's favorite project IDs for quick lookup in template
    from app.models.user_favorite_project import UserFavoriteProject

    favorite_project_ids = set(
        fav_id
        for (fav_id,) in db.session.query(UserFavoriteProject.project_id).filter_by(user_id=current_user.id).all()
    )

    # Get clients for filter dropdown (scoped for subcontractors)
    clients_query = Client.query.filter_by(status="active").order_by(Client.name)
    scope = apply_client_scope_to_model(Client, current_user)
    if scope is not None:
        clients_query = clients_query.filter(scope)
    clients = clients_query.all()
    only_one_client = len(clients) == 1
    single_client = clients[0] if only_one_client else None
    client_list = [c.name for c in clients]

    # Get custom field definitions for filter UI
    from app.services.custom_field_service import CustomFieldService

    custom_field_definitions = CustomFieldService().get_definitions("project")

    # Filter params for pagination links (page is added by pagination_nav)
    pagination_url_params = {}
    if search:
        pagination_url_params["search"] = search
    if status:
        pagination_url_params["status"] = status
    if client_name:
        pagination_url_params["client"] = client_name
    if favorites_only:
        pagination_url_params["favorites"] = "true"
    for key, value in client_custom_field.items():
        pagination_url_params[f"custom_field_{key}"] = value

    # Check if this is an AJAX request
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        # Return only the projects list HTML for AJAX requests
        from flask import make_response

        response = make_response(
            render_template(
                "projects/_projects_list.html",
                projects=result["projects"],
                pagination=result["pagination"],
                pagination_url_params=pagination_url_params,
                favorite_project_ids=favorite_project_ids,
                search=search,
                status=status,
            )
        )
        response.headers["Content-Type"] = "text/html; charset=utf-8"
        return response

    return render_template(
        "projects/list.html",
        projects=result["projects"],
        pagination=result["pagination"],
        pagination_url_params=pagination_url_params,
        status=status or "all",  # Ensure status is always set
        search=search,
        clients=client_list,
        only_one_client=only_one_client,
        single_client=single_client,
        favorite_project_ids=favorite_project_ids,
        favorites_only=favorites_only,
        custom_field_definitions=custom_field_definitions,
    )


@projects_bp.route("/projects/export")
@login_required
def export_projects():
    """Export projects to CSV"""
    status = request.args.get("status", "active")
    client_name = request.args.get("client", "").strip()
    search = request.args.get("search", "").strip()
    favorites_only = request.args.get("favorites", "").lower() == "true"

    # Enforce locked client (if configured)
    try:
        from app.utils.client_lock import get_locked_client

        locked_client = get_locked_client()
        if locked_client:
            client_name = locked_client.name
    except Exception as e:
        safe_log(current_app.logger, "debug", "Could not get locked client: %s", e)

    query = Project.query

    # Filter by favorites if requested
    if favorites_only:
        query = query.join(
            UserFavoriteProject,
            db.and_(UserFavoriteProject.project_id == Project.id, UserFavoriteProject.user_id == current_user.id),
        )

    # Filter by status (skip if "all" is selected)
    if status and status != "all":
        if status == "active":
            query = query.filter(Project.status == "active")
        elif status == "archived":
            query = query.filter(Project.status == "archived")
        elif status == "inactive":
            query = query.filter(Project.status == "inactive")

    if client_name:
        query = query.join(Client).filter(Client.name == client_name)

    if search:
        like = f"%{search}%"
        query = query.filter(db.or_(Project.name.ilike(like), Project.description.ilike(like)))

    # Subcontractor scope
    from app.utils.scope_filter import apply_project_scope_to_model

    scope = apply_project_scope_to_model(Project, current_user)
    if scope is not None:
        query = query.filter(scope)

    projects = query.order_by(Project.name).all()

    # Create CSV in memory
    output = io.StringIO()
    writer = csv_writer(output)

    # Write header
    writer.writerow(
        [
            "ID",
            "Name",
            "Code",
            "Client",
            "Description",
            "Status",
            "Billable",
            "Hourly Rate",
            "Budget Amount",
            "Budget Threshold %",
            "Estimated Hours",
            "Billing Reference",
            "Created At",
            "Updated At",
        ]
    )

    # Write project data
    for project in projects:
        writer.writerow(
            [
                project.id,
                project.name,
                project.code or "",
                project.client if project.client else "",
                project.description or "",
                project.status,
                "Yes" if project.billable else "No",
                project.hourly_rate or "",
                project.budget_amount or "",
                project.budget_threshold_percent or "",
                project.estimated_hours or "",
                project.billing_ref or "",
                (
                    convert_app_datetime_to_user(project.created_at, user=current_user).strftime("%Y-%m-%d %H:%M:%S")
                    if project.created_at
                    else ""
                ),
                (
                    convert_app_datetime_to_user(project.updated_at, user=current_user).strftime("%Y-%m-%d %H:%M:%S")
                    if hasattr(project, "updated_at") and project.updated_at
                    else ""
                ),
            ]
        )

    # Create response
    output.seek(0)
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={
            "Content-Disposition": f'attachment; filename=projects_export_{datetime.now().strftime("%Y%m%d_%H%M%S")}.csv'
        },
    )


@projects_bp.route("/projects/create", methods=["GET", "POST"])
@login_required
@admin_or_permission_required("create_projects")
def create_project():
    """Create a new project"""
    from app.utils.client_lock import get_locked_client_id
    from app.utils.scope_filter import get_active_clients_for_user

    clients = get_active_clients_for_user(current_user)
    only_one_client = len(clients) == 1
    single_client = clients[0] if only_one_client else None

    # Detect AJAX/JSON request while preserving classic form behavior
    try:
        is_classic_form = request.mimetype in ("application/x-www-form-urlencoded", "multipart/form-data")
    except Exception as e:
        safe_log(current_app.logger, "debug", "Could not get request mimetype: %s", e)
        is_classic_form = False

    try:
        wants_json = (
            request.headers.get("X-Requested-With") == "XMLHttpRequest"
            or request.is_json
            or (
                not is_classic_form
                and (request.accept_mimetypes["application/json"] > request.accept_mimetypes["text/html"])
            )
        )
    except Exception as e:
        safe_log(current_app.logger, "debug", "Could not determine wants_json: %s", e)
        wants_json = False

    # Track project setup started when user opens the form
    if request.method == "GET":
        track_project_setup_started(current_user.id)

    if request.method == "POST":
        from app.utils.validation import sanitize_input

        name = sanitize_input(request.form.get("name", "").strip(), max_length=200)
        client_id = request.form.get("client_id", "").strip()
        locked_id = get_locked_client_id()
        if locked_id:
            client_id = str(locked_id)
        description = sanitize_input(request.form.get("description", "").strip(), max_length=2000)
        billable = request.form.get("billable") == "on"
        hourly_rate = request.form.get("hourly_rate", "").strip()
        billing_ref = sanitize_input(request.form.get("billing_ref", "").strip(), max_length=100)
        # Budgets
        budget_amount_raw = request.form.get("budget_amount", "").strip()
        budget_threshold_raw = request.form.get("budget_threshold_percent", "").strip()
        code = sanitize_input(request.form.get("code", "").strip(), max_length=50)
        safe_log(
            current_app.logger,
            "info",
            "POST /projects/create user=%s name=%s client_id=%s billable=%s",
            current_user.username,
            name or "<empty>",
            client_id or "<empty>",
            billable,
        )

        def _create_form_error(message, status=400):
            if wants_json:
                return jsonify({"error": "validation_error", "messages": [message], "message": message}), status
            flash(message, "error")
            return render_template(
                "projects/create.html", clients=clients, only_one_client=only_one_client, single_client=single_client
            )

        # Validate required fields
        if not name or not client_id:
            safe_log(current_app.logger, "warning", "Validation failed: missing required fields for project creation")
            return _create_form_error(_("Project name and client are required"))

        # Validate hourly rate
        try:
            hourly_rate = Decimal(hourly_rate) if hourly_rate else None
        except ValueError:
            return _create_form_error(_("Invalid hourly rate format"))

        # Validate budgets
        budget_amount = None
        budget_threshold_percent = None
        if budget_amount_raw:
            try:
                budget_amount = Decimal(budget_amount_raw)
                if budget_amount < 0:
                    raise ValueError("Budget cannot be negative")
            except Exception:
                return _create_form_error(_("Invalid budget amount"))
        if budget_threshold_raw:
            try:
                budget_threshold_percent = int(budget_threshold_raw)
                if budget_threshold_percent < 0 or budget_threshold_percent > 100:
                    raise ValueError("Invalid threshold")
            except Exception:
                return _create_form_error(_("Invalid budget threshold percent (0-100)"))

        # Normalize code
        normalized_code = code.upper() if code else None

        # Use service layer to create project
        from app.services import ProjectService

        project_service = ProjectService()

        result = project_service.create_project(
            name=name,
            client_id=int(client_id),
            created_by=current_user.id,
            description=description if description else None,
            billable=billable,
            hourly_rate=float(hourly_rate) if hourly_rate else None,
            code=normalized_code,
            budget_amount=float(budget_amount) if budget_amount else None,
            budget_threshold_percent=budget_threshold_percent or 80,
            billing_ref=billing_ref if billing_ref else None,
        )

        if not result.get("success"):
            return _create_form_error(_(result.get("message", "Could not create project")))

        project = result["project"]

        # Gantt color (hex e.g. #3b82f6)
        color_val = request.form.get("color", "").strip()
        if color_val and re.match(r"^#[0-9A-Fa-f]{6}$", color_val):
            project.color = color_val
        elif color_val == "":
            project.color = None

        from app.services.custom_field_service import CustomFieldService

        cf_service = CustomFieldService()
        missing_label = cf_service.apply_from_form(project, "project", request.form)
        if missing_label and not wants_json:
            flash(_("Custom field '%(field)s' is required", field=missing_label), "error")
            return render_template(
                "projects/create.html",
                clients=clients,
                only_one_client=only_one_client,
                single_client=single_client,
                custom_field_definitions=cf_service.get_definitions("project"),
            )

        # Persist color and/or custom fields
        if not safe_commit("create_project_custom_fields_and_color", {"project_id": project.id}):
            if wants_json:
                return (
                    jsonify(
                        {
                            "error": "db_error",
                            "message": _("Could not save project due to a database error"),
                        }
                    ),
                    500,
                )
            flash(_("Could not save project due to a database error"), "error")
            return render_template(
                "projects/create.html",
                clients=clients,
                only_one_client=only_one_client,
                single_client=single_client,
                custom_field_definitions=CustomFieldService().get_definitions("project"),
            )

        # Track project created event
        log_event(
            "project.created",
            user_id=current_user.id,
            project_id=project.id,
            project_name=name,
            has_client=bool(client_id),
        )
        track_event(
            current_user.id,
            "project.created",
            {"project_id": project.id, "project_name": name, "has_client": bool(client_id), "billable": billable},
        )

        # Track project setup funnel steps
        track_project_setup_basic_info(
            current_user.id, {"has_description": bool(description), "has_code": bool(code), "billable": billable}
        )

        if hourly_rate or billing_ref or budget_amount:
            track_project_setup_billing_configured(
                current_user.id,
                {
                    "has_hourly_rate": bool(hourly_rate),
                    "has_billing_ref": bool(billing_ref),
                    "has_budget": bool(budget_amount),
                },
            )

        track_project_setup_completed(
            current_user.id, {"project_id": project.id, "billable": billable, "has_budget": bool(budget_amount)}
        )

        # Check if this is user's first project (onboarding milestone)
        # Count projects this user has created or has time entries for
        from sqlalchemy import func, or_

        project_count = (
            db.session.query(func.count(Project.id.distinct()))
            .join(TimeEntry, TimeEntry.project_id == Project.id, isouter=True)
            .filter(
                or_(TimeEntry.user_id == current_user.id, Project.id == project.id)  # Include the just-created project
            )
            .scalar()
            or 0
        )

        if project_count == 1:
            track_onboarding_first_project(
                current_user.id,
                {
                    "project_name_length": len(name),
                    "has_description": bool(description),
                    "billable": billable,
                    "has_budget": bool(budget_amount),
                },
            )

        # Log activity
        # NOTE: Project.client is a backward-compatibility property that returns a *string*.
        # The actual relationship is Project.client_obj (via Client.projects backref).
        client_name = project.client_obj.name if getattr(project, "client_obj", None) else project.client
        Activity.log(
            user_id=current_user.id,
            action="created",
            entity_type="project",
            entity_id=project.id,
            entity_name=project.name,
            description=f'Created project "{project.name}" for {client_name}',
            ip_address=request.remote_addr,
            user_agent=request.headers.get("User-Agent"),
        )

        try:
            from app.services.gamification_service import GamificationService, flash_awarded_badges

            awarded = GamificationService().check_and_award_badges(
                current_user.id, "project_created", {"project_id": project.id}
            )
            if not wants_json:
                flash_awarded_badges(awarded)
        except Exception:
            current_app.logger.debug("Gamification project create hook failed", exc_info=True)

        if wants_json:
            return (
                jsonify(
                    {
                        "id": project.id,
                        "name": project.name,
                        "client_id": project.client_id,
                        "billable": project.billable,
                    }
                ),
                201,
            )

        flash(_('Project "%(name)s" created successfully', name=name), "success")
        return redirect(url_for("projects.view_project", project_id=project.id))

    from app.services.custom_field_service import CustomFieldService

    custom_field_definitions = CustomFieldService().get_definitions("project")
    return render_template(
        "projects/create.html",
        clients=clients,
        only_one_client=only_one_client,
        single_client=single_client,
        custom_field_definitions=custom_field_definitions,
    )


@projects_bp.route("/projects/<int:project_id>")
@login_required
def view_project(project_id):
    """View project details and time entries - REFACTORED to use service layer with eager loading"""
    from app.utils.scope_filter import user_can_access_project

    if not user_can_access_project(current_user, project_id):
        from flask import abort

        abort(403)

    from app.services import ProjectService

    page = request.args.get("page", 1, type=int)
    project_service = ProjectService()

    # Get all project view data using service layer (prevents N+1 queries)
    result = project_service.get_project_view_data(
        project_id=project_id, time_entries_page=page, time_entries_per_page=50
    )

    if not result.get("success"):
        flash(_("Project not found"), "error")
        return redirect(url_for("projects.list_projects"))

    # Get custom field definitions and link templates
    from sqlalchemy.exc import ProgrammingError

    from app.models import LinkTemplate, Milestone
    from app.services.custom_field_service import CustomFieldService

    cf_service = CustomFieldService()
    custom_field_definitions_by_key = CustomFieldService.definitions_by_key(cf_service.get_definitions("project"))

    link_templates_by_field = {}
    try:
        for template in LinkTemplate.get_active_templates():
            link_templates_by_field[template.field_key] = template
    except ProgrammingError as e:
        if "does not exist" in str(e.orig) or "relation" in str(e.orig).lower():
            current_app.logger.warning("link_templates table does not exist. Run migration: flask db upgrade")
            link_templates_by_field = {}
        else:
            raise

    # Get attachments for this project (if attachments table exists)
    attachments = []
    try:
        attachments = ProjectAttachment.get_project_attachments(project_id)
    except ProgrammingError as e:
        # Handle case where project_attachments table doesn't exist (migration not run)
        if "does not exist" in str(e.orig) or "relation" in str(e.orig).lower():
            current_app.logger.warning("project_attachments table does not exist. Run migration: flask db upgrade")
            attachments = []
        else:
            raise
    except Exception as e:
        # Handle any other errors gracefully
        current_app.logger.warning(f"Could not load attachments for project {project_id}: {e}")
        attachments = []

    # Precompute budget status for template (business rule: over/critical/warning/healthy)
    project = result["project"]
    budget_status = None
    if project.budget_amount and float(project.budget_amount) > 0:
        consumed = float(project.budget_consumed_amount or 0)
        budget_amt = float(project.budget_amount)
        pct = consumed / budget_amt * 100
        threshold = int(project.budget_threshold_percent or 80)
        if pct >= 100:
            budget_status = "over"
        elif pct >= threshold:
            budget_status = "critical"
        elif pct >= (threshold * 0.8):
            budget_status = "warning"
        else:
            budget_status = "healthy"

    # Prevent browser caching of kanban board
    response = render_template(
        "projects/view.html",
        project=project,
        entries=result["time_entries_pagination"].items,
        pagination=result["time_entries_pagination"],
        tasks=result["tasks"],
        user_totals=result["user_totals"],
        comments=result["comments"],
        recent_costs=result["recent_costs"],
        total_costs_count=result["total_costs_count"],
        kanban_columns=result["kanban_columns"],
        custom_field_definitions_by_key=custom_field_definitions_by_key,
        link_templates_by_field=link_templates_by_field,
        attachments=attachments,
        budget_status=budget_status,
        milestones=Milestone.query.filter_by(project_id=project.id)
        .order_by(Milestone.due_date.asc().nullslast(), Milestone.name)
        .all(),
    )
    resp = make_response(response)
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp


@projects_bp.route("/projects/<int:project_id>/dashboard")
@login_required
def project_dashboard(project_id):
    """Project dashboard with comprehensive analytics and visualizations"""
    _require_project_access(project_id)
    project = Project.query.get_or_404(project_id)

    # Track page view
    from app import track_page_view

    track_page_view("project_dashboard")

    # Get time period filter (default to all time)
    from datetime import datetime, timedelta

    period = request.args.get("period", "all")
    start_date = None
    end_date = None

    if period == "week":
        start_date = datetime.now() - timedelta(days=7)
    elif period == "month":
        start_date = datetime.now() - timedelta(days=30)
    elif period == "3months":
        start_date = datetime.now() - timedelta(days=90)
    elif period == "year":
        start_date = datetime.now() - timedelta(days=365)

    # === Budget vs Actual ===
    budget_data = {
        "budget_amount": float(project.budget_amount) if project.budget_amount else 0,
        "consumed_amount": project.budget_consumed_amount,
        "remaining_amount": float(project.budget_amount or 0) - project.budget_consumed_amount,
        "percentage": (
            round((project.budget_consumed_amount / float(project.budget_amount or 1)) * 100, 1)
            if project.budget_amount
            else 0
        ),
        "threshold_exceeded": project.budget_threshold_exceeded,
        "estimated_hours": project.estimated_hours or 0,
        "actual_hours": project.actual_hours,
        "remaining_hours": (project.estimated_hours or 0) - project.actual_hours,
        "hours_percentage": (
            round((project.actual_hours / (project.estimated_hours or 1)) * 100, 1) if project.estimated_hours else 0
        ),
    }

    # === Task Statistics ===
    all_tasks = project.tasks.all()
    task_stats = {
        "total": len(all_tasks),
        "by_status": {},
        "completed": 0,
        "in_progress": 0,
        "todo": 0,
        "completion_rate": 0,
        "overdue": 0,
    }

    for task in all_tasks:
        status = task.status
        task_stats["by_status"][status] = task_stats["by_status"].get(status, 0) + 1
        if status == "done":
            task_stats["completed"] += 1
        elif status == "in_progress":
            task_stats["in_progress"] += 1
        elif status == "todo":
            task_stats["todo"] += 1
        if task.is_overdue:
            task_stats["overdue"] += 1

    if task_stats["total"] > 0:
        task_stats["completion_rate"] = round((task_stats["completed"] / task_stats["total"]) * 100, 1)

    # === Team Member Contributions ===
    user_totals = project.get_user_totals(start_date=start_date, end_date=end_date)

    # Get time entries per user with additional stats
    from app.models import User

    team_contributions = []
    for user_data in user_totals:
        username = user_data["username"]
        total_hours = user_data["total_hours"]

        # Get user object
        user = User.query.filter(db.or_(User.username == username, User.full_name == username)).first()

        if user:
            # Count entries for this user
            entry_count = project.time_entries.filter(TimeEntry.user_id == user.id, TimeEntry.end_time.isnot(None))
            if start_date:
                entry_count = entry_count.filter(TimeEntry.start_time >= start_date)
            if end_date:
                entry_count = entry_count.filter(TimeEntry.start_time <= end_date)
            entry_count = entry_count.count()

            # Count tasks assigned to this user
            from app.models import TaskAssignee

            task_count = (
                project.tasks.join(TaskAssignee, TaskAssignee.task_id == Task.id)
                .filter(TaskAssignee.user_id == user.id)
                .count()
            )
            team_contributions.append(
                {
                    "username": username,
                    "total_hours": total_hours,
                    "entry_count": entry_count,
                    "task_count": task_count,
                    "percentage": round((total_hours / project.total_hours * 100), 1) if project.total_hours > 0 else 0,
                }
            )

    # Sort by total hours descending
    team_contributions.sort(key=lambda x: x["total_hours"], reverse=True)

    # === Recent Activity ===
    recent_activities = (
        Activity.query.filter(
            Activity.entity_type.in_(["project", "task", "time_entry"]),
            db.or_(
                Activity.entity_id == project_id,
                db.and_(Activity.entity_type == "task", Activity.entity_id.in_([t.id for t in all_tasks])),
            ),
        )
        .order_by(Activity.created_at.desc())
        .limit(20)
        .all()
    )

    # Filter to only project-related activities
    project_activities = []
    for activity in recent_activities:
        if activity.entity_type == "project" and activity.entity_id == project_id:
            project_activities.append(activity)
        elif activity.entity_type == "task":
            # Check if task belongs to this project
            task = Task.query.get(activity.entity_id)
            if task and task.project_id == project_id:
                project_activities.append(activity)

    # === Time Tracking Timeline (last 30 days) ===
    from sqlalchemy import func

    timeline_data = []
    if start_date or period != "all":
        timeline_start = start_date or (datetime.now() - timedelta(days=30))

        # Group time entries by date
        daily_hours = (
            db.session.query(
                func.date(TimeEntry.start_time).label("date"),
                func.sum(TimeEntry.duration_seconds).label("total_seconds"),
            )
            .filter(
                TimeEntry.project_id == project_id,
                TimeEntry.end_time.isnot(None),
                TimeEntry.start_time >= timeline_start,
            )
            .group_by(func.date(TimeEntry.start_time))
            .order_by("date")
            .all()
        )

        timeline_data = [
            {"date": str(date), "hours": round(total_seconds / 3600, 2)} for date, total_seconds in daily_hours
        ]

    # === Cost Breakdown ===
    cost_data = {"total_costs": project.total_costs, "billable_costs": project.total_billable_costs, "by_category": {}}

    if hasattr(ProjectCost, "get_costs_by_category"):
        cost_breakdown = ProjectCost.get_costs_by_category(project_id, start_date, end_date)
        cost_data["by_category"] = cost_breakdown

    return render_template(
        "projects/dashboard.html",
        project=project,
        budget_data=budget_data,
        task_stats=task_stats,
        team_contributions=team_contributions,
        recent_activities=project_activities[:10],
        timeline_data=timeline_data,
        cost_data=cost_data,
        period=period,
    )


@projects_bp.route("/projects/<int:project_id>/time-entries-overview")
@login_required
def project_time_entries_overview(project_id):
    """Per-project chronological time entries overview with date filters."""
    from datetime import datetime

    from sqlalchemy.orm import joinedload

    _require_project_access(project_id)
    project = Project.query.get_or_404(project_id)

    start_date = (request.args.get("start_date") or "").strip()
    end_date = (request.args.get("end_date") or "").strip()

    query = (
        TimeEntry.query.options(joinedload(TimeEntry.user), joinedload(TimeEntry.task))
        .filter(TimeEntry.project_id == project_id, TimeEntry.end_time.isnot(None))
        .order_by(TimeEntry.start_time.asc())
    )

    # Apply date range filters (inclusive)
    if start_date:
        try:
            start_dt = datetime.strptime(start_date, "%Y-%m-%d")
            query = query.filter(TimeEntry.start_time >= start_dt)
        except ValueError:
            start_date = ""

    if end_date:
        try:
            end_dt = datetime.strptime(end_date, "%Y-%m-%d").replace(hour=23, minute=59, second=59)
            query = query.filter(TimeEntry.start_time <= end_dt)
        except ValueError:
            end_date = ""

    entries = query.all()

    # Group by local date of start_time (stored as naive local)
    grouped = []
    current_date = None
    current_bucket = None
    for entry in entries:
        entry_date = entry.start_time.date() if entry.start_time else None
        if entry_date != current_date:
            current_date = entry_date
            current_bucket = {"date": current_date, "entries": [], "total_hours": 0.0}
            grouped.append(current_bucket)
        current_bucket["entries"].append(entry)
        current_bucket["total_hours"] += float(entry.duration_hours or 0)

    total_hours = round(sum(float(e.duration_hours or 0) for e in entries), 2)

    return render_template(
        "projects/time_entries_overview.html",
        project=project,
        grouped=grouped,
        total_hours=total_hours,
        start_date=start_date,
        end_date=end_date,
        total_entries=len(entries),
    )


@projects_bp.route("/projects/<int:project_id>/edit", methods=["GET", "POST"])
@login_required
@admin_or_permission_required("edit_projects", "edit_all_projects", "edit_own_projects")
def edit_project(project_id):
    """Edit project details"""
    from flask import abort

    from app.utils.client_lock import get_locked_client_id
    from app.utils.permissions import user_can_edit_project
    from app.utils.scope_filter import apply_client_scope_to_model, user_can_access_project

    project = Project.query.get_or_404(project_id)
    if not user_can_access_project(current_user, project_id):
        abort(403)
    if not user_can_edit_project(current_user, project):
        abort(403)

    clients_query = Client.query.filter_by(status="active").order_by(Client.name)
    scope = apply_client_scope_to_model(Client, current_user)
    if scope is not None:
        clients_query = clients_query.filter(scope)
    clients = clients_query.all()
    only_one_client = len(clients) == 1
    single_client = clients[0] if only_one_client else None

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        client_id = request.form.get("client_id", "").strip()
        locked_id = get_locked_client_id()
        if locked_id:
            client_id = str(locked_id)
        description = request.form.get("description", "").strip()
        billable = request.form.get("billable") == "on"
        hourly_rate = request.form.get("hourly_rate", "").strip()
        billing_ref = request.form.get("billing_ref", "").strip()
        code = request.form.get("code", "").strip()
        budget_amount_raw = request.form.get("budget_amount", "").strip()
        budget_threshold_raw = request.form.get("budget_threshold_percent", "").strip()

        # Validate required fields
        if not name or not client_id:
            flash(_("Project name and client are required"), "error")
            return render_template(
                "projects/edit.html",
                project=project,
                clients=clients,
                only_one_client=only_one_client,
                single_client=single_client,
            )

        # Validate hourly rate
        try:
            hourly_rate = Decimal(hourly_rate) if hourly_rate else None
        except ValueError:
            flash(_("Invalid hourly rate format"), "error")
            return render_template(
                "projects/edit.html",
                project=project,
                clients=clients,
                only_one_client=only_one_client,
                single_client=single_client,
            )

        # Validate budgets
        budget_amount = None
        if budget_amount_raw:
            try:
                budget_amount = Decimal(budget_amount_raw)
                if budget_amount < 0:
                    raise ValueError("Budget cannot be negative")
            except Exception:
                flash(_("Invalid budget amount"), "error")
                return render_template(
                    "projects/edit.html",
                    project=project,
                    clients=clients,
                    only_one_client=only_one_client,
                    single_client=single_client,
                )
        budget_threshold_percent = project.budget_threshold_percent or 80
        if budget_threshold_raw:
            try:
                budget_threshold_percent = int(budget_threshold_raw)
                if budget_threshold_percent < 0 or budget_threshold_percent > 100:
                    raise ValueError("Invalid threshold")
            except Exception:
                flash(_("Invalid budget threshold percent (0-100)"), "error")
                return render_template(
                    "projects/edit.html",
                    project=project,
                    clients=clients,
                    only_one_client=only_one_client,
                    single_client=single_client,
                )

        # Normalize code
        normalized_code = code.upper().strip() if code else None

        # Use service layer to update project
        from app.services import ProjectService

        project_service = ProjectService()

        result = project_service.update_project(
            project_id=project.id,
            user_id=current_user.id,
            name=name,
            client_id=int(client_id),
            description=description if description else None,
            billable=billable,
            hourly_rate=float(hourly_rate) if hourly_rate else None,
            code=normalized_code,
            budget_amount=float(budget_amount) if budget_amount else None,
            budget_threshold_percent=budget_threshold_percent,
            billing_ref=billing_ref if billing_ref else None,
        )

        if not result.get("success"):
            flash(_(result.get("message", "Could not update project")), "error")
            return render_template(
                "projects/edit.html",
                project=project,
                clients=clients,
                only_one_client=only_one_client,
                single_client=single_client,
            )

        project = result["project"]

        # Gantt color (hex e.g. #3b82f6)
        color_val = request.form.get("color", "").strip()
        if color_val and re.match(r"^#[0-9A-Fa-f]{6}$", color_val):
            project.color = color_val
        elif color_val == "":
            project.color = None

        from app.services.custom_field_service import CustomFieldService

        cf_service = CustomFieldService()
        missing_label = cf_service.apply_from_form(project, "project", request.form)
        if missing_label:
            flash(_("Custom field '%(field)s' is required", field=missing_label), "error")
            return render_template(
                "projects/edit.html",
                project=project,
                clients=clients,
                only_one_client=only_one_client,
                single_client=single_client,
                custom_field_definitions=cf_service.get_definitions("project"),
            )

        # Commit custom fields and color changes
        if not safe_commit("update_project_custom_fields_and_color", {"project_id": project.id}):
            flash(_("Could not update project due to a database error"), "error")
            return render_template(
                "projects/edit.html",
                project=project,
                clients=clients,
                custom_field_definitions=cf_service.get_definitions("project"),
            )

        # Log activity
        Activity.log(
            user_id=current_user.id,
            action="updated",
            entity_type="project",
            entity_id=project.id,
            entity_name=project.name,
            description=f'Updated project "{project.name}"',
            ip_address=request.remote_addr,
            user_agent=request.headers.get("User-Agent"),
        )

        flash(_('Project "%(name)s" updated successfully', name=name), "success")
        return redirect(url_for("projects.view_project", project_id=project.id))

    from app.services.custom_field_service import CustomFieldService

    custom_field_definitions = CustomFieldService().get_definitions("project")
    return render_template(
        "projects/edit.html",
        project=project,
        clients=clients,
        only_one_client=only_one_client,
        single_client=single_client,
        custom_field_definitions=custom_field_definitions,
    )


@projects_bp.route("/projects/<int:project_id>/archive", methods=["GET", "POST"])
@login_required
def archive_project(project_id):
    """Archive a project with optional reason"""
    _require_project_access(project_id)
    project = Project.query.get_or_404(project_id)

    # Check permissions
    if not current_user.is_admin and not current_user.has_permission("archive_projects"):
        flash(_("You do not have permission to archive projects"), "error")
        return redirect(url_for("projects.view_project", project_id=project_id))

    if request.method == "GET":
        # Show archive form
        return render_template("projects/archive.html", project=project)

    if project.status == "archived":
        flash(_("Project is already archived"), "info")
    else:
        reason = request.form.get("reason", "").strip()
        project.archive(user_id=current_user.id, reason=reason if reason else None)

        # Log the archiving
        log_event("project.archived", user_id=current_user.id, project_id=project.id, reason=reason if reason else None)
        track_event(current_user.id, "project.archived", {"project_id": project.id, "has_reason": bool(reason)})

        # Log activity
        Activity.log(
            user_id=current_user.id,
            action="archived",
            entity_type="project",
            entity_id=project.id,
            entity_name=project.name,
            description=f'Archived project "{project.name}"' + (f": {reason}" if reason else ""),
            ip_address=request.remote_addr,
            user_agent=request.headers.get("User-Agent"),
        )

        try:
            from app.services.gamification_service import GamificationService, flash_awarded_badges

            awarded = GamificationService().check_and_award_badges(
                current_user.id, "project_archived", {"project_id": project.id}
            )
            flash_awarded_badges(awarded)
        except Exception:
            current_app.logger.debug("Gamification project archive hook failed", exc_info=True)

        flash(_('Project "%(name)s" archived successfully', name=project.name), "success")

    return redirect(url_for("projects.list_projects", status="archived"))


@projects_bp.route("/projects/<int:project_id>/unarchive", methods=["POST"])
@login_required
def unarchive_project(project_id):
    """Unarchive a project"""
    _require_project_access(project_id)
    project = Project.query.get_or_404(project_id)

    # Check permissions
    if not current_user.is_admin and not current_user.has_permission("archive_projects"):
        flash(_("You do not have permission to unarchive projects"), "error")
        return redirect(url_for("projects.view_project", project_id=project_id))

    if project.status == "active":
        flash(_("Project is already active"), "info")
    else:
        project.unarchive()

        # Log the unarchiving
        log_event("project.unarchived", user_id=current_user.id, project_id=project.id)
        track_event(current_user.id, "project.unarchived", {"project_id": project.id})

        # Log activity
        Activity.log(
            user_id=current_user.id,
            action="unarchived",
            entity_type="project",
            entity_id=project.id,
            entity_name=project.name,
            description=f'Unarchived project "{project.name}"',
            ip_address=request.remote_addr,
            user_agent=request.headers.get("User-Agent"),
        )

        flash(_('Project "%(name)s" unarchived successfully', name=project.name), "success")

    return redirect(url_for("projects.list_projects"))


@projects_bp.route("/projects/<int:project_id>/deactivate", methods=["POST"])
@login_required
def deactivate_project(project_id):
    """Mark a project as inactive"""
    from flask import abort

    project = Project.query.get_or_404(project_id)

    # Check permissions
    from app.utils.permissions import user_can_edit_project
    from app.utils.scope_filter import user_can_access_project

    if not user_can_access_project(current_user, project_id):
        abort(403)
    if not user_can_edit_project(current_user, project):
        flash(_("You do not have permission to deactivate projects"), "error")
        return redirect(url_for("projects.view_project", project_id=project_id))

    if project.status == "inactive":
        flash(_("Project is already inactive"), "info")
    else:
        project.deactivate()
        # Log project deactivation
        log_event("project.deactivated", user_id=current_user.id, project_id=project.id)
        track_event(current_user.id, "project.deactivated", {"project_id": project.id})
        flash(_('Project "%(name)s" marked as inactive', name=project.name), "success")

    return redirect(url_for("projects.list_projects"))


@projects_bp.route("/projects/<int:project_id>/activate", methods=["POST"])
@login_required
def activate_project(project_id):
    """Activate a project"""
    project = Project.query.get_or_404(project_id)

    # Check permissions
    from flask import abort

    from app.utils.permissions import user_can_edit_project
    from app.utils.scope_filter import user_can_access_project

    if not user_can_access_project(current_user, project_id):
        abort(403)
    if not user_can_edit_project(current_user, project):
        flash(_("You do not have permission to activate projects"), "error")
        return redirect(url_for("projects.view_project", project_id=project_id))

    if project.status == "active":
        flash(_("Project is already active"), "info")
    else:
        project.activate()
        # Log project activation
        log_event("project.activated", user_id=current_user.id, project_id=project.id)
        track_event(current_user.id, "project.activated", {"project_id": project.id})
        flash(_('Project "%(name)s" activated successfully', name=project.name), "success")

    return redirect(url_for("projects.list_projects"))


@projects_bp.route("/projects/<int:project_id>/delete", methods=["POST"])
@login_required
@admin_or_permission_required("delete_projects", "delete_all_projects", "delete_own_projects")
def delete_project(project_id):
    """Delete a project (only if no time entries exist)"""
    from flask import abort

    from app.utils.permissions import user_can_delete_project
    from app.utils.scope_filter import user_can_access_project

    project = Project.query.get_or_404(project_id)
    if not user_can_access_project(current_user, project_id):
        abort(403)
    if not user_can_delete_project(current_user, project):
        abort(403)

    # Check if project has time entries
    if project.time_entries.count() > 0:
        flash(_("Cannot delete project with existing time entries"), "error")
        return redirect(url_for("projects.view_project", project_id=project_id))

    project_name = project.name
    project_id_copy = project.id

    # Log activity before deletion
    Activity.log(
        user_id=current_user.id,
        action="deleted",
        entity_type="project",
        entity_id=project_id_copy,
        entity_name=project_name,
        description=f'Deleted project "{project_name}"',
        ip_address=request.remote_addr,
        user_agent=request.headers.get("User-Agent"),
    )

    db.session.delete(project)
    if not safe_commit("delete_project", {"project_id": project_id_copy}):
        flash(_("Could not delete project due to a database error. Please check server logs."), "error")
        return redirect(url_for("projects.view_project", project_id=project_id_copy))

    flash(_('Project "%(name)s" deleted successfully', name=project_name), "success")
    return redirect(url_for("projects.list_projects"))


@projects_bp.route("/projects/bulk-delete", methods=["POST"])
@login_required
def bulk_delete_projects():
    """Delete multiple projects at once"""
    # Check permissions
    from app.utils.permissions import user_can_delete_project, user_has_any_project_delete_permission

    if not user_has_any_project_delete_permission(current_user):
        flash(_("You do not have permission to delete projects"), "error")
        return redirect(url_for("projects.list_projects"))

    project_ids = request.form.getlist("project_ids[]")

    if not project_ids:
        flash(_("No projects selected for deletion"), "warning")
        return redirect(url_for("projects.list_projects"))

    deleted_count = 0
    skipped_count = 0
    errors = []

    for project_id_str in project_ids:
        try:
            project_id = int(project_id_str)
            project = _project_service.get_by_id(project_id)

            if not project:
                continue

            if not user_can_delete_project(current_user, project):
                skipped_count += 1
                errors.append(f"'{project.name}': Permission denied")
                continue

            # Check for time entries
            if project.time_entries.count() > 0:
                skipped_count += 1
                errors.append(f"'{project.name}': Has time entries")
                continue

            # Delete the project
            project_id_for_log = project.id
            project_name = project.name

            db.session.delete(project)
            deleted_count += 1

            # Log the deletion
            log_event("project.deleted", user_id=current_user.id, project_id=project_id_for_log)
            track_event(current_user.id, "project.deleted", {"project_id": project_id_for_log})

        except Exception as e:
            skipped_count += 1
            errors.append(f"ID {project_id_str}: {str(e)}")

    # Commit all deletions
    if deleted_count > 0:
        if not safe_commit("bulk_delete_projects", {"count": deleted_count}):
            flash(_("Could not delete projects due to a database error. Please check server logs."), "error")
            return redirect(url_for("projects.list_projects"))

    # Show appropriate messages
    if deleted_count > 0:
        flash(
            ngettext("Successfully deleted %(num)d project", "Successfully deleted %(num)d projects", deleted_count),
            "success",
        )

    if skipped_count > 0:
        flash(
            ngettext(
                "Skipped %(num)d project: %(details)s%(suffix)s",
                "Skipped %(num)d projects: %(details)s%(suffix)s",
                skipped_count,
                details=", ".join(errors[:3]),
                suffix="..." if len(errors) > 3 else "",
            ),
            "warning",
        )

    if deleted_count == 0 and skipped_count == 0:
        flash(_("No projects were deleted"), "info")

    return redirect(url_for("projects.list_projects"))


@projects_bp.route("/projects/bulk-status-change", methods=["POST"])
@login_required
def bulk_status_change():
    """Change status for multiple projects at once"""
    # Check permissions
    from app.utils.permissions import user_can_edit_project, user_has_any_project_edit_permission

    if not user_has_any_project_edit_permission(current_user):
        flash(_("You do not have permission to change project status"), "error")
        return redirect(url_for("projects.list_projects"))

    project_ids = request.form.getlist("project_ids[]")
    new_status = request.form.get("new_status", "").strip()
    archive_reason = request.form.get("archive_reason", "").strip() if new_status == "archived" else None

    if not project_ids:
        flash(_("No projects selected"), "warning")
        return redirect(url_for("projects.list_projects"))

    if new_status not in ["active", "inactive", "archived"]:
        flash(_("Invalid status"), "error")
        return redirect(url_for("projects.list_projects"))

    updated_count = 0
    errors = []

    for project_id_str in project_ids:
        try:
            project_id = int(project_id_str)
            project = _project_service.get_by_id(project_id)

            if not project:
                continue

            if not user_can_edit_project(current_user, project):
                errors.append(f"'{project.name}': Permission denied")
                continue

            # Update status based on type
            if new_status == "archived":
                # Use the enhanced archive method
                project.status = "archived"
                project.archived_at = datetime.utcnow()
                project.archived_by = current_user.id
                project.archived_reason = archive_reason if archive_reason else None
                project.updated_at = datetime.utcnow()
                try:
                    from app.services.client_survey_service import ClientSurveyService

                    ClientSurveyService().on_project_closed(project)
                except Exception as survey_exc:
                    current_app.logger.debug("Client survey on project archive skipped: %s", survey_exc)
            elif new_status == "active":
                # Clear archiving metadata when activating
                project.status = "active"
                project.archived_at = None
                project.archived_by = None
                project.archived_reason = None
                project.updated_at = datetime.utcnow()
            else:
                # Just update status for inactive
                project.status = new_status
                project.updated_at = datetime.utcnow()
                if new_status == "inactive":
                    try:
                        from app.services.client_survey_service import ClientSurveyService

                        ClientSurveyService().on_project_closed(project)
                    except Exception as survey_exc:
                        current_app.logger.debug("Client survey on project inactive skipped: %s", survey_exc)
            updated_count += 1

            # Log the status change
            log_event(f"project.status_changed_{new_status}", user_id=current_user.id, project_id=project.id)
            track_event(current_user.id, "project.status_changed", {"project_id": project.id, "new_status": new_status})

            # Log activity
            Activity.log(
                user_id=current_user.id,
                action=f"status_changed_{new_status}",
                entity_type="project",
                entity_id=project.id,
                entity_name=project.name,
                description=f'Changed project "{project.name}" status to {new_status}'
                + (f": {archive_reason}" if new_status == "archived" and archive_reason else ""),
                ip_address=request.remote_addr,
                user_agent=request.headers.get("User-Agent"),
            )

        except Exception as e:
            errors.append(f"ID {project_id_str}: {str(e)}")

    # Commit all changes
    if updated_count > 0:
        if not safe_commit("bulk_status_change_projects", {"count": updated_count, "status": new_status}):
            flash(_("Could not update project status due to a database error. Please check server logs."), "error")
            return redirect(url_for("projects.list_projects"))

    # Show appropriate messages
    status_labels = {"active": _("active"), "inactive": _("inactive"), "archived": _("archived")}
    if updated_count > 0:
        flash(
            ngettext(
                "Successfully marked %(num)d project as %(status)s",
                "Successfully marked %(num)d projects as %(status)s",
                updated_count,
                status=status_labels.get(new_status, new_status),
            ),
            "success",
        )

    if errors:
        flash(
            _(
                "Some projects could not be updated: %(details)s%(suffix)s",
                details=", ".join(errors[:3]),
                suffix="..." if len(errors) > 3 else "",
            ),
            "warning",
        )

    if updated_count == 0:
        flash(_("No projects were updated"), "info")

    return redirect(url_for("projects.list_projects"))


# ===== FAVORITE PROJECTS ROUTES =====


@projects_bp.route("/projects/<int:project_id>/favorite", methods=["POST"])
@login_required
def favorite_project(project_id):
    """Add a project to user's favorites"""
    project = Project.query.get_or_404(project_id)
    _require_project_access(project_id)

    try:
        # Check if already favorited
        if current_user.is_project_favorite(project):
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return jsonify({"success": False, "message": _("Project is already in favorites")}), 200
            flash(_("Project is already in favorites"), "info")
        else:
            # Add to favorites
            current_user.add_favorite_project(project)

            # Log activity
            Activity.log(
                user_id=current_user.id,
                action="favorited",
                entity_type="project",
                entity_id=project.id,
                entity_name=project.name,
                description=f'Added project "{project.name}" to favorites',
                ip_address=request.remote_addr,
                user_agent=request.headers.get("User-Agent"),
            )

            # Track event
            log_event("project.favorited", user_id=current_user.id, project_id=project.id)
            track_event(current_user.id, "project.favorited", {"project_id": project.id})

            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return jsonify({"success": True, "message": _("Project added to favorites")}), 200
            flash(_("Project added to favorites"), "success")
    except Exception as e:
        current_app.logger.error(f"Error favoriting project: {e}")
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"success": False, "message": _("Failed to add project to favorites")}), 500
        flash(_("Failed to add project to favorites"), "error")

    # Redirect back to referrer or project list
    return safe_redirect(request.referrer, allow_absolute_same_host=True, fallback=url_for("projects.list_projects"))


@projects_bp.route("/projects/<int:project_id>/unfavorite", methods=["POST"])
@login_required
def unfavorite_project(project_id):
    """Remove a project from user's favorites"""
    project = Project.query.get_or_404(project_id)
    _require_project_access(project_id)

    try:
        # Check if not favorited
        if not current_user.is_project_favorite(project):
            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return jsonify({"success": False, "message": _("Project is not in favorites")}), 200
            flash(_("Project is not in favorites"), "info")
        else:
            # Remove from favorites
            current_user.remove_favorite_project(project)

            # Log activity
            Activity.log(
                user_id=current_user.id,
                action="unfavorited",
                entity_type="project",
                entity_id=project.id,
                entity_name=project.name,
                description=f'Removed project "{project.name}" from favorites',
                ip_address=request.remote_addr,
                user_agent=request.headers.get("User-Agent"),
            )

            # Track event
            log_event("project.unfavorited", user_id=current_user.id, project_id=project.id)
            track_event(current_user.id, "project.unfavorited", {"project_id": project.id})

            if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return jsonify({"success": True, "message": _("Project removed from favorites")}), 200
            flash(_("Project removed from favorites"), "success")
    except Exception as e:
        current_app.logger.error(f"Error unfavoriting project: {e}")
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"success": False, "message": _("Failed to remove project from favorites")}), 500
        flash(_("Failed to remove project from favorites"), "error")

    # Redirect back to referrer or project list
    return safe_redirect(request.referrer, allow_absolute_same_host=True, fallback=url_for("projects.list_projects"))


# ===== PROJECT COSTS ROUTES =====


def _cost_form_context(record=None):
    """Template context for cost forms: active expense categories and the organization's currencies.

    The record's own category and currency are offered too when they are no longer in use.
    """
    return {
        "expense_categories": ExpenseCategory.get_choices(include_id=getattr(record, "category_id", None)),
        **currency_form_context(record),
    }


def _has_cost_category():
    return bool(request.form.get("category_id", "").strip() or request.form.get("category", "").strip())


def _apply_cost_category(record, current_category_id=None):
    """Set the category on ``record`` from the submitted form. Returns an error message or None.

    The form sends ``category_id``. An inactive category is accepted only when the record already has it.
    A ``category`` string (code or name) is still accepted for older clients.
    """
    category_id = request.form.get("category_id", "").strip()
    if category_id:
        try:
            expense_category = ExpenseCategory.query.get(int(category_id))
        except ValueError:
            expense_category = None
        if expense_category is None or (not expense_category.is_active and expense_category.id != current_category_id):
            return _("Please select a valid category")
        record.set_category(expense_category)
        return None
    return record.set_category_from_input(category=request.form.get("category", ""))


@projects_bp.route("/projects/<int:project_id>/costs")
@login_required
def list_costs(project_id):
    """List all costs for a project"""
    _require_project_access(project_id)
    project = Project.query.get_or_404(project_id)

    # Get filters from query params
    start_date_str = request.args.get("start_date", "")
    end_date_str = request.args.get("end_date", "")
    category = request.args.get("category", "")
    category_id = request.args.get("category_id", type=int)

    start_date = None
    end_date = None

    if start_date_str:
        try:
            start_date = datetime.strptime(start_date_str, "%Y-%m-%d").date()
        except ValueError:
            pass

    if end_date_str:
        try:
            end_date = datetime.strptime(end_date_str, "%Y-%m-%d").date()
        except ValueError:
            pass

    # Get costs
    query = project.costs

    if start_date:
        query = query.filter(ProjectCost.cost_date >= start_date)

    if end_date:
        query = query.filter(ProjectCost.cost_date <= end_date)

    if category_id:
        query = query.filter(ProjectCost.category_id == category_id)
    elif category:
        query = query.filter(ProjectCost.category == category)

    costs = query.order_by(ProjectCost.cost_date.desc()).all()

    # Get category breakdown
    category_breakdown = ProjectCost.get_costs_by_category(project_id, start_date, end_date)

    return render_template(
        "projects/costs.html",
        project=project,
        costs=costs,
        category_breakdown=category_breakdown,
        start_date=start_date_str,
        end_date=end_date_str,
        selected_category=category,
        selected_category_id=category_id,
        expense_categories=ExpenseCategory.query.order_by(ExpenseCategory.name).all(),
    )


@projects_bp.route("/projects/<int:project_id>/costs/add", methods=["GET", "POST"])
@login_required
def add_cost(project_id):
    """Add a new cost to a project"""
    _require_project_access(project_id)
    project = Project.query.get_or_404(project_id)

    if request.method == "POST":
        description = request.form.get("description", "").strip()
        amount = request.form.get("amount", "").strip()
        cost_date_str = request.form.get("cost_date", "").strip()
        billable = request.form.get("billable") == "on"
        notes = request.form.get("notes", "").strip()
        currency_code = posted_currency(request.form)

        # Validate required fields
        if not description or not _has_cost_category() or not amount or not cost_date_str:
            flash(_("Description, category, amount, and date are required"), "error")
            return render_template("projects/add_cost.html", project=project, **_cost_form_context())

        # Validate amount
        try:
            amount = Decimal(amount)
            if amount <= 0:
                raise ValueError("Amount must be positive")
        except (ValueError, Exception):
            flash(_("Invalid amount format"), "error")
            return render_template("projects/add_cost.html", project=project, **_cost_form_context())

        # Validate date
        try:
            cost_date = datetime.strptime(cost_date_str, "%Y-%m-%d").date()
        except ValueError:
            flash(_("Invalid date format"), "error")
            return render_template("projects/add_cost.html", project=project, **_cost_form_context())

        # Create cost
        cost = ProjectCost(
            project_id=project_id,
            user_id=current_user.id,
            description=description,
            category=None,
            amount=amount,
            cost_date=cost_date,
            billable=billable,
            notes=notes,
            currency_code=currency_code,
        )

        category_error = _apply_cost_category(cost)
        if category_error:
            flash(category_error, "error")
            return render_template("projects/add_cost.html", project=project, **_cost_form_context())

        db.session.add(cost)
        if not safe_commit("add_project_cost", {"project_id": project_id}):
            flash(_("Could not add cost due to a database error. Please check server logs."), "error")
            return render_template("projects/add_cost.html", project=project, **_cost_form_context())

        flash(_("Cost added successfully"), "success")
        return redirect(url_for("projects.view_project", project_id=project.id))

    return render_template("projects/add_cost.html", project=project, **_cost_form_context())


@projects_bp.route("/projects/<int:project_id>/costs/<int:cost_id>/edit", methods=["GET", "POST"])
@login_required
def edit_cost(project_id, cost_id):
    """Edit a project cost"""
    _require_project_access(project_id)
    project = Project.query.get_or_404(project_id)
    cost = ProjectCost.query.get_or_404(cost_id)

    # Verify cost belongs to project
    if cost.project_id != project_id:
        flash(_("Cost not found"), "error")
        return redirect(url_for("projects.view_project", project_id=project_id))

    # Only admin or the user who created the cost can edit
    if not current_user.is_admin and cost.user_id != current_user.id:
        flash(_("You do not have permission to edit this cost"), "error")
        return redirect(url_for("projects.view_project", project_id=project_id))

    if request.method == "POST":
        description = request.form.get("description", "").strip()
        amount = request.form.get("amount", "").strip()
        cost_date_str = request.form.get("cost_date", "").strip()
        billable = request.form.get("billable") == "on"
        notes = request.form.get("notes", "").strip()
        currency_code = posted_currency(request.form, cost)

        # Validate required fields
        if not description or not _has_cost_category() or not amount or not cost_date_str:
            flash(_("Description, category, amount, and date are required"), "error")
            return render_template("projects/edit_cost.html", project=project, cost=cost, **_cost_form_context(cost))

        # Validate amount
        try:
            amount = Decimal(amount)
            if amount <= 0:
                raise ValueError("Amount must be positive")
        except (ValueError, Exception):
            flash(_("Invalid amount format"), "error")
            return render_template("projects/edit_cost.html", project=project, cost=cost, **_cost_form_context(cost))

        # Validate date
        try:
            cost_date = datetime.strptime(cost_date_str, "%Y-%m-%d").date()
        except ValueError:
            flash(_("Invalid date format"), "error")
            return render_template("projects/edit_cost.html", project=project, cost=cost, **_cost_form_context(cost))

        # An issued invoice bills this cost: its amount, date and billable flag stay
        from app.services.invoice_costs_service import InvoiceCostsService

        locked = InvoiceCostsService().edit_lock(
            cost, amount=amount, date=cost_date, billable=billable, currency_code=currency_code
        )
        if locked:
            flash(
                _(
                    "This cost is on invoice %(number)s, which was issued: its amount, currency, date and billable flag "
                    "cannot change, and it cannot be deleted. Cancel the invoice first.",
                    number=locked.invoice_number,
                ),
                "error",
            )
            return render_template("projects/edit_cost.html", project=project, cost=cost, **_cost_form_context(cost))

        current_category_id = cost.category_id
        category_error = _apply_cost_category(cost, current_category_id=current_category_id)
        if category_error:
            flash(category_error, "error")
            return render_template("projects/edit_cost.html", project=project, cost=cost, **_cost_form_context(cost))

        # Update cost
        cost.description = description
        cost.amount = amount
        cost.cost_date = cost_date
        cost.billable = billable
        cost.notes = notes
        cost.currency_code = currency_code
        cost.updated_at = datetime.utcnow()
        InvoiceCostsService().record_changed(cost)

        if not safe_commit("edit_project_cost", {"cost_id": cost_id}):
            flash(_("Could not update cost due to a database error. Please check server logs."), "error")
            return render_template("projects/edit_cost.html", project=project, cost=cost, **_cost_form_context(cost))

        flash(_("Cost updated successfully"), "success")
        return redirect(url_for("projects.view_project", project_id=project.id))

    return render_template("projects/edit_cost.html", project=project, cost=cost, **_cost_form_context(cost))


@projects_bp.route("/projects/<int:project_id>/costs/<int:cost_id>/delete", methods=["POST"])
@login_required
def delete_cost(project_id, cost_id):
    """Delete a project cost"""
    _require_project_access(project_id)
    project = Project.query.get_or_404(project_id)
    cost = ProjectCost.query.get_or_404(cost_id)

    # Verify cost belongs to project
    if cost.project_id != project_id:
        flash(_("Cost not found"), "error")
        return redirect(url_for("projects.view_project", project_id=project_id))

    # Only admin or the user who created the cost can delete
    if not current_user.is_admin and cost.user_id != current_user.id:
        flash(_("You do not have permission to delete this cost"), "error")
        return redirect(url_for("projects.view_project", project_id=project_id))

    # Check if cost has been invoiced
    if cost.is_invoiced:
        flash(_("Cannot delete cost that has been invoiced"), "error")
        return redirect(url_for("projects.view_project", project_id=project_id))

    cost_description = cost.description
    db.session.delete(cost)
    if not safe_commit("delete_project_cost", {"cost_id": cost_id}):
        flash(_("Could not delete cost due to a database error. Please check server logs."), "error")
        return redirect(url_for("projects.view_project", project_id=project_id))

    flash(_(f'Cost "{cost_description}" deleted successfully'), "success")
    return redirect(url_for("projects.view_project", project_id=project.id))


def _rate_form_users():
    """Active users for the rate-override person picker."""
    return User.query.filter_by(is_active=True).order_by(User.username).limit(500).all()


def _parse_rate_user_id(raw):
    """Parse optional user_id from form/API; empty means project-wide (None)."""
    if raw is None or str(raw).strip() == "":
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return False


@projects_bp.route("/projects/<int:project_id>/rates")
@login_required
def list_rates(project_id):
    """List hourly rate overrides for a project."""
    from app.utils.permissions import user_can_edit_project
    from app.utils.scope_filter import user_can_access_project

    project = Project.query.get_or_404(project_id)
    if not user_can_access_project(current_user, project_id):
        from flask import abort

        abort(403)

    overrides = (
        RateOverride.query.filter_by(project_id=project_id)
        .order_by(RateOverride.user_id.asc().nullsfirst(), RateOverride.effective_from.asc().nullsfirst())
        .all()
    )
    can_edit = user_can_edit_project(current_user, project)
    return render_template("projects/rates.html", project=project, overrides=overrides, can_edit=can_edit)


@projects_bp.route("/projects/<int:project_id>/rates/add", methods=["GET", "POST"])
@login_required
@admin_or_permission_required("edit_projects", "edit_all_projects", "edit_own_projects")
def add_rate(project_id):
    """Add a rate override to a project."""
    from flask import abort

    from app.utils.permissions import user_can_edit_project
    from app.utils.rate_override_validation import validate_rate_override_fields
    from app.utils.scope_filter import user_can_access_project

    project = Project.query.get_or_404(project_id)
    if not user_can_access_project(current_user, project_id):
        abort(403)
    if not user_can_edit_project(current_user, project):
        abort(403)

    users = _rate_form_users()
    if request.method == "POST":
        user_id = _parse_rate_user_id(request.form.get("user_id"))
        if user_id is False:
            flash(_("Invalid person selected"), "error")
            return render_template("projects/add_rate.html", project=project, users=users)

        if user_id is not None and not User.query.filter_by(id=user_id, is_active=True).first():
            flash(_("Selected person was not found"), "error")
            return render_template("projects/add_rate.html", project=project, users=users)

        parsed, errors = validate_rate_override_fields(
            hourly_rate=request.form.get("hourly_rate"),
            effective_from=request.form.get("effective_from") or None,
            effective_to=request.form.get("effective_to") or None,
            project_id=project.id,
            user_id=user_id,
        )
        if errors:
            first = next(iter(errors.values()))[0]
            flash(first, "error")
            return render_template("projects/add_rate.html", project=project, users=users)

        override = RateOverride(
            project_id=project.id,
            user_id=parsed["user_id"],
            hourly_rate=parsed["hourly_rate"],
            effective_from=parsed["effective_from"],
            effective_to=parsed["effective_to"],
        )
        db.session.add(override)
        if not safe_commit("add_rate_override", {"project_id": project.id}):
            flash(_("Could not save rate override due to a database error."), "error")
            return render_template("projects/add_rate.html", project=project, users=users)

        flash(_("Rate override added successfully"), "success")
        return redirect(url_for("projects.list_rates", project_id=project.id))

    return render_template("projects/add_rate.html", project=project, users=users)


@projects_bp.route("/projects/<int:project_id>/rates/<int:override_id>/edit", methods=["GET", "POST"])
@login_required
@admin_or_permission_required("edit_projects", "edit_all_projects", "edit_own_projects")
def edit_rate(project_id, override_id):
    """Edit a rate override."""
    from flask import abort

    from app.utils.permissions import user_can_edit_project
    from app.utils.rate_override_validation import validate_rate_override_fields
    from app.utils.scope_filter import user_can_access_project

    project = Project.query.get_or_404(project_id)
    if not user_can_access_project(current_user, project_id):
        abort(403)
    if not user_can_edit_project(current_user, project):
        abort(403)

    override = RateOverride.query.filter_by(id=override_id, project_id=project_id).first_or_404()
    users = _rate_form_users()

    if request.method == "POST":
        user_id = _parse_rate_user_id(request.form.get("user_id"))
        if user_id is False:
            flash(_("Invalid person selected"), "error")
            return render_template("projects/edit_rate.html", project=project, override=override, users=users)

        if user_id is not None and not User.query.filter_by(id=user_id, is_active=True).first():
            flash(_("Selected person was not found"), "error")
            return render_template("projects/edit_rate.html", project=project, override=override, users=users)

        parsed, errors = validate_rate_override_fields(
            hourly_rate=request.form.get("hourly_rate"),
            effective_from=request.form.get("effective_from") or None,
            effective_to=request.form.get("effective_to") or None,
            project_id=project.id,
            user_id=user_id,
            exclude_id=override.id,
        )
        if errors:
            first = next(iter(errors.values()))[0]
            flash(first, "error")
            return render_template("projects/edit_rate.html", project=project, override=override, users=users)

        override.user_id = parsed["user_id"]
        override.hourly_rate = parsed["hourly_rate"]
        override.effective_from = parsed["effective_from"]
        override.effective_to = parsed["effective_to"]
        if not safe_commit("edit_rate_override", {"override_id": override.id}):
            flash(_("Could not update rate override due to a database error."), "error")
            return render_template("projects/edit_rate.html", project=project, override=override, users=users)

        flash(_("Rate override updated successfully"), "success")
        return redirect(url_for("projects.list_rates", project_id=project.id))

    return render_template("projects/edit_rate.html", project=project, override=override, users=users)


@projects_bp.route("/projects/<int:project_id>/rates/<int:override_id>/delete", methods=["POST"])
@login_required
@admin_or_permission_required("edit_projects", "edit_all_projects", "edit_own_projects")
def delete_rate(project_id, override_id):
    """Delete a rate override."""
    from flask import abort

    from app.utils.permissions import user_can_edit_project
    from app.utils.scope_filter import user_can_access_project

    project = Project.query.get_or_404(project_id)
    if not user_can_access_project(current_user, project_id):
        abort(403)
    if not user_can_edit_project(current_user, project):
        abort(403)

    override = RateOverride.query.filter_by(id=override_id, project_id=project_id).first_or_404()
    db.session.delete(override)
    if not safe_commit("delete_rate_override", {"override_id": override_id}):
        flash(_("Could not delete rate override due to a database error."), "error")
        return redirect(url_for("projects.list_rates", project_id=project.id))

    flash(_("Rate override deleted successfully"), "success")
    return redirect(url_for("projects.list_rates", project_id=project.id))


# API endpoint for getting project costs as JSON
@projects_bp.route("/api/projects/<int:project_id>/costs")
@login_required
def api_project_costs(project_id):
    """API endpoint to get project costs"""
    _require_project_access(project_id)
    project = Project.query.get_or_404(project_id)

    start_date_str = request.args.get("start_date")
    end_date_str = request.args.get("end_date")

    start_date = None
    end_date = None

    if start_date_str:
        try:
            start_date = datetime.strptime(start_date_str, "%Y-%m-%d").date()
        except ValueError:
            pass

    if end_date_str:
        try:
            end_date = datetime.strptime(end_date_str, "%Y-%m-%d").date()
        except ValueError:
            pass

    costs = ProjectCost.get_project_costs(project_id, start_date, end_date)
    total_costs = ProjectCost.get_total_costs(project_id, start_date, end_date)
    billable_costs = ProjectCost.get_total_costs(project_id, start_date, end_date, billable_only=True)

    return jsonify(
        {
            "costs": [cost.to_dict() for cost in costs],
            "total_costs": total_costs,
            "billable_costs": billable_costs,
            "count": len(costs),
        }
    )


# ===== RECURRING PROJECT COSTS ROUTES =====


def _parse_recurring_cost_form(project_id, recurring=None):
    """Parse and validate recurring cost form fields."""
    description = request.form.get("description", "").strip()
    amount = request.form.get("amount", "").strip()
    frequency = request.form.get("frequency", "").strip()
    interval = request.form.get("interval", type=int, default=1)
    next_run_date_str = request.form.get("next_run_date", "").strip()
    end_date_str = request.form.get("end_date", "").strip()
    billable = request.form.get("billable") == "on"
    currency_code = posted_currency(request.form, recurring)
    is_active = request.form.get("is_active") == "on" if "is_active" in request.form else True

    if not description or not _has_cost_category() or not amount or not frequency or not next_run_date_str:
        return None, _("Description, category, amount, frequency, and next run date are required")

    if frequency not in ("daily", "weekly", "monthly", "yearly"):
        return None, _("Invalid frequency")

    try:
        amount = Decimal(amount)
        if amount <= 0:
            raise ValueError("Amount must be positive")
    except (ValueError, Exception):
        return None, _("Invalid amount format")

    try:
        next_run_date = datetime.strptime(next_run_date_str, "%Y-%m-%d").date()
    except ValueError:
        return None, _("Invalid next run date format")

    end_date = None
    if end_date_str:
        try:
            end_date = datetime.strptime(end_date_str, "%Y-%m-%d").date()
        except ValueError:
            return None, _("Invalid end date format")

    return {
        "description": description,
        "amount": amount,
        "frequency": frequency,
        "interval": interval or 1,
        "next_run_date": next_run_date,
        "end_date": end_date,
        "billable": billable,
        "currency_code": currency_code,
        "is_active": is_active,
        "project_id": project_id,
        "user_id": current_user.id,
    }, None


@projects_bp.route("/projects/<int:project_id>/costs/recurring")
@login_required
def list_recurring_costs(project_id):
    """List recurring costs for a project."""
    _require_project_access(project_id)
    project = Project.query.get_or_404(project_id)
    from app.services.recurring_project_cost_service import RecurringProjectCostService

    recurring_costs = RecurringProjectCostService().list_for_project(project_id)
    return render_template("projects/recurring_costs.html", project=project, recurring_costs=recurring_costs)


@projects_bp.route("/projects/<int:project_id>/costs/recurring/add", methods=["GET", "POST"])
@login_required
def add_recurring_cost(project_id):
    """Add a recurring project cost template."""
    _require_project_access(project_id)
    project = Project.query.get_or_404(project_id)

    if request.method == "POST":
        data, error = _parse_recurring_cost_form(project_id)
        if error:
            flash(error, "error")
            return render_template("projects/add_recurring_cost.html", project=project, **_cost_form_context())

        recurring = RecurringProjectCost(category=None, **data)
        category_error = _apply_cost_category(recurring)
        if category_error:
            flash(category_error, "error")
            return render_template("projects/add_recurring_cost.html", project=project, **_cost_form_context())

        db.session.add(recurring)
        if not safe_commit("add_recurring_project_cost", {"project_id": project_id}):
            flash(_("Could not add recurring cost due to a database error. Please check server logs."), "error")
            return render_template("projects/add_recurring_cost.html", project=project, **_cost_form_context())

        flash(_("Recurring cost created successfully"), "success")
        return redirect(url_for("projects.list_recurring_costs", project_id=project.id))

    default_next_run_date = (datetime.utcnow() + timedelta(days=1)).strftime("%Y-%m-%d")
    return render_template(
        "projects/add_recurring_cost.html",
        project=project,
        default_next_run_date=default_next_run_date,
        **_cost_form_context(),
    )


@projects_bp.route("/projects/<int:project_id>/costs/recurring/<int:rid>/edit", methods=["GET", "POST"])
@login_required
def edit_recurring_cost(project_id, rid):
    """Edit a recurring project cost template."""
    _require_project_access(project_id)
    project = Project.query.get_or_404(project_id)
    recurring = RecurringProjectCost.query.get_or_404(rid)

    if recurring.project_id != project_id:
        flash(_("Recurring cost not found"), "error")
        return redirect(url_for("projects.list_recurring_costs", project_id=project_id))

    if not current_user.is_admin and recurring.user_id != current_user.id:
        flash(_("You do not have permission to edit this recurring cost"), "error")
        return redirect(url_for("projects.list_recurring_costs", project_id=project_id))

    if request.method == "POST":
        data, error = _parse_recurring_cost_form(project_id, recurring)
        if error:
            flash(error, "error")
            return render_template(
                "projects/add_recurring_cost.html",
                project=project,
                recurring=recurring,
                **_cost_form_context(recurring),
            )

        category_error = _apply_cost_category(recurring, current_category_id=recurring.category_id)
        if category_error:
            flash(category_error, "error")
            return render_template(
                "projects/add_recurring_cost.html",
                project=project,
                recurring=recurring,
                **_cost_form_context(recurring),
            )

        if data["next_run_date"] != recurring.next_run_date:
            recurring.start_date = data["next_run_date"]
        for field in (
            "description",
            "amount",
            "frequency",
            "interval",
            "next_run_date",
            "end_date",
            "billable",
            "currency_code",
            "is_active",
        ):
            setattr(recurring, field, data[field])
        recurring.updated_at = datetime.utcnow()

        if not safe_commit("edit_recurring_project_cost", {"recurring_id": rid}):
            flash(_("Could not update recurring cost due to a database error. Please check server logs."), "error")
            return render_template(
                "projects/add_recurring_cost.html",
                project=project,
                recurring=recurring,
                **_cost_form_context(recurring),
            )

        flash(_("Recurring cost updated successfully"), "success")
        return redirect(url_for("projects.list_recurring_costs", project_id=project.id))

    return render_template(
        "projects/add_recurring_cost.html", project=project, recurring=recurring, **_cost_form_context(recurring)
    )


@projects_bp.route("/projects/<int:project_id>/costs/recurring/<int:rid>/delete", methods=["POST"])
@login_required
def delete_recurring_cost(project_id, rid):
    """Delete a recurring project cost template."""
    _require_project_access(project_id)
    project = Project.query.get_or_404(project_id)
    recurring = RecurringProjectCost.query.get_or_404(rid)

    if recurring.project_id != project_id:
        flash(_("Recurring cost not found"), "error")
        return redirect(url_for("projects.list_recurring_costs", project_id=project_id))

    if not current_user.is_admin and recurring.user_id != current_user.id:
        flash(_("You do not have permission to delete this recurring cost"), "error")
        return redirect(url_for("projects.list_recurring_costs", project_id=project_id))

    db.session.delete(recurring)
    if not safe_commit("delete_recurring_project_cost", {"recurring_id": rid}):
        flash(_("Could not delete recurring cost due to a database error. Please check server logs."), "error")
        return redirect(url_for("projects.list_recurring_costs", project_id=project_id))

    flash(_("Recurring cost deleted successfully"), "success")
    return redirect(url_for("projects.list_recurring_costs", project_id=project.id))


@projects_bp.route("/projects/<int:project_id>/costs/recurring/<int:rid>/generate-now", methods=["POST"])
@login_required
def generate_recurring_cost_now(project_id, rid):
    """Manually generate a project cost from a recurring template."""
    _require_project_access(project_id)
    project = Project.query.get_or_404(project_id)
    recurring = RecurringProjectCost.query.get_or_404(rid)

    if recurring.project_id != project_id:
        return jsonify({"error": "Recurring cost not found"}), 404

    if not current_user.is_admin and recurring.user_id != current_user.id:
        return jsonify({"error": "Permission denied"}), 403

    try:
        cost = recurring.generate_cost(force=True)
        if cost:
            db.session.commit()
            return jsonify({"success": True, "cost_id": cost.id})
        return jsonify({"error": "Failed to generate cost"}), 400
    except Exception as e:
        current_app.logger.error(f"Error generating cost from recurring template: {e}")
        return client_error_response(status=500)


# ===== PROJECT EXTRA GOODS ROUTES =====


@projects_bp.route("/projects/<int:project_id>/goods")
@login_required
def list_goods(project_id):
    """List all extra goods for a project"""
    _require_project_access(project_id)
    project = Project.query.get_or_404(project_id)

    # Get goods
    goods = project.extra_goods.order_by(ExtraGood.created_at.desc()).all()

    # Get category breakdown
    category_breakdown = ExtraGood.get_goods_by_category(project_id=project_id)

    # Calculate totals
    total_amount = ExtraGood.get_total_amount(project_id=project_id)
    billable_amount = ExtraGood.get_total_amount(project_id=project_id, billable_only=True)

    return render_template(
        "projects/goods.html",
        project=project,
        goods=goods,
        category_breakdown=category_breakdown,
        total_amount=total_amount,
        billable_amount=billable_amount,
    )


@projects_bp.route("/projects/<int:project_id>/goods/add", methods=["GET", "POST"])
@login_required
def add_good(project_id):
    """Add a new extra good to a project"""
    _require_project_access(project_id)
    project = Project.query.get_or_404(project_id)
    from app.models import StockItem

    try:
        stock_items = StockItem.query.filter_by(is_active=True).order_by(StockItem.name).limit(500).all()
    except Exception:
        stock_items = []

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "product").strip()
        quantity = request.form.get("quantity", "1").strip()
        unit_price = request.form.get("unit_price", "").strip()
        sku = request.form.get("sku", "").strip()
        billable = request.form.get("billable") == "on"
        currency_code = request.form.get("currency_code", "EUR").strip()
        stock_item_id = request.form.get("stock_item_id", type=int) or None

        # Validate required fields
        if not name or not unit_price:
            flash(_("Name and unit price are required"), "error")
            return render_template("projects/add_good.html", project=project, stock_items=stock_items)

        # Validate quantity
        try:
            quantity = Decimal(quantity)
            if quantity <= 0:
                raise ValueError("Quantity must be positive")
        except (ValueError, Exception):
            flash(_("Invalid quantity format"), "error")
            return render_template("projects/add_good.html", project=project, stock_items=stock_items)

        # Validate unit price
        try:
            unit_price = Decimal(unit_price)
            if unit_price < 0:
                raise ValueError("Unit price cannot be negative")
        except (ValueError, Exception):
            flash(_("Invalid unit price format"), "error")
            return render_template("projects/add_good.html", project=project, stock_items=stock_items)

        # Create extra good
        good = ExtraGood(
            name=name,
            description=description if description else None,
            category=category,
            quantity=quantity,
            unit_price=unit_price,
            sku=sku if sku else None,
            billable=billable,
            currency_code=currency_code,
            project_id=project_id,
            created_by=current_user.id,
            stock_item_id=stock_item_id,
        )

        db.session.add(good)
        if not safe_commit("add_project_good", {"project_id": project_id}):
            flash(_("Could not add extra good due to a database error. Please check server logs."), "error")
            return render_template("projects/add_good.html", project=project, stock_items=stock_items)

        flash(_("Extra good added successfully"), "success")
        return redirect(url_for("projects.view_project", project_id=project.id))

    return render_template("projects/add_good.html", project=project, stock_items=stock_items)


@projects_bp.route("/projects/<int:project_id>/goods/<int:good_id>/edit", methods=["GET", "POST"])
@login_required
def edit_good(project_id, good_id):
    """Edit a project extra good"""
    _require_project_access(project_id)
    project = Project.query.get_or_404(project_id)
    good = ExtraGood.query.get_or_404(good_id)
    from app.models import StockItem

    try:
        stock_items = StockItem.query.filter_by(is_active=True).order_by(StockItem.name).limit(500).all()
    except Exception:
        stock_items = []

    # Verify good belongs to project
    if good.project_id != project_id:
        flash(_("Extra good not found"), "error")
        return redirect(url_for("projects.view_project", project_id=project_id))

    # Only admin or the user who created the good can edit
    if not current_user.is_admin and good.created_by != current_user.id:
        flash(_("You do not have permission to edit this extra good"), "error")
        return redirect(url_for("projects.view_project", project_id=project_id))

    # A good on an issued invoice is part of what the invoice billed: it does not change any more
    if good.invoice_id and good.invoice is not None and good.invoice.status != "draft":
        flash(_("This good is on an issued invoice"), "error")
        return redirect(url_for("projects.list_goods", project_id=project_id))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "product").strip()
        quantity = request.form.get("quantity", "1").strip()
        unit_price = request.form.get("unit_price", "").strip()
        sku = request.form.get("sku", "").strip()
        billable = request.form.get("billable") == "on"
        currency_code = request.form.get("currency_code", "EUR").strip()

        # Validate required fields
        if not name or not unit_price:
            flash(_("Name and unit price are required"), "error")
            return render_template("projects/edit_good.html", project=project, good=good, stock_items=stock_items)

        # Validate quantity
        try:
            quantity = Decimal(quantity)
            if quantity <= 0:
                raise ValueError("Quantity must be positive")
        except (ValueError, Exception):
            flash(_("Invalid quantity format"), "error")
            return render_template("projects/edit_good.html", project=project, good=good, stock_items=stock_items)

        # Validate unit price
        try:
            unit_price = Decimal(unit_price)
            if unit_price < 0:
                raise ValueError("Unit price cannot be negative")
        except (ValueError, Exception):
            flash(_("Invalid unit price format"), "error")
            return render_template("projects/edit_good.html", project=project, good=good, stock_items=stock_items)

        # Update good
        good.name = name
        good.description = description if description else None
        good.category = category
        good.quantity = quantity
        good.unit_price = unit_price
        good.sku = sku if sku else None
        good.billable = billable
        good.currency_code = currency_code
        good.stock_item_id = request.form.get("stock_item_id", type=int) or None
        good.update_total()

        if not safe_commit("edit_project_good", {"good_id": good_id}):
            flash(_("Could not update extra good due to a database error. Please check server logs."), "error")
            return render_template("projects/edit_good.html", project=project, good=good, stock_items=stock_items)

        flash(_("Extra good updated successfully"), "success")
        return redirect(url_for("projects.view_project", project_id=project.id))

    return render_template("projects/edit_good.html", project=project, good=good, stock_items=stock_items)


@projects_bp.route("/projects/<int:project_id>/goods/<int:good_id>/delete", methods=["POST"])
@login_required
def delete_good(project_id, good_id):
    """Delete a project extra good"""
    _require_project_access(project_id)
    project = Project.query.get_or_404(project_id)
    good = ExtraGood.query.get_or_404(good_id)

    # Verify good belongs to project
    if good.project_id != project_id:
        flash(_("Extra good not found"), "error")
        return redirect(url_for("projects.view_project", project_id=project_id))

    # Only admin or the user who created the good can delete
    if not current_user.is_admin and good.created_by != current_user.id:
        flash(_("You do not have permission to delete this extra good"), "error")
        return redirect(url_for("projects.view_project", project_id=project_id))

    # Check if good has been added to an invoice
    if good.invoice_id:
        flash(_("Cannot delete extra good that has been added to an invoice"), "error")
        return redirect(url_for("projects.view_project", project_id=project_id))

    good_name = good.name
    db.session.delete(good)
    if not safe_commit("delete_project_good", {"good_id": good_id}):
        flash(_("Could not delete extra good due to a database error. Please check server logs."), "error")
        return redirect(url_for("projects.view_project", project_id=project_id))

    flash(_(f'Extra good "{good_name}" deleted successfully'), "success")
    return redirect(url_for("projects.view_project", project_id=project.id))


# API endpoint for getting project extra goods as JSON
@projects_bp.route("/api/projects/<int:project_id>/goods")
@login_required
def api_project_goods(project_id):
    """API endpoint to get project extra goods"""
    _require_project_access(project_id)
    project = Project.query.get_or_404(project_id)

    goods = ExtraGood.get_project_goods(project_id)
    total_amount = ExtraGood.get_total_amount(project_id=project_id)
    billable_amount = ExtraGood.get_total_amount(project_id=project_id, billable_only=True)

    return jsonify(
        {
            "goods": [good.to_dict() for good in goods],
            "total_amount": total_amount,
            "billable_amount": billable_amount,
            "count": len(goods),
        }
    )


# Project attachment routes
@projects_bp.route("/projects/<int:project_id>/attachments/upload", methods=["POST"])
@login_required
@admin_or_permission_required("edit_projects", "edit_all_projects", "edit_own_projects")
def upload_project_attachment(project_id):
    """Upload an attachment to a project"""
    import os
    from datetime import datetime

    from flask import current_app, send_file
    from werkzeug.utils import secure_filename

    _require_project_access(project_id)
    project = Project.query.get_or_404(project_id)

    # File upload configuration
    ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "pdf", "doc", "docx", "txt", "xls", "xlsx", "zip", "rar"}
    # Private attachments live outside the public /static/ tree
    UPLOAD_FOLDER = "uploads/project_attachments"
    MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB

    def allowed_file(filename):
        return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

    if "file" not in request.files:
        flash(_("No file provided"), "error")
        return redirect(url_for("projects.view_project", project_id=project_id))

    file = request.files["file"]
    if file.filename == "":
        flash(_("No file selected"), "error")
        return redirect(url_for("projects.view_project", project_id=project_id))

    if not allowed_file(file.filename):
        flash(_("File type not allowed"), "error")
        return redirect(url_for("projects.view_project", project_id=project_id))

    # Check file size
    file.seek(0, os.SEEK_END)
    file_size = file.tell()
    file.seek(0)

    if file_size > MAX_FILE_SIZE:
        flash(_("File size exceeds maximum allowed size (10 MB)"), "error")
        return redirect(url_for("projects.view_project", project_id=project_id))

    # Save file
    from app.utils.paths import PathEscapeError, safe_path_under

    original_filename = secure_filename(file.filename)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = secure_filename(f"{project_id}_{timestamp}_{original_filename}")
    if not filename:
        flash(_("Invalid filename"), "error")
        return redirect(url_for("projects.view_project", project_id=project_id))

    # Ensure upload directory exists
    upload_dir = os.path.join(current_app.root_path, "..", UPLOAD_FOLDER)
    os.makedirs(upload_dir, exist_ok=True)

    try:
        file_path = safe_path_under(upload_dir, filename)
        file.save(file_path)
    except PathEscapeError:
        flash(_("Invalid upload path"), "error")
        return redirect(url_for("projects.view_project", project_id=project_id))

    # Get file info
    mime_type = file.content_type or "application/octet-stream"
    description = request.form.get("description", "").strip() or None
    is_visible_to_client = request.form.get("is_visible_to_client", "false").lower() == "true"

    # Create attachment record
    attachment = ProjectAttachment(
        project_id=project_id,
        filename=filename,
        original_filename=original_filename,
        file_path=os.path.join(UPLOAD_FOLDER, filename),
        file_size=file_size,
        uploaded_by=current_user.id,
        mime_type=mime_type,
        description=description,
        is_visible_to_client=is_visible_to_client,
    )

    db.session.add(attachment)

    try:
        if not safe_commit("upload_project_attachment", {"project_id": project_id, "attachment_id": attachment.id}):
            flash(_("Could not upload attachment due to a database error. Please check server logs."), "error")
            # Clean up uploaded file
            try:
                os.remove(file_path)
            except OSError as e:
                current_app.logger.warning(f"Failed to remove uploaded file {file_path}: {e}")
            return redirect(url_for("projects.view_project", project_id=project_id))
    except Exception as e:
        # Check if it's a table doesn't exist error
        from sqlalchemy.exc import ProgrammingError

        error_str = str(e)
        if "does not exist" in error_str or "relation" in error_str.lower() or isinstance(e, ProgrammingError):
            flash(_("The attachments feature requires a database migration. Please run: flask db upgrade"), "error")
            current_app.logger.error(f"project_attachments table does not exist. Migration required: {e}")
        else:
            flash(_("Could not upload attachment due to a database error. Please check server logs."), "error")
            current_app.logger.error(f"Error uploading project attachment: {e}")
        # Clean up uploaded file
        try:
            os.remove(file_path)
        except OSError as cleanup_error:
            current_app.logger.warning(f"Failed to remove uploaded file {file_path}: {cleanup_error}")
        return redirect(url_for("projects.view_project", project_id=project_id))
    log_event(
        "project.attachment.uploaded",
        user_id=current_user.id,
        project_id=project_id,
        attachment_id=attachment.id,
        filename=original_filename,
    )
    track_event(
        current_user.id,
        "project.attachment.uploaded",
        {"project_id": project_id, "attachment_id": attachment.id, "filename": original_filename},
    )

    flash(_("Attachment uploaded successfully"), "success")
    return redirect(url_for("projects.view_project", project_id=project_id))


@projects_bp.route("/projects/attachments/<int:attachment_id>/download")
@login_required
def download_project_attachment(attachment_id):
    """Download a project attachment"""
    import os

    from flask import abort, current_app, send_file

    from app.utils.scope_filter import user_can_access_project

    attachment = ProjectAttachment.query.get_or_404(attachment_id)
    project = attachment.project

    if not user_can_access_project(current_user, attachment.project_id):
        abort(403)

    from app.utils.paths import PathEscapeError, resolve_stored_upload_path

    try:
        file_path = resolve_stored_upload_path(current_app.root_path, attachment.file_path)
    except PathEscapeError:
        flash(_("File not found"), "error")
        return redirect(url_for("projects.view_project", project_id=project.id))

    if not os.path.exists(file_path):
        flash(_("File not found"), "error")
        return redirect(url_for("projects.view_project", project_id=project.id))

    return send_file(
        file_path, as_attachment=True, download_name=attachment.original_filename, mimetype=attachment.mime_type
    )


@projects_bp.route("/projects/attachments/<int:attachment_id>/delete", methods=["POST"])
@login_required
@admin_or_permission_required("edit_projects", "edit_all_projects", "edit_own_projects")
def delete_project_attachment(attachment_id):
    """Delete a project attachment"""
    import os

    from flask import current_app

    attachment = ProjectAttachment.query.get_or_404(attachment_id)
    project = attachment.project

    from app.utils.paths import PathEscapeError, resolve_stored_upload_path

    try:
        file_path = resolve_stored_upload_path(current_app.root_path, attachment.file_path)
        if os.path.exists(file_path):
            os.remove(file_path)
    except (PathEscapeError, OSError) as e:
        current_app.logger.error(f"Failed to delete attachment file: {e}")

    # Delete database record
    attachment_id_for_log = attachment.id
    project_id = project.id
    db.session.delete(attachment)

    if not safe_commit("delete_project_attachment", {"attachment_id": attachment_id_for_log}):
        flash(_("Could not delete attachment due to a database error. Please check server logs."), "error")
        return redirect(url_for("projects.view_project", project_id=project_id))

    log_event(
        "project.attachment.deleted",
        user_id=current_user.id,
        project_id=project_id,
        attachment_id=attachment_id_for_log,
    )
    track_event(
        current_user.id,
        "project.attachment.deleted",
        {"project_id": project_id, "attachment_id": attachment_id_for_log},
    )

    flash(_("Attachment deleted successfully"), "success")
    return redirect(url_for("projects.view_project", project_id=project_id))


@projects_bp.route("/projects/<int:project_id>/health")
@login_required
def project_health(project_id):
    from flask import abort

    from app.services.project_health_service import ProjectHealthService
    from app.utils.scope_filter import user_can_access_project

    if not user_can_access_project(current_user, project_id):
        abort(403)
    project = Project.query.get_or_404(project_id)
    health = ProjectHealthService.get_health(project)
    return render_template("projects/health.html", project=project, health=health)
