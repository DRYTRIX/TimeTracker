from flask import Blueprint, flash, jsonify, make_response, redirect, render_template, request, url_for
from flask_babel import gettext as _
from flask_login import current_user, login_required

from app import db, socketio
from app.models import KanbanBoardTemplate, KanbanColumn, Task
from app.services.task_service import task_assigned_to_any_clause, task_assigned_to_user_clause
from app.utils.db import safe_commit
from app.utils.error_handling import DEFAULT_CLIENT_ERROR, client_error_payload, client_error_response
from app.utils.module_helpers import module_enabled
from app.utils.permissions import admin_or_permission_required
from app.utils.scope_filter import get_active_projects_for_user

kanban_bp = Blueprint("kanban", __name__)


def _emit_kanban_columns_updated(payload: dict) -> None:
    """Emit kanban column updates to a project room (or the shared kanban room)."""
    project_id = payload.get("project_id")
    room = f"project_{project_id}" if project_id else "kanban"
    socketio.emit("kanban_columns_updated", payload, room=room)


@kanban_bp.route("/kanban")
@login_required
@module_enabled("kanban")
def board():
    """Kanban board page with optional project and user filters (supports multi-select)"""

    # Parse filter parameters - support both single ID (backward compatibility) and multi-select
    def parse_ids(param_name):
        """Parse comma-separated IDs or single ID into a list of integers"""
        # Try multi-select parameter first (e.g., project_ids)
        multi_param = request.args.get(param_name + "s", "").strip()
        if multi_param:
            try:
                return [int(x.strip()) for x in multi_param.split(",") if x.strip()]
            except (ValueError, AttributeError):
                return []
        # Fall back to single parameter for backward compatibility (e.g., project_id)
        single_param = request.args.get(param_name, type=int)
        if single_param:
            return [single_param]
        return []

    project_ids = parse_ids("project_id")
    user_ids = parse_ids("user_id")
    from app.utils.scope_filter import user_can_access_project

    if any(not user_can_access_project(current_user, pid) for pid in project_ids):
        flash(_("You do not have access to this project."), "error")
        return redirect(url_for("kanban.board"))

    # Build query with filters
    query = Task.query
    has_view_all_tasks = current_user.is_admin or current_user.has_permission("view_all_tasks")
    if not has_view_all_tasks:
        query = query.filter(db.or_(task_assigned_to_user_clause(current_user.id), Task.created_by == current_user.id))
    if project_ids:
        query = query.filter(Task.project_id.in_(project_ids))
    if user_ids:
        query = query.filter(task_assigned_to_any_clause(user_ids))

    # Order tasks for stable rendering
    tasks = query.order_by(Task.priority.desc(), Task.due_date.asc(), Task.created_at.asc()).all()

    # Fresh columns - use project-specific columns if single project is selected
    db.session.expire_all()
    if KanbanColumn:
        # Only use project-specific columns if exactly one project is selected
        single_project_id = project_ids[0] if len(project_ids) == 1 else None
        # Try to get project-specific columns first
        columns = KanbanColumn.get_active_columns(project_id=single_project_id)
        # If no project-specific columns exist, fall back to global columns
        if not columns:
            columns = KanbanColumn.get_active_columns(project_id=None)
            # If still no global columns exist, initialize default global columns
            if not columns:
                KanbanColumn.initialize_default_columns(project_id=None)
                columns = KanbanColumn.get_active_columns(project_id=None)
    else:
        columns = []

    # Provide projects for filter dropdown
    from app.models import User

    projects = get_active_projects_for_user(current_user, status="active")
    # Provide users for filter dropdown (active users only)
    users = User.query.filter_by(is_active=True).order_by(User.full_name, User.username).all()

    # No-cache
    response = render_template(
        "kanban/board.html",
        tasks=tasks,
        kanban_columns=columns,
        projects=projects,
        users=users,
        project_ids=project_ids,
        user_ids=user_ids,
        # Keep old single params for backward compatibility in templates
        project_id=project_ids[0] if len(project_ids) == 1 else None,
        user_id=user_ids[0] if len(user_ids) == 1 else None,
    )
    resp = make_response(response)
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp


