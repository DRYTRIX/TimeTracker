"""
API v1 - Time Entries and Timer endpoints.
Sub-blueprint for /api/v1/time-entries and /api/v1/timer/*.
"""

from flask import Blueprint, current_app, g, jsonify, request
from marshmallow import ValidationError

from app.routes.api_v1_common import _parse_date_range, paginate_query, parse_datetime
from app.schemas.time_entry_schema import TimeEntryCreateSchema, TimeEntryUpdateSchema, TimerStartSchema
from app.utils.api_auth import require_api_token
from app.utils.api_responses import (
    error_response,
    forbidden_response,
    handle_validation_error,
    validation_error_response,
)
from app.utils.error_handling import DEFAULT_CLIENT_ERROR, client_error_payload, client_error_response

api_v1_time_entries_bp = Blueprint("api_v1_time_entries", __name__, url_prefix="/api/v1")


def _drop_dashboard_cache(user_id):
    """the dashboard caches stats for 90 s; web routes clear it on change, API v1 did not."""
    if not user_id:
        return
    try:
        from app.utils.cache import invalidate_dashboard_for_user

        invalidate_dashboard_for_user(user_id)
    except Exception:
        current_app.logger.debug("Could not invalidate dashboard cache", exc_info=True)


@api_v1_time_entries_bp.route("/time-entries", methods=["GET"])
@require_api_token("read:time_entries")
def list_time_entries():
    """List time entries with filters."""
    from sqlalchemy.orm import joinedload

    from app.models import TimeEntry

    project_id = request.args.get("project_id", type=int)
    user_id = request.args.get("user_id", type=int)
    if user_id:
        if not g.api_user.is_admin and user_id != g.api_user.id:
            return forbidden_response("Access denied")
    else:
        if not g.api_user.is_admin:
            user_id = g.api_user.id

    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")
    start_dt, end_dt = _parse_date_range(start_date, end_date)

    billable = request.args.get("billable")
    billable_filter = None
    if billable is not None:
        billable_filter = billable.lower() == "true"

    source = request.args.get("source")
    include_active = request.args.get("include_active") == "true"
    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 50, type=int)

    query = TimeEntry.query.options(
        joinedload(TimeEntry.project),
        joinedload(TimeEntry.user),
        joinedload(TimeEntry.task),
    )
    if project_id:
        query = query.filter(TimeEntry.project_id == project_id)
    if user_id:
        query = query.filter(TimeEntry.user_id == user_id)
    if start_dt:
        query = query.filter(TimeEntry.start_time >= start_dt)
    if end_dt:
        query = query.filter(TimeEntry.start_time <= end_dt)
    if billable_filter is not None:
        query = query.filter(TimeEntry.billable == billable_filter)
    if source:
        query = query.filter(TimeEntry.source == source)
    if not include_active:
        query = query.filter(TimeEntry.end_time.isnot(None))

    query = query.order_by(TimeEntry.start_time.desc())
    result = paginate_query(query, page, per_page)
    return jsonify(
        {
            "time_entries": [e.to_dict() for e in result["items"]],
            "pagination": result["pagination"],
        }
    )


@api_v1_time_entries_bp.route("/time-entries/<int:entry_id>", methods=["GET"])
@require_api_token("read:time_entries")
def get_time_entry(entry_id):
    """Get a specific time entry."""
    from sqlalchemy.orm import joinedload

    from app.models import TimeEntry

    entry = (
        TimeEntry.query.options(
            joinedload(TimeEntry.project),
            joinedload(TimeEntry.user),
            joinedload(TimeEntry.task),
        )
        .filter_by(id=entry_id)
        .first_or_404()
    )
    if not g.api_user.is_admin and entry.user_id != g.api_user.id:
        return forbidden_response("Access denied")
    return jsonify({"time_entry": entry.to_dict()})


@api_v1_time_entries_bp.route("/time-entries/import-csv", methods=["POST"])
@require_api_token("write:time_entries")
def import_time_entries_csv():
    """Import time entries from CSV (header row required)."""
    from app.services.time_entry_csv_import_service import import_time_entries_from_csv_text

    csv_text = ""
    if request.files and request.files.get("file"):
        up = request.files["file"]
        csv_text = (up.read() or b"").decode("utf-8", errors="replace")
    elif request.is_json:
        data = request.get_json() or {}
        csv_text = (data.get("csv") or data.get("data") or "") or ""
    else:
        csv_text = request.get_data(as_text=True) or ""

    result, status = import_time_entries_from_csv_text(csv_text, user_id=g.api_user.id, is_admin=g.api_user.is_admin)
    return jsonify(result), status


