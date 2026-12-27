"""
API v1 - Projects sub-blueprint.
Routes under /api/v1/projects.
"""

from flask import Blueprint, g, jsonify, request
from marshmallow import ValidationError

from app.utils.api_auth import require_api_token
from app.utils.api_responses import (
    error_response,
    forbidden_response,
    handle_validation_error,
    not_found_response,
    validation_error_response,
)

api_v1_projects_bp = Blueprint("api_v1_projects", __name__, url_prefix="/api/v1")


def require_project_access(project_id, *, edit=False):
    """Return (project, None) when access is allowed, or (None, response) when denied.

    When *edit* is True, the caller must also have edit rights on the project
    (is admin, has edit_projects permission, or is the project creator with the
    appropriate API token scope). Access-only checks only verify that the user
    can see the project.
    """
    from app.models import Project
    from app.utils.scope_filter import user_can_access_project

    project = Project.query.get(project_id)
    if not project:
        return None, not_found_response("Project", project_id)
    if not user_can_access_project(g.api_user, project_id):
        return None, forbidden_response("You do not have access to this project")
    if edit:
        from app.utils.permissions import user_can_edit_project

        if not user_can_edit_project(g.api_user, project):
            return None, forbidden_response("You do not have permission to edit this project")
    return project, None


@api_v1_projects_bp.route("/projects", methods=["GET"])
@require_api_token("read:projects")
def list_projects():
    """List all projects."""
    from app.services import ProjectService
    from app.utils.scope_filter import get_allowed_project_ids

    status = request.args.get("status", "active")
    client_id = request.args.get("client_id", type=int)
    page = request.args.get("page", 1, type=int)
    per_page = min(request.args.get("per_page", 50, type=int), 100)
    scope_project_ids = get_allowed_project_ids(g.api_user)

    project_service = ProjectService()
    result = project_service.list_projects(
        status=status,
        client_id=client_id,
        page=page,
        per_page=per_page,
        scope_project_ids=scope_project_ids,
    )
    pag = result["pagination"]
    pagination_dict = {
        "page": pag.page,
        "per_page": pag.per_page,
        "total": pag.total,
        "pages": pag.pages,
        "has_next": pag.has_next,
        "has_prev": pag.has_prev,
        "next_page": pag.page + 1 if pag.has_next else None,
        "prev_page": pag.page - 1 if pag.has_prev else None,
    }
    return jsonify({"projects": [p.to_dict() for p in result["projects"]], "pagination": pagination_dict})


@api_v1_projects_bp.route("/projects/<int:project_id>", methods=["GET"])
@require_api_token("read:projects")
def get_project(project_id):
    """Get a specific project."""
    from app.services import ProjectService
    from app.utils.scope_filter import user_can_access_project

    project_service = ProjectService()
    result = project_service.get_project_with_details(project_id=project_id, include_time_entries=False)

    if not result:
        return not_found_response("Project", project_id)
    if not user_can_access_project(g.api_user, project_id):
        return forbidden_response("You do not have access to this project")

    return jsonify({"project": result.to_dict()})


@api_v1_projects_bp.route("/projects", methods=["POST"])
@require_api_token("write:projects")
def create_project():
    """Create a new project."""
    if not g.api_user.is_admin and not g.api_user.has_permission("create_projects"):
        return error_response("You do not have permission to create projects", status_code=403)
    from app.schemas import ProjectCreateSchema
    from app.services import ProjectService

    data = request.get_json() or {}
    if not data.get("name"):
        return validation_error_response(
            errors={"name": ["Project name is required"]},
            message="Project name is required",
        )
    try:
        loaded = ProjectCreateSchema(partial=True).load(data)
    except ValidationError as err:
        return handle_validation_error(err)

    project_service = ProjectService()
    result = project_service.create_project(
        name=loaded["name"],
        client_id=loaded.get("client_id"),
        created_by=g.api_user.id,
        description=loaded.get("description"),
        billable=loaded.get("billable", True),
        hourly_rate=loaded.get("hourly_rate"),
        code=loaded.get("code"),
        budget_amount=loaded.get("budget_amount"),
        budget_threshold_percent=loaded.get("budget_threshold_percent"),
        billing_ref=loaded.get("billing_ref"),
    )

    if not result.get("success"):
        return error_response(result.get("message", "Could not create project"), status_code=400)

    return jsonify({"message": "Project created successfully", "project": result["project"].to_dict()}), 201