@kanban_bp.route("/kanban/columns")
@login_required
@module_enabled("kanban")
@admin_or_permission_required("manage_kanban")
def list_columns():
    """List kanban columns for management, optionally filtered by project"""
    project_id = request.args.get("project_id", type=int)
    from app.utils.scope_filter import user_can_access_project

    if project_id and not user_can_access_project(current_user, project_id):
        flash(_("You do not have access to this project."), "error")
        return redirect(url_for("kanban.list_columns"))
    # Force fresh data from database - clear all caches
    db.session.expire_all()
    columns = KanbanColumn.get_all_columns(project_id=project_id)

    # Get projects for filter dropdown
    projects = get_active_projects_for_user(current_user)

    # Saved board templates for the save/apply toolbar
    templates = KanbanBoardTemplate.query.order_by(KanbanBoardTemplate.name.asc()).all()

    # Prevent browser caching
    response = render_template(
        "kanban/columns.html",
        columns=columns,
        projects=projects,
        project_id=project_id,
        templates=templates,
    )
    resp = make_response(response)
    resp.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
    resp.headers["Pragma"] = "no-cache"
    resp.headers["Expires"] = "0"
    return resp


@kanban_bp.route("/kanban/columns/create", methods=["GET", "POST"])
@login_required
@module_enabled("kanban")
@admin_or_permission_required("manage_kanban")
def create_column():
    """Create a new kanban column"""
    project_id = request.args.get("project_id", type=int) or request.form.get("project_id", type=int)

    if request.method == "POST":
        key = request.form.get("key", "").strip().lower().replace(" ", "_")
        label = request.form.get("label", "").strip()
        icon = request.form.get("icon", "fas fa-circle").strip()
        color = request.form.get("color", "secondary").strip()
        is_complete_state = request.form.get("is_complete_state") == "on"
        wip_limit = request.form.get("wip_limit", type=int)
        if not wip_limit or wip_limit < 1:
            wip_limit = None
        project_id = request.form.get("project_id", type=int) or None

        # Validate required fields
        if not key or not label:
            flash(_("Key and label are required"), "error")
            from app.models import Project

            projects = Project.query.filter_by(status="active").order_by(Project.name).all()
            return render_template("kanban/create_column.html", projects=projects, project_id=project_id)

        # Check if key already exists for this project (or globally)
        existing = KanbanColumn.get_column_by_key(key, project_id=project_id)
        if existing:
            project_text = f" for this project" if project_id else " globally"
            flash(f'A column with key "{key}" already exists{project_text}', "error")
            from app.models import Project

            projects = Project.query.filter_by(status="active").order_by(Project.name).all()
            return render_template("kanban/create_column.html", projects=projects, project_id=project_id)

        # Get max position for this project (or globally) and add 1
        query = db.session.query(db.func.max(KanbanColumn.position))
        if project_id is None:
            query = query.filter(KanbanColumn.project_id.is_(None))
        else:
            query = query.filter_by(project_id=project_id)
        max_position = query.scalar() or -1

        # Create column
        column = KanbanColumn(
            key=key,
            label=label,
            icon=icon,
            color=color,
            position=max_position + 1,
            is_complete_state=is_complete_state,
            wip_limit=wip_limit,
            is_system=False,
            is_active=True,
            project_id=project_id,
        )

        db.session.add(column)

        # Explicitly flush to write to database immediately
        try:
            db.session.flush()
        except Exception as e:
            db.session.rollback()
            flash(DEFAULT_CLIENT_ERROR, "error")
            print(f"[KANBAN] Flush failed: {e}")
            from app.models import Project

            projects = Project.query.filter_by(status="active").order_by(Project.name).all()
            return render_template("kanban/create_column.html", projects=projects, project_id=project_id)

        # Now commit the transaction
        if not safe_commit("create_kanban_column", {"key": key, "project_id": project_id}):
            flash(_("Could not create column due to a database error. Please check server logs."), "error")
            from app.models import Project

            projects = Project.query.filter_by(status="active").order_by(Project.name).all()
            return render_template("kanban/create_column.html", projects=projects, project_id=project_id)

        print(f"[KANBAN] Column '{key}' committed to database successfully")

        flash(f'Column "{label}" created successfully', "success")
        # Clear any SQLAlchemy cache to ensure fresh data on next load
        db.session.expire_all()
        # Notify all connected clients to refresh kanban boards
        try:
            print(f"[KANBAN] Emitting kanban_columns_updated event: created column '{key}'")
            _emit_kanban_columns_updated({"action": "created", "column_key": key, "project_id": project_id})
            print(f"[KANBAN] Event emitted successfully")
        except Exception as e:
            print(f"[KANBAN] Failed to emit event: {e}")

        redirect_url = url_for("kanban.list_columns")
        if project_id:
            redirect_url = url_for("kanban.list_columns", project_id=project_id)
        return redirect(redirect_url)

    from app.models import Project

    projects = Project.query.filter_by(status="active").order_by(Project.name).all()
    return render_template("kanban/create_column.html", projects=projects, project_id=project_id)