@api_v1_time_entries_bp.route("/time-entries/bulk", methods=["POST"])
@require_api_token("write:time_entries")
def bulk_time_entries():
    """Bulk actions on time entries (same behavior as session /api/entries/bulk)."""
    from app.services.time_entry_bulk_service import apply_bulk_time_entry_actions

    data = request.get_json() or {}
    entry_ids = data.get("entry_ids") or []
    action = (data.get("action") or "").strip()
    value = data.get("value")
    if not entry_ids or not isinstance(entry_ids, list):
        return validation_error_response(
            errors={"entry_ids": ["Must be a non-empty list of integer ids"]},
            message="Invalid entry_ids",
        )
    ids = []
    for eid in entry_ids:
        try:
            ids.append(int(eid))
        except (TypeError, ValueError):
            return validation_error_response(errors={"entry_ids": ["All entry ids must be integers"]})
    result = apply_bulk_time_entry_actions(ids, action, value, user_id=g.api_user.id, is_admin=g.api_user.is_admin)
    skipped = {"skipped": result.get("skipped", 0), "skipped_reasons": result.get("skipped_reasons", {})}
    if not result.get("success"):
        code = result.get("http_status", 400)
        details = skipped if result.get("skipped") else None
        return error_response(result.get("error", "Bulk operation failed"), status_code=code, details=details)
    return jsonify({"success": True, "affected": result.get("affected", 0), **skipped})


def _to_app_timezone(validated):
    """Entries store the app's local time: convert times sent with an offset or Z, keep the others."""
    from app.utils.timezone import utc_to_local

    for field in ("start_time", "end_time"):
        value = validated.get(field)
        if value is not None and value.tzinfo is not None:
            validated[field] = utc_to_local(value).replace(tzinfo=None)
    return validated


def _resolve_create_target_user(validated):
    """Resolve the user_id for create/preview; admins may act for another active user."""
    target_user_id = g.api_user.id
    requested_user_id = validated.get("user_id")
    if requested_user_id and requested_user_id != g.api_user.id:
        if not g.api_user.is_admin:
            return None, error_response("Only admins can create time entries for other users", status_code=403)
        from app.models import User

        target = User.query.filter_by(id=requested_user_id, is_active=True).first()
        if not target:
            return None, error_response("Selected user is invalid or inactive", status_code=400)
        target_user_id = target.id
    return target_user_id, None


def _resolve_entry_times(time_tracking_service, target_user_id, validated):
    """Resolve start/end from explicit times or date+duration placement."""
    start_time = validated.get("start_time")
    end_time = validated.get("end_time")
    duration_seconds = validated.get("duration_seconds")
    day = validated.get("date")

    if start_time is None and day is not None and duration_seconds is not None:
        placed = time_tracking_service.place_duration_entry(target_user_id, day, duration_seconds)
        if not placed.get("success"):
            return (
                None,
                None,
                None,
                error_response(
                    placed.get("message", "Could not place duration entry"),
                    status_code=400,
                    error_code=placed.get("error"),
                ),
            )
        start_time = placed["start_time"]
        end_time = placed["end_time"]
        return start_time, end_time, duration_seconds, None

    if start_time is None:
        return None, None, None, error_response("start_time is required", status_code=400)
    if end_time is None:
        end_time = start_time
    return start_time, end_time, duration_seconds, None


def _preview_payload(validated, target_user_id, start_time, end_time, duration_seconds, checks):
    return {
        "preview": True,
        "would_write": {
            "user_id": target_user_id,
            "project_id": validated.get("project_id"),
            "client_id": validated.get("client_id"),
            "task_id": validated.get("task_id"),
            "start_time": start_time.isoformat() if start_time else None,
            "end_time": end_time.isoformat() if end_time else None,
            "duration_seconds": duration_seconds
            or (int((end_time - start_time).total_seconds()) if start_time and end_time else None),
            "notes": validated.get("notes"),
            "tags": validated.get("tags"),
            "source": validated.get("source") or "api",
            "billable": validated.get("billable", True),
            "custom_fields": validated.get("custom_fields"),
        },
        "checks": checks,
    }