@api_v1_projects_bp.route("/projects/<int:project_id>", methods=["PUT", "PATCH"])
@require_api_token("write:projects")
def update_project(project_id):
    """Update a project."""
    from app.models import Project
    from app.services import ProjectService
    from app.utils.permissions import user_can_edit_project
    from app.utils.scope_filter import user_can_access_project

    project = Project.query.get(project_id)
    if not project:
        return not_found_response("Project", project_id)
    if not user_can_access_project(g.api_user, project_id):
        return forbidden_response("You do not have access to this project")
    # Owners may edit via write:projects even without edit_own_projects (API token = capability).
    if not user_can_edit_project(g.api_user, project) and project.created_by != g.api_user.id:
        return forbidden_response("You do not have permission to edit this project")

    data = request.get_json() or {}
    project_service = ProjectService()
    update_kwargs = {}
    if "name" in data:
        update_kwargs["name"] = data["name"]
    if "description" in data:
        update_kwargs["description"] = data["description"]
    if "client_id" in data:
        update_kwargs["client_id"] = data["client_id"]
    if "hourly_rate" in data:
        update_kwargs["hourly_rate"] = data["hourly_rate"]
    if "estimated_hours" in data:
        update_kwargs["estimated_hours"] = data["estimated_hours"]
    if "status" in data:
        update_kwargs["status"] = data["status"]
    if "code" in data:
        update_kwargs["code"] = data["code"]
    if "budget_amount" in data:
        update_kwargs["budget_amount"] = data["budget_amount"]
    if "billing_ref" in data:
        update_kwargs["billing_ref"] = data["billing_ref"]

    result = project_service.update_project(project_id=project_id, user_id=g.api_user.id, **update_kwargs)

    if not result.get("success"):
        return error_response(result.get("message", "Could not update project"), status_code=400)

    return jsonify({"message": "Project updated successfully", "project": result["project"].to_dict()})


@api_v1_projects_bp.route("/projects/<int:project_id>", methods=["DELETE"])
@require_api_token("write:projects")
def delete_project(project_id):
    """Delete/archive a project."""
    from app.models import Project
    from app.services import ProjectService
    from app.utils.scope_filter import user_can_access_project

    project = Project.query.get(project_id)
    if not project:
        return not_found_response("Project", project_id)
    if not user_can_access_project(g.api_user, project_id):
        return forbidden_response("You do not have access to this project")
    # Owners may archive via write:projects; outsiders without archive_projects stay blocked.
    if (
        not g.api_user.is_admin
        and not g.api_user.has_permission("archive_projects")
        and project.created_by != g.api_user.id
    ):
        return forbidden_response("You do not have permission to archive projects")

    project_service = ProjectService()
    result = project_service.archive_project(project_id=project_id, user_id=g.api_user.id, reason="Archived via API")

    if not result.get("success"):
        return error_response(result.get("message", "Could not archive project"), status_code=404)

    return jsonify({"message": "Project archived successfully"})


@api_v1_projects_bp.route("/projects/<int:project_id>/health", methods=["GET"])
@require_api_token("read:projects")
def get_project_health(project_id):
    from app.models import Project
    from app.services.project_health_service import ProjectHealthService
    from app.utils.scope_filter import user_can_access_project

    project = Project.query.get(project_id)
    if not project:
        return not_found_response("Project", project_id)
    if not user_can_access_project(g.api_user, project_id):
        return forbidden_response("You do not have access to this project")
    return jsonify({"health": ProjectHealthService.get_health(project)})