@kanban_bp.route("/kanban/columns/<int:column_id>/edit", methods=["GET", "POST"])
@login_required
@module_enabled("kanban")
@admin_or_permission_required("manage_kanban")
def edit_column(column_id):
    """Edit an existing kanban column"""
    column = KanbanColumn.query.get_or_404(column_id)

    if request.method == "POST":
        label = request.form.get("label", "").strip()
        icon = request.form.get("icon", "fas fa-circle").strip()
        color = request.form.get("color", "secondary").strip()
        is_complete_state = request.form.get("is_complete_state") == "on"
        is_active = request.form.get("is_active") == "on"
        wip_limit = request.form.get("wip_limit", type=int)
        if not wip_limit or wip_limit < 1:
            wip_limit = None

        # Validate required fields
        if not label:
            flash(_("Label is required"), "error")
            return render_template("kanban/edit_column.html", column=column)

        # Update column
        column.label = label
        column.icon = icon
        column.color = color
        column.is_complete_state = is_complete_state
        column.is_active = is_active
        column.wip_limit = wip_limit

        # Explicitly flush to write changes immediately
        try:
            db.session.flush()
        except Exception as e:
            db.session.rollback()
            flash(DEFAULT_CLIENT_ERROR, "error")
            print(f"[KANBAN] Flush failed: {e}")
            return render_template("kanban/edit_column.html", column=column)

        # Now commit the transaction
        if not safe_commit("edit_kanban_column", {"column_id": column_id}):
            flash(_("Could not update column due to a database error. Please check server logs."), "error")
            return render_template("kanban/edit_column.html", column=column)

        print(f"[KANBAN] Column {column_id} updated and committed to database successfully")

        flash(f'Column "{label}" updated successfully', "success")
        # Clear any SQLAlchemy cache to ensure fresh data on next load
        db.session.expire_all()
        # Notify all connected clients to refresh kanban boards
        try:
            print(f"[KANBAN] Emitting kanban_columns_updated event: updated column ID {column_id}")
            _emit_kanban_columns_updated({"action": "updated", "column_id": column_id, "project_id": column.project_id})
            print(f"[KANBAN] Event emitted successfully")
        except Exception as e:
            print(f"[KANBAN] Failed to emit event: {e}")

        redirect_url = url_for("kanban.list_columns")
        if column.project_id:
            redirect_url = url_for("kanban.list_columns", project_id=column.project_id)
        return redirect(redirect_url)

    return render_template("kanban/edit_column.html", column=column)


@kanban_bp.route("/kanban/columns/<int:column_id>/delete", methods=["POST"])
@login_required
@module_enabled("kanban")
@admin_or_permission_required("manage_kanban")
def delete_column(column_id):
    """Delete a kanban column (only if not system and has no tasks)"""
    column = KanbanColumn.query.get_or_404(column_id)

    # Check if system column
    if column.is_system:
        flash(_("System columns cannot be deleted"), "error")
        redirect_url = url_for("kanban.list_columns")
        if column.project_id:
            redirect_url = url_for("kanban.list_columns", project_id=column.project_id)
        return redirect(redirect_url)

    # Check if column has tasks (filter by project if column is project-specific)
    task_query = Task.query.filter_by(status=column.key)
    if column.project_id:
        task_query = task_query.filter_by(project_id=column.project_id)
    task_count = task_query.count()
    if task_count > 0:
        flash(f"Cannot delete column with {task_count} task(s). Move or delete tasks first.", "error")
        redirect_url = url_for("kanban.list_columns")
        if column.project_id:
            redirect_url = url_for("kanban.list_columns", project_id=column.project_id)
        return redirect(redirect_url)

    column_name = column.label
    project_id = column.project_id
    db.session.delete(column)

    # Explicitly flush to execute delete immediately
    try:
        db.session.flush()
    except Exception as e:
        db.session.rollback()
        flash(DEFAULT_CLIENT_ERROR, "error")
        print(f"[KANBAN] Flush failed: {e}")
        redirect_url = url_for("kanban.list_columns")
        if project_id:
            redirect_url = url_for("kanban.list_columns", project_id=project_id)
        return redirect(redirect_url)

    # Now commit the transaction
    if not safe_commit("delete_kanban_column", {"column_id": column_id}):
        flash(_("Could not delete column due to a database error. Please check server logs."), "error")
        redirect_url = url_for("kanban.list_columns")
        if project_id:
            redirect_url = url_for("kanban.list_columns", project_id=project_id)
        return redirect(redirect_url)

    print(f"[KANBAN] Column {column_id} deleted and committed to database successfully")

    flash(f'Column "{column_name}" deleted successfully', "success")
    # Clear any SQLAlchemy cache to ensure fresh data on next load
    db.session.expire_all()
    # Notify all connected clients to refresh kanban boards
    try:
        print(f"[KANBAN] Emitting kanban_columns_updated event: deleted column ID {column_id}")
        _emit_kanban_columns_updated({"action": "deleted", "column_id": column_id, "project_id": project_id})
        print(f"[KANBAN] Event emitted successfully")
    except Exception as e:
        print(f"[KANBAN] Failed to emit event: {e}")

    redirect_url = url_for("kanban.list_columns")
    if project_id:
        redirect_url = url_for("kanban.list_columns", project_id=project_id)
    return redirect(redirect_url)