@api_v1_time_entries_bp.route("/time-entries/preview", methods=["POST"])
@require_api_token("write:time_entries")
def preview_time_entry():
    """Preview what a time entry create would write (no persistence)."""
    from app.models import TimeEntry
    from app.services import TimeTrackingService

    data = request.get_json() or {}
    schema = TimeEntryCreateSchema()
    try:
        validated = _to_app_timezone(schema.load(data))
    except ValidationError as err:
        return handle_validation_error(err)

    target_user_id, err_resp = _resolve_create_target_user(validated)
    if err_resp:
        return err_resp

    time_tracking_service = TimeTrackingService()
    start_time, end_time, duration_seconds, err_resp = _resolve_entry_times(
        time_tracking_service, target_user_id, validated
    )
    if err_resp:
        return err_resp

    checks = {"ok": True, "locked_period": False, "overlapping_entry": False, "messages": []}
    if time_tracking_service._is_locked_period(target_user_id, start_time, end_time):
        checks["ok"] = False
        checks["locked_period"] = True
        checks["messages"].append("Timesheet period is closed for the selected date range")
    overlapping = TimeEntry.query.filter(
        TimeEntry.user_id == target_user_id,
        TimeEntry.start_time < end_time,
        TimeEntry.end_time > start_time,
        TimeEntry.end_time.isnot(None),
    ).first()
    if overlapping:
        checks["ok"] = False
        checks["overlapping_entry"] = True
        checks["messages"].append("This time overlaps with an existing entry")

    return jsonify(_preview_payload(validated, target_user_id, start_time, end_time, duration_seconds, checks))