@api_v1_projects_bp.route("/projects/<int:project_id>/milestones", methods=["GET"])
@require_api_token("read:projects")
def list_project_milestones(project_id):
    from app.models import Milestone
    from app.utils.scope_filter import user_can_access_project

    if not user_can_access_project(g.api_user, project_id):
        return forbidden_response("You do not have access to this project")
    milestones = (
        Milestone.query.filter_by(project_id=project_id)
        .order_by(Milestone.due_date.asc().nullslast(), Milestone.name)
        .all()
    )
    return jsonify({"milestones": [m.to_dict() for m in milestones]})


@api_v1_projects_bp.route("/projects/<int:project_id>/milestones", methods=["POST"])
@require_api_token("write:projects")
def create_project_milestone(project_id):
    from datetime import datetime

    from app import db
    from app.models import Milestone, Project
    from app.utils.db import safe_commit
    from app.utils.scope_filter import user_can_access_project

    if not user_can_access_project(g.api_user, project_id):
        return forbidden_response("You do not have access to this project")
    project = Project.query.get(project_id)
    if not project:
        return not_found_response("Project", project_id)
    data = request.get_json() or {}
    name = (data.get("name") or "").strip()
    if not name:
        return validation_error_response(errors={"name": ["Name is required"]}, message="Validation failed")
    due_date = None
    if data.get("due_date"):
        try:
            due_date = datetime.strptime(data["due_date"], "%Y-%m-%d").date()
        except ValueError:
            return validation_error_response(errors={"due_date": ["Invalid date"]}, message="Validation failed")
    milestone = Milestone(
        project_id=project.id,
        name=name,
        created_by=g.api_user.id,
        description=(data.get("description") or "").strip() or None,
        due_date=due_date,
        status=data.get("status") or "upcoming",
    )
    db.session.add(milestone)
    if not safe_commit("api_create_milestone", {"project_id": project.id}):
        return error_response("Could not create milestone", status_code=500)
    return jsonify({"milestone": milestone.to_dict()}), 201


def _parse_optional_user_id(data):
    """Parse optional user_id from JSON; empty/null means project-wide override."""
    if "user_id" not in data or data.get("user_id") is None or data.get("user_id") == "":
        return None, None
    try:
        return int(data["user_id"]), None
    except (TypeError, ValueError):
        return None, {"user_id": ["user_id must be an integer or null"]}


@api_v1_projects_bp.route("/projects/<int:project_id>/rate-overrides", methods=["GET"])
@require_api_token("read:projects")
def list_project_rate_overrides(project_id):
    """List rate overrides for a project."""
    from app.models import Project, RateOverride
    from app.utils.scope_filter import user_can_access_project

    project = Project.query.get(project_id)
    if not project:
        return not_found_response("Project", project_id)
    if not user_can_access_project(g.api_user, project_id):
        return forbidden_response("You do not have access to this project")

    overrides = (
        RateOverride.query.filter_by(project_id=project_id)
        .order_by(RateOverride.user_id.asc().nullsfirst(), RateOverride.effective_from.asc().nullsfirst())
        .all()
    )
    return jsonify({"rate_overrides": [o.to_dict() for o in overrides]})