@kanban_bp.route("/kanban/columns/<int:column_id>/toggle", methods=["POST"])
@login_required
@module_enabled("kanban")
@admin_or_permission_required("manage_kanban")
def toggle_column(column_id):
    """Toggle column active status"""
    column = KanbanColumn.query.get_or_404(column_id)

    column.is_active = not column.is_active

    # Explicitly flush to write changes immediately
    try:
        db.session.flush()
    except Exception as e:
        db.session.rollback()
        flash(DEFAULT_CLIENT_ERROR, "error")
        print(f"[KANBAN] Flush failed: {e}")
        return redirect(url_for("kanban.list_columns"))

    # Now commit the transaction
    if not safe_commit("toggle_kanban_column", {"column_id": column_id}):
        flash(_("Could not toggle column due to a database error. Please check server logs."), "error")
        return redirect(url_for("kanban.list_columns"))

    print(f"[KANBAN] Column {column_id} toggled and committed to database successfully")

    status = "activated" if column.is_active else "deactivated"
    flash(f'Column "{column.label}" {status} successfully', "success")
    # Clear any SQLAlchemy cache to ensure fresh data on next load
    db.session.expire_all()
    # Notify all connected clients to refresh kanban boards
    try:
        print(f"[KANBAN] Emitting kanban_columns_updated event: toggled column ID {column_id}")
        _emit_kanban_columns_updated({"action": "toggled", "column_id": column_id, "project_id": column.project_id})
        print(f"[KANBAN] Event emitted successfully")
    except Exception as e:
        print(f"[KANBAN] Failed to emit event: {e}")

    redirect_url = url_for("kanban.list_columns")
    if column.project_id:
        redirect_url = url_for("kanban.list_columns", project_id=column.project_id)
    return redirect(redirect_url)


@kanban_bp.route("/api/kanban/columns/reorder", methods=["POST"])
@login_required
@module_enabled("kanban")
@admin_or_permission_required("manage_kanban")
def reorder_columns():
    """Reorder kanban columns via API"""
    data = request.get_json()
    column_ids = data.get("column_ids", [])
    project_id = data.get("project_id", None)

    if not column_ids:
        return jsonify({"error": "No column IDs provided"}), 400

    try:
        # Reorder columns for the specified project (or globally if project_id is None)
        KanbanColumn.reorder_columns(column_ids, project_id=project_id)

        # Explicitly flush to write changes immediately
        db.session.flush()

        # Force database commit
        db.session.commit()

        print(f"[KANBAN] Columns reordered and committed to database successfully")

        # Clear all caches to force fresh reads
        db.session.expire_all()

        # Notify all connected clients to refresh kanban boards
        try:
            print(f"[KANBAN] Emitting kanban_columns_updated event: reordered columns")
            _emit_kanban_columns_updated({"action": "reordered", "project_id": project_id})
            print(f"[KANBAN] Event emitted successfully")
        except Exception as e:
            print(f"[KANBAN] Failed to emit event: {e}")

        return jsonify({"success": True, "message": "Columns reordered successfully"})
    except Exception as e:
        db.session.rollback()
        return client_error_response(status=500)


@kanban_bp.route("/api/kanban/columns")
@login_required
@module_enabled("kanban")
def api_list_columns():
    """API endpoint to get active kanban columns, optionally filtered by project"""
    project_id = request.args.get("project_id", type=int)
    from app.utils.scope_filter import user_can_access_project

    if project_id and not user_can_access_project(current_user, project_id):
        return jsonify({"error": "Access denied"}), 403
    # Force fresh data - no caching
    db.session.expire_all()
    if KanbanColumn:
        # Try to get project-specific columns first
        columns = KanbanColumn.get_active_columns(project_id=project_id)
        # If no project-specific columns exist, fall back to global columns
        if not columns:
            columns = KanbanColumn.get_active_columns(project_id=None)
            # If still no global columns exist, initialize default global columns
            if not columns:
                KanbanColumn.initialize_default_columns(project_id=None)
                columns = KanbanColumn.get_active_columns(project_id=None)
    else:
        columns = []
    response = jsonify({"columns": [col.to_dict() for col in columns]})
    # Add no-cache headers to avoid SW/browser caching
    try:
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    except Exception:
        pass
    return response