@api_v1_time_entries_bp.route("/time-entries", methods=["POST"])
@require_api_token("write:time_entries")
def create_time_entry():
    """Create a new time entry."""
    from app.services import TimeTrackingService
    from app.utils.api_idempotency import (
        SCOPE_POST_TIME_ENTRY,
        lookup_idempotent_response,
        normalize_idempotency_key,
        replay_response,
        store_idempotent_response,
    )

    idem_key = normalize_idempotency_key(request.headers.get("Idempotency-Key"))
    if idem_key:
        existing = lookup_idempotent_response(g.api_token.id, SCOPE_POST_TIME_ENTRY, idem_key)
        if existing:
            status_code, body_json = existing
            return replay_response(status_code, body_json)

    data = request.get_json() or {}
    schema = TimeEntryCreateSchema()
    try:
        validated = _to_app_timezone(schema.load(data))
    except ValidationError as err:
        return handle_validation_error(err)

    target_user_id, err_resp = _resolve_create_target_user(validated)
    if err_resp:
        return err_resp

    from app.utils.scope_filter import user_can_access_client, user_can_access_project

    project_id = validated.get("project_id")
    client_id = validated.get("client_id")
    if project_id and not user_can_access_project(g.api_user, project_id):
        return forbidden_response("You do not have access to this project")
    if client_id and not project_id and not user_can_access_client(g.api_user, client_id):
        return forbidden_response("You do not have access to this client")

    time_tracking_service = TimeTrackingService()
    start_time, end_time, duration_seconds, err_resp = _resolve_entry_times(
        time_tracking_service, target_user_id, validated
    )
    if err_resp:
        return err_resp

    result = time_tracking_service.create_manual_entry(
        user_id=target_user_id,
        project_id=project_id,
        client_id=client_id,
        start_time=start_time,
        end_time=end_time,
        duration_seconds=duration_seconds,
        break_seconds=validated.get("break_seconds"),
        task_id=validated.get("task_id"),
        notes=validated.get("notes"),
        tags=validated.get("tags"),
        billable=validated.get("billable", True),
        paid=validated.get("paid", False),
        invoice_number=validated.get("invoice_number"),
        custom_fields=validated.get("custom_fields"),
        source=validated.get("source") or "api",
    )

    if not result.get("success"):
        return error_response(
            result.get("message", "Could not create time entry"),
            status_code=400,
        )

    entry = result.get("entry")
    if entry:
        _drop_dashboard_cache(entry.user_id)
    if entry:
        from app.models import Activity
        from app.utils.audit import get_request_info

        entity_name = entry.project.name if entry.project else (entry.client.name if entry.client else "Unknown")
        task_name = entry.task.name if entry.task else None
        duration_formatted = entry.duration_formatted if hasattr(entry, "duration_formatted") else "0:00"
        ip_address, user_agent, _ = get_request_info()
        Activity.log(
            user_id=g.api_user.id,
            action="created",
            entity_type="time_entry",
            entity_id=entry.id,
            entity_name=f"{entity_name}" + (f" - {task_name}" if task_name else ""),
            description=f"Created time entry for {entity_name}"
            + (f" - {task_name}" if task_name else "")
            + f" - {duration_formatted}",
            extra_data={
                "project_name": entry.project.name if entry.project else None,
                "client_name": entry.client.name if entry.client else None,
                "task_name": task_name,
                "duration_formatted": duration_formatted,
                "duration_hours": entry.duration_hours if hasattr(entry, "duration_hours") else None,
                "target_user_id": target_user_id,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )

    payload = {
        "message": "Time entry created successfully",
        "time_entry": result["entry"].to_dict(),
    }
    resp = jsonify(payload)
    resp.status_code = 201
    if idem_key:
        from sqlalchemy.exc import IntegrityError

        from app import db

        try:
            store_idempotent_response(g.api_token.id, SCOPE_POST_TIME_ENTRY, idem_key, 201, payload)
        except IntegrityError:
            db.session.rollback()
            existing = lookup_idempotent_response(g.api_token.id, SCOPE_POST_TIME_ENTRY, idem_key)
            if existing:
                status_code, body_json = existing
                return replay_response(status_code, body_json)
    return resp


@api_v1_time_entries_bp.route("/time-entries/<int:entry_id>", methods=["PUT", "PATCH"])
@require_api_token("write:time_entries")
def update_time_entry(entry_id):
    """Update a time entry."""
    from app.services import TimeTrackingService

    data = request.get_json() or {}
    schema = TimeEntryUpdateSchema()
    try:
        validated = _to_app_timezone(schema.load(data, partial=True))
    except ValidationError as err:
        return handle_validation_error(err)

    time_tracking_service = TimeTrackingService()
    result = time_tracking_service.update_entry(
        entry_id=entry_id,
        user_id=g.api_user.id,
        is_admin=g.api_user.is_admin,
        project_id=validated.get("project_id"),
        client_id=validated.get("client_id"),
        task_id=validated.get("task_id"),
        start_time=validated.get("start_time"),
        end_time=validated.get("end_time"),
        break_seconds=validated.get("break_seconds"),
        notes=validated.get("notes"),
        tags=validated.get("tags"),
        billable=validated.get("billable"),
        paid=validated.get("paid"),
        invoice_number=validated.get("invoice_number"),
        reason=data.get("reason"),
        expected_updated_at=validated.get("if_updated_at"),
        custom_fields=validated.get("custom_fields"),
    )

    if not result.get("success"):
        if result.get("error") in ("conflict", "time_entry_invoiced"):
            return error_response(
                result.get("message", "Conflict"),
                error_code=result.get("error"),
                status_code=409,
            )
        return error_response(
            result.get("message", "Could not update time entry"),
            status_code=400,
        )

    entry = result.get("entry")
    if entry:
        _drop_dashboard_cache(entry.user_id)
    if entry:
        from app.models import Activity
        from app.utils.audit import get_request_info

        entity_name = entry.project.name if entry.project else (entry.client.name if entry.client else "Unknown")
        task_name = entry.task.name if entry.task else None
        ip_address, user_agent, _ = get_request_info()
        Activity.log(
            user_id=g.api_user.id,
            action="updated",
            entity_type="time_entry",
            entity_id=entry.id,
            entity_name=f"{entity_name}" + (f" - {task_name}" if task_name else ""),
            description=f"Updated time entry for {entity_name}" + (f" - {task_name}" if task_name else ""),
            extra_data={
                "project_name": entry.project.name if entry.project else None,
                "client_name": entry.client.name if entry.client else None,
                "task_name": task_name,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )

    return jsonify(
        {
            "message": "Time entry updated successfully",
            "time_entry": result["entry"].to_dict(),
        }
    )


@api_v1_time_entries_bp.route("/time-entries/<int:entry_id>", methods=["DELETE"])
@require_api_token("write:time_entries")
def delete_time_entry(entry_id):
    """Delete a time entry."""
    from app.services import TimeTrackingService

    # Optional body — tolerate DELETE with no Content-Type set
    data = request.get_json(silent=True) or {}
    reason = data.get("reason")
    from app import db
    from app.models import TimeEntry

    owner = db.session.get(TimeEntry, entry_id)
    owner_id = owner.user_id if owner else None
    time_tracking_service = TimeTrackingService()
    result = time_tracking_service.delete_entry(
        entry_id=entry_id,
        user_id=g.api_user.id,
        is_admin=g.api_user.is_admin,
        reason=reason,
    )
    if not result.get("success"):
        if result.get("error") == "time_entry_invoiced":
            return error_response(result.get("message"), error_code="time_entry_invoiced", status_code=409)
        return error_response(
            result.get("message", "Could not delete time entry"),
            status_code=400,
        )
    _drop_dashboard_cache(owner_id)
    return jsonify({"message": "Time entry deleted successfully"})


@api_v1_time_entries_bp.route("/timer/status", methods=["GET"])
@require_api_token("read:time_entries")
def timer_status():
    """Get current timer status."""
    from app.models import Settings

    settings = Settings.get_settings()
    idle_timeout_minutes = getattr(settings, "idle_timeout_minutes", 30) or 30
    idle_unanswered_action = getattr(settings, "idle_unanswered_action", "review") or "review"
    if idle_unanswered_action not in ("review", "auto_stop"):
        idle_unanswered_action = "review"

    active_timer = g.api_user.active_timer
    if not active_timer:
        return jsonify(
            {
                "active": False,
                "timer": None,
                "idle_timeout_minutes": idle_timeout_minutes,
                "idle_unanswered_action": idle_unanswered_action,
                "idle_notified": False,
            }
        )
    return jsonify(
        {
            "active": True,
            "timer": active_timer.to_dict(),
            "idle_timeout_minutes": idle_timeout_minutes,
            "idle_unanswered_action": idle_unanswered_action,
            "idle_notified": bool(active_timer.idle_notified_at),
            "needs_review": bool(active_timer.idle_flagged_at),
        }
    )


@api_v1_time_entries_bp.route("/timer/heartbeat", methods=["POST"])
@require_api_token("write:time_entries")
def timer_heartbeat():
    """Record activity for the active timer (idle timeout safety net).

    Clears any pending idle notification so the server grace window resets.
    """
    from app import db
    from app.utils.db import safe_commit

    active_timer = g.api_user.active_timer
    if not active_timer:
        return error_response(
            "No active timer",
            error_code="no_active_timer",
            status_code=400,
        )

    try:
        active_timer.record_heartbeat()
    except ValueError as e:
        return error_response(DEFAULT_CLIENT_ERROR, error_code="heartbeat_failed", status_code=400)

    if not safe_commit("timer_heartbeat", {"user_id": g.api_user.id, "entry_id": active_timer.id}):
        db.session.rollback()
        return error_response(
            "Failed to record heartbeat",
            error_code="database_error",
            status_code=500,
        )

    return ("", 204)


@api_v1_time_entries_bp.route("/timer/review", methods=["POST"])
@require_api_token("write:time_entries")
def timer_review():
    """Resolve an idle needs-review flag on the active timer.

    Body: {"action": "trim" | "keep" | "continue", "end_time": optional ISO (for "keep")}
    - trim: stop credited to last activity + idle timeout (the old auto-stop behaviour)
    - keep: stop at now (or the provided end_time)
    - continue: clear the flag and keep the timer running (user is actually working)
    """
    from datetime import datetime

    from app import db
    from app.models import Settings
    from app.models.time_entry import local_now
    from app.utils.db import safe_commit

    data = request.get_json(silent=True) or {}
    action = (data.get("action") or "").strip().lower()
    if action not in ("trim", "keep", "continue"):
        return error_response("action must be trim, keep or continue", error_code="invalid_action", status_code=400)

    active_timer = g.api_user.active_timer
    if not active_timer:
        return error_response("No active timer", error_code="no_active_timer", status_code=400)

    try:
        if action == "continue":
            active_timer.clear_idle_flags()
            active_timer.last_heartbeat_at = local_now()
            if not safe_commit("timer_review", {"user_id": g.api_user.id, "entry_id": active_timer.id}):
                db.session.rollback()
                return error_response("Failed to resolve review", error_code="database_error", status_code=500)
            return jsonify({"ok": True, "stopped": False})

        if action == "keep" and data.get("end_time"):
            # Converts a time with an offset or Z to the app's timezone, like the stored times
            end_time = parse_datetime(data["end_time"])
            if end_time is None:
                return error_response("invalid end_time", error_code="invalid_end_time", status_code=400)
            if end_time <= active_timer.start_time:
                return error_response(
                    "end_time must be after start_time", error_code="invalid_end_time", status_code=400
                )
            active_timer.stop_timer(end_time=end_time)
        elif action == "trim":
            settings = Settings.get_settings()
            idle_minutes = max(1, min(480, int(getattr(settings, "idle_timeout_minutes", 30) or 30)))
            stop_at = active_timer.idle_credited_stop_time(idle_minutes)
            active_timer.stop_timer(end_time=stop_at)
        else:  # keep at now
            active_timer.stop_timer()

        return jsonify({"ok": True, "stopped": True, "time_entry": active_timer.to_dict()})
    except ValueError as e:
        db.session.rollback()
        return error_response(DEFAULT_CLIENT_ERROR, error_code="review_failed", status_code=400)
    except Exception as e:
        db.session.rollback()
        current_app.logger.warning("Timer review failed for user %s: %s", g.api_user.id, e)
        return error_response("Failed to resolve review", error_code="database_error", status_code=500)


@api_v1_time_entries_bp.route("/timer/idle-response", methods=["POST"])
@require_api_token("write:time_entries")
def timer_idle_response():
    """Answer the "Still working?" idle prompt (Issue #722).

    Body: {"answer": "yes" | "stop" | "trim", "notified_at": optional ISO token}
    - yes: record activity, keep the timer running (resets the idle window)
    - stop: stop the timer at now
    - trim: stop the timer credited to last activity + idle timeout

    The first answer on any device wins: ``notified_at`` is the idle check
    token the client was shown, and stale answers return
    ``{"already_resolved": true}`` so callers dismiss instead of acting.
    """
    from app import db
    from app.services.time_tracking_service import TimeTrackingService

    data = request.get_json(silent=True) or {}
    answer = (data.get("answer") or "").strip().lower()
    if answer not in ("yes", "stop", "trim"):
        return error_response("answer must be yes, stop or trim", error_code="invalid_action", status_code=400)

    try:
        result = TimeTrackingService().resolve_idle_prompt(g.api_user, answer, notified_at=data.get("notified_at"))
    except ValueError as e:
        db.session.rollback()
        return error_response(DEFAULT_CLIENT_ERROR, error_code="invalid_action", status_code=400)
    except LookupError:
        return error_response("No active timer", error_code="no_active_timer", status_code=400)
    except RuntimeError:
        db.session.rollback()
        return error_response("Failed to resolve idle prompt", error_code="database_error", status_code=500)
    except Exception as e:
        db.session.rollback()
        current_app.logger.warning("Idle response failed for user %s: %s", g.api_user.id, e)
        return error_response("Failed to resolve idle prompt", error_code="database_error", status_code=500)

    payload = {"ok": True, "already_resolved": result["already_resolved"], "stopped": result["stopped"]}
    if result.get("time_entry") is not None:
        payload["time_entry"] = result["time_entry"].to_dict()
    return jsonify(payload)


@api_v1_time_entries_bp.route("/timer/start", methods=["POST"])
@require_api_token("write:time_entries")
def start_timer():
    """Start a new timer (project-based or client-only)."""
    from app.services import TimeTrackingService
    from app.utils.scope_filter import user_can_access_client, user_can_access_project

    data = request.get_json() or {}
    schema = TimerStartSchema()
    try:
        validated = schema.load(data)
    except ValidationError as err:
        return handle_validation_error(err)

    project_id = validated.get("project_id")
    client_id = validated.get("client_id")

    if project_id and not user_can_access_project(g.api_user, project_id):
        return forbidden_response("You do not have access to this project")
    if client_id and not project_id and not user_can_access_client(g.api_user, client_id):
        return forbidden_response("You do not have access to this client")

    time_tracking_service = TimeTrackingService()
    result = time_tracking_service.start_timer(
        user_id=g.api_user.id,
        project_id=project_id,
        client_id=client_id,
        task_id=validated.get("task_id"),
        notes=validated.get("notes"),
        template_id=validated.get("template_id"),
    )
    if not result.get("success"):
        if result.get("error") == "timer_already_running":
            active = g.api_user.active_timer
            payload = {
                "success": False,
                "error": result.get("message", "Could not start timer"),
                "message": result.get("message", "Could not start timer"),
                "error_code": "timer_already_running",
                "timer": active.to_dict() if active else None,
            }
            return jsonify(payload), 409
        return error_response(
            result.get("message", "Could not start timer"),
            status_code=400,
        )
    return jsonify({"message": "Timer started successfully", "timer": result["timer"].to_dict()}), 201


@api_v1_time_entries_bp.route("/timer/pause", methods=["POST"])
@require_api_token("write:time_entries")
def pause_timer():
    """Pause the active timer (clock stops; break accumulates on resume)."""
    from app.services import TimeTrackingService

    time_tracking_service = TimeTrackingService()
    result = time_tracking_service.pause_timer(user_id=g.api_user.id)
    if not result.get("success"):
        return error_response(
            result.get("message", "Could not pause timer"),
            error_code=result.get("error", "pause_failed"),
            status_code=400,
        )
    return jsonify({"message": "Timer paused", "time_entry": result["entry"].to_dict()})


@api_v1_time_entries_bp.route("/timer/resume", methods=["POST"])
@require_api_token("write:time_entries")
def resume_timer():
    """Resume a paused timer (time since pause is counted as break)."""
    from app.services import TimeTrackingService

    time_tracking_service = TimeTrackingService()
    result = time_tracking_service.resume_timer(user_id=g.api_user.id)
    if not result.get("success"):
        return error_response(
            result.get("message", "Could not resume timer"),
            error_code=result.get("error", "resume_failed"),
            status_code=400,
        )
    return jsonify({"message": "Timer resumed", "time_entry": result["entry"].to_dict()})


@api_v1_time_entries_bp.route("/timer/stop", methods=["POST"])
@require_api_token("write:time_entries")
def stop_timer():
    """Stop the active timer.

    Optional JSON body field ``stop_time`` (ISO-8601) stops the timer at a
    specific timestamp (used for idle auto-stop adjustments).
    """
    from datetime import datetime

    from app.services import TimeTrackingService
    from app.utils.timezone import utc_to_local

    active_timer = g.api_user.active_timer
    if not active_timer:
        return error_response(
            "No active timer to stop",
            error_code="no_active_timer",
            status_code=400,
        )

    data = request.get_json(silent=True) or {}
    end_time_local = None
    stop_time_str = data.get("stop_time")
    if stop_time_str:
        try:
            ts = str(stop_time_str).strip()
            if ts.endswith("Z"):
                ts = ts[:-1] + "+00:00"
            parsed = datetime.fromisoformat(ts)
            if parsed.tzinfo is not None:
                end_time_local = utc_to_local(parsed).replace(tzinfo=None)
            else:
                end_time_local = parsed
        except Exception:
            return error_response(
                "Invalid stop_time format",
                error_code="invalid_stop_time",
                status_code=400,
            )

    time_tracking_service = TimeTrackingService()
    result = time_tracking_service.stop_timer(
        user_id=g.api_user.id,
        entry_id=active_timer.id,
        end_time=end_time_local,
    )
    if not result.get("success"):
        return error_response(
            result.get("message", "Could not stop timer"),
            error_code=result.get("error", "stop_failed"),
            status_code=400,
        )
    return jsonify(
        {
            "message": "Timer stopped successfully",
            "time_entry": result["entry"].to_dict(),
        }
    )