@api_v1_projects_bp.route("/projects/<int:project_id>/rate-overrides", methods=["POST"])
@require_api_token("write:projects")
def create_project_rate_override(project_id):
    """Create a rate override for a project."""
    from app import db
    from app.models import RateOverride, User
    from app.utils.db import safe_commit
    from app.utils.rate_override_validation import validate_rate_override_fields

    project, err = require_project_access(project_id, edit=True)
    if err:
        return err

    data = request.get_json() or {}
    user_id, user_err = _parse_optional_user_id(data)
    if user_err:
        return validation_error_response(errors=user_err, message="Validation failed")
    if user_id is not None and not User.query.get(user_id):
        return validation_error_response(errors={"user_id": ["User not found"]}, message="Validation failed")

    parsed, errors = validate_rate_override_fields(
        hourly_rate=data.get("hourly_rate"),
        effective_from=data.get("effective_from"),
        effective_to=data.get("effective_to"),
        project_id=project.id,
        user_id=user_id,
    )
    if errors:
        return validation_error_response(errors=errors, message="Validation failed")

    override = RateOverride(
        project_id=project.id,
        user_id=parsed["user_id"],
        hourly_rate=parsed["hourly_rate"],
        effective_from=parsed["effective_from"],
        effective_to=parsed["effective_to"],
    )
    db.session.add(override)
    if not safe_commit("api_create_rate_override", {"project_id": project.id}):
        return error_response("Could not create rate override", status_code=500)
    return jsonify({"rate_override": override.to_dict()}), 201


@api_v1_projects_bp.route("/rate-overrides/<int:override_id>", methods=["GET"])
@require_api_token("read:projects")
def get_rate_override(override_id):
    """Get a single rate override."""
    from app.models import RateOverride
    from app.utils.scope_filter import user_can_access_project

    override = RateOverride.query.get(override_id)
    if not override:
        return not_found_response("RateOverride", override_id)
    if not user_can_access_project(g.api_user, override.project_id):
        return forbidden_response("You do not have access to this project")
    return jsonify({"rate_override": override.to_dict()})


@api_v1_projects_bp.route("/rate-overrides/<int:override_id>", methods=["PUT", "PATCH"])
@require_api_token("write:projects")
def update_rate_override(override_id):
    """Update a rate override."""
    from app.models import RateOverride, User
    from app.utils.db import safe_commit
    from app.utils.rate_override_validation import validate_rate_override_fields

    override = RateOverride.query.get(override_id)
    if not override:
        return not_found_response("RateOverride", override_id)
    _, err = require_project_access(override.project_id, edit=True)
    if err:
        return err

    data = request.get_json() or {}
    if "user_id" in data:
        user_id, user_err = _parse_optional_user_id(data)
        if user_err:
            return validation_error_response(errors=user_err, message="Validation failed")
        if user_id is not None and not User.query.get(user_id):
            return validation_error_response(errors={"user_id": ["User not found"]}, message="Validation failed")
    else:
        user_id = override.user_id

    hourly_rate = data["hourly_rate"] if "hourly_rate" in data else override.hourly_rate
    effective_from = data["effective_from"] if "effective_from" in data else override.effective_from
    effective_to = data["effective_to"] if "effective_to" in data else override.effective_to

    parsed, errors = validate_rate_override_fields(
        hourly_rate=hourly_rate,
        effective_from=effective_from,
        effective_to=effective_to,
        project_id=override.project_id,
        user_id=user_id,
        exclude_id=override.id,
    )
    if errors:
        return validation_error_response(errors=errors, message="Validation failed")

    override.user_id = parsed["user_id"]
    override.hourly_rate = parsed["hourly_rate"]
    override.effective_from = parsed["effective_from"]
    override.effective_to = parsed["effective_to"]
    if not safe_commit("api_update_rate_override", {"override_id": override.id}):
        return error_response("Could not update rate override", status_code=500)
    return jsonify({"rate_override": override.to_dict()})


@api_v1_projects_bp.route("/rate-overrides/<int:override_id>", methods=["DELETE"])
@require_api_token("write:projects")
def delete_rate_override(override_id):
    """Delete a rate override."""
    from app import db
    from app.models import RateOverride
    from app.utils.db import safe_commit

    override = RateOverride.query.get(override_id)
    if not override:
        return not_found_response("RateOverride", override_id)
    _, err = require_project_access(override.project_id, edit=True)
    if err:
        return err

    db.session.delete(override)
    if not safe_commit("api_delete_rate_override", {"override_id": override_id}):
        return error_response("Could not delete rate override", status_code=500)
    return jsonify({"message": "Rate override deleted successfully"})