# ---------------------------------------------------------------------------
# Board templates: save a column layout and re-apply it to other projects
# ---------------------------------------------------------------------------


@kanban_bp.route("/kanban/templates")
@login_required
@module_enabled("kanban")
@admin_or_permission_required("manage_kanban")
def list_templates():
    """List saved board templates."""
    templates = KanbanBoardTemplate.query.order_by(KanbanBoardTemplate.name.asc()).all()
    response = make_response(render_template("kanban/templates.html", templates=templates))
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate, max-age=0"
    return response


@kanban_bp.route("/kanban/templates/save", methods=["POST"])
@login_required
@module_enabled("kanban")
@admin_or_permission_required("manage_kanban")
def save_template():
    """Save the current columns of a scope (project or global) as a template."""
    name = (request.form.get("name") or "").strip()
    description = (request.form.get("description") or "").strip() or None
    project_id = request.form.get("project_id", type=int) or None

    if not name:
        flash(_("Template name is required"), "error")
        return redirect(
            url_for("kanban.list_columns", project_id=project_id) if project_id else url_for("kanban.list_columns")
        )

    if KanbanBoardTemplate.query.filter(db.func.lower(KanbanBoardTemplate.name) == name.lower()).first():
        flash(_("A template with that name already exists"), "error")
        return redirect(
            url_for("kanban.list_columns", project_id=project_id) if project_id else url_for("kanban.list_columns")
        )

    columns = KanbanColumn.get_all_columns(project_id=project_id)
    if not columns:
        flash(_("There are no columns to save for this board"), "error")
        return redirect(
            url_for("kanban.list_columns", project_id=project_id) if project_id else url_for("kanban.list_columns")
        )

    template = KanbanBoardTemplate.from_columns(
        name=name, columns=columns, description=description, created_by=current_user.id
    )
    db.session.add(template)
    if not safe_commit("save_kanban_template", {"name": name}):
        flash(_("Could not save template due to a database error. Please check server logs."), "error")
        return redirect(
            url_for("kanban.list_columns", project_id=project_id) if project_id else url_for("kanban.list_columns")
        )

    flash(_('Template "%(name)s" saved with %(count)d columns', name=name, count=len(columns)), "success")
    return redirect(url_for("kanban.list_templates"))


@kanban_bp.route("/kanban/templates/<int:template_id>/apply", methods=["POST"])
@login_required
@module_enabled("kanban")
@admin_or_permission_required("manage_kanban")
def apply_template(template_id):
    """Apply a template's columns to a project (or the global board)."""
    template = KanbanBoardTemplate.query.get_or_404(template_id)
    project_id = request.form.get("project_id", type=int) or None
    replace = request.form.get("replace") in ("on", "1", "true", "yes")

    created = template.apply_to_project(project_id=project_id, replace=replace)
    if not safe_commit("apply_kanban_template", {"template_id": template_id, "project_id": project_id}):
        flash(_("Could not apply template due to a database error. Please check server logs."), "error")
        return redirect(url_for("kanban.list_templates"))

    db.session.expire_all()
    try:
        _emit_kanban_columns_updated(
            {"action": "template_applied", "template_id": template_id, "project_id": project_id}
        )
    except Exception as e:
        print(f"[KANBAN] Failed to emit event: {e}")

    if created:
        flash(_("Applied template: %(count)d columns added", count=created), "success")
    else:
        flash(_("Template applied; no new columns were needed"), "info")
    return redirect(
        url_for("kanban.list_columns", project_id=project_id) if project_id else url_for("kanban.list_columns")
    )


@kanban_bp.route("/kanban/templates/<int:template_id>/delete", methods=["POST"])
@login_required
@module_enabled("kanban")
@admin_or_permission_required("manage_kanban")
def delete_template(template_id):
    """Delete a saved board template."""
    template = KanbanBoardTemplate.query.get_or_404(template_id)
    name = template.name
    db.session.delete(template)
    if not safe_commit("delete_kanban_template", {"template_id": template_id}):
        flash(_("Could not delete template due to a database error. Please check server logs."), "error")
        return redirect(url_for("kanban.list_templates"))
    flash(_('Template "%(name)s" deleted', name=name), "success")
    return redirect(url_for("kanban.list_templates"))
