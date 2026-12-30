import os
from datetime import datetime, timedelta
from decimal import Decimal

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    jsonify,
    make_response,
    redirect,
    render_template,
    request,
    send_from_directory,
    session,
    url_for,
)
from flask_babel import gettext as _
from flask_login import current_user, login_required
from sqlalchemy import or_, text
from sqlalchemy.orm import joinedload

from app import csrf, db, limiter, track_event, track_page_view
from app.models import (
    Activity,
    Client,
    Invoice,
    Milestone,
    Project,
    Settings,
    Task,
    TimeEntry,
    TimeEntryTemplate,
    User,
    WeeklyTimeGoal,
)
from app.models.dashboard_layout import (
    DEFAULT_GRID,
    DEFAULT_WIDGET_ORDER,
    VALID_WIDGET_IDS,
    get_effective_grid,
    get_effective_layout,
    grid_to_order,
    normalize_grid,
)
from app.models.time_entry import local_now
from app.utils.license_utils import is_license_activated
from app.utils.mobile_testers import PLAY_OPT_IN_URL, PLAY_STORE_URL, tester_group_url
from app.utils.posthog_segmentation import update_user_segments_if_needed
from app.utils.safe_redirect import safe_redirect_target

main_bp = Blueprint("main", __name__)


@main_bp.route("/")
@main_bp.route("/dashboard")
@login_required
def dashboard():
    """Main dashboard showing active timer and recent entries - REFACTORED to use services and fix N+1 queries"""
    # Track dashboard page view
    track_page_view("dashboard")

    # Update user segments periodically (cached, not every request)
    update_user_segments_if_needed(current_user.id, current_user)

    # Do not cache dashboard template_data: it contains ORM objects (active_timer,
    # recent_entries, top_projects, templates, etc.) that become detached when
    # served in a different request, causing "Instance not bound to a Session"
    # and "Database Error" on second visit (Issue #549).

    # Get user's active timer
    active_timer = current_user.active_timer

    # Get recent entries for the user (last 7 days; using repository to avoid N+1)
    from app.repositories import TimeEntryRepository

    time_entry_repo = TimeEntryRepository()
    recent_end = datetime.utcnow()
    recent_start = recent_end - timedelta(days=7)
    recent_entries = time_entry_repo.get_by_date_range(
        start_date=recent_start,
        end_date=recent_end,
        user_id=current_user.id,
        include_relations=True,
        limit=5,
    )

    # Get active projects and clients for timer dropdown (scoped for subcontractors)
    from app.utils.scope_filter import apply_client_scope_to_model, apply_project_scope_to_model

    projects_query = Project.query.filter_by(status="active").order_by(Project.name)
    scope_p = apply_project_scope_to_model(Project, current_user)
    if scope_p is not None:
        projects_query = projects_query.filter(scope_p)
    active_projects = projects_query.all()
    clients_query = Client.query.filter_by(status="active").order_by(Client.name)
    scope_c = apply_client_scope_to_model(Client, current_user)
    if scope_c is not None:
        clients_query = clients_query.filter(scope_c)
    active_clients = clients_query.all()
    only_one_client = len(active_clients) == 1
    single_client = active_clients[0] if only_one_client else None

    # Get user statistics and dashboard aggregations (cached 90s to reduce DB load)
    from app.services import AnalyticsService
    from app.utils.cache import get_cache
    from app.utils.overtime import calculate_period_overtime, get_overtime_ytd, get_week_start_for_date

    dashboard_stats_key = f"dashboard:stats:{current_user.id}"
    dashboard_chart_key = f"dashboard:chart:{current_user.id}"
    cache = get_cache()
    stats = cache.get(dashboard_stats_key)
    chart_data = cache.get(dashboard_chart_key)

    if stats is None or chart_data is None:
        analytics_service = AnalyticsService()
        if stats is None:
            stats = analytics_service.get_dashboard_stats(user_id=current_user.id)
            try:
                cache.set(dashboard_stats_key, stats, ttl=90)
            except Exception:
                # Cache is best-effort; a miss just means recomputing next request.
                current_app.logger.debug("Could not cache dashboard stats", exc_info=True)
        if chart_data is None:
            chart_data = analytics_service.get_time_by_project_chart(current_user.id, days=7, limit=10)
            try:
                cache.set(dashboard_chart_key, chart_data, ttl=90)
            except Exception:
                current_app.logger.debug("Could not cache dashboard chart data", exc_info=True)

    today_hours = stats["time_tracking"]["today_hours"]
    week_hours = stats["time_tracking"]["week_hours"]
    month_hours = stats["time_tracking"]["month_hours"]
    utilization = stats.get("utilization") or {"rate": 0.0, "billable_hours": 0.0, "total_hours": 0.0}
    workday_today_hours = stats.get("workday_hours", {}).get("today", 0.0)
    workday_week_hours = stats.get("workday_hours", {}).get("week", 0.0)
    workday_month_hours = stats.get("workday_hours", {}).get("month", 0.0)

    # Focus / Pomodoro today stats
    from app.models.focus_session import FocusSession

    today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    focus_today = FocusSession.query.filter(
        FocusSession.user_id == current_user.id,
        FocusSession.started_at >= today_start,
    ).all()
    focus_today_sessions = len(focus_today)
    focus_today_cycles = sum(s.cycles_completed or 0 for s in focus_today)
    focus_today_minutes = 0
    for s in focus_today:
        end = s.ended_at or datetime.utcnow()
        if s.started_at:
            focus_today_minutes += int((end - s.started_at).total_seconds() / 60)

    gamification_points = 0
    gamification_badge_count = 0
    gamification_recent_badges = []
    from app.utils.module_helpers import is_module_enabled

    if is_module_enabled("gamification"):
        try:
            from app.services.gamification_service import GamificationService

            gsvc = GamificationService()
            user_badges = gsvc.get_user_badges(current_user.id)
            gamification_points = gsvc.get_user_points(current_user.id)
            gamification_badge_count = len(user_badges)
            gamification_recent_badges = [(ub.get("badge") if isinstance(ub, dict) else None) for ub in user_badges[:4]]
            gamification_recent_badges = [b for b in gamification_recent_badges if b]
        except Exception:
            pass

    active_workday_session = None
    attendance_break_active = False
    overnight_open_workday = False
    suggested_leave_time = None
    auto_closed_workday_session = None
    auto_closed_suggested_leave_time = None
    auto_closed_max_leave_time = None
    pending_violations = []

    if is_module_enabled("workday"):
        from app.services.attendance_compliance_service import AttendanceComplianceService
        from app.services.workday_session_service import WorkdaySessionService
        from app.services.working_time_limit_service import WorkingTimeLimitService

        workday_svc = WorkdaySessionService()
        active_workday_session = workday_svc.get_active_session(current_user.id)
        attendance_status = AttendanceComplianceService().get_status(current_user.id)
        attendance_break_active = attendance_status.get("break_active", False)
        overnight_open_workday = workday_svc.is_overnight_open_session(active_workday_session)
        suggested_leave_time = (
            workday_svc.suggested_leave_datetime_local(active_workday_session, current_user)
            if overnight_open_workday and active_workday_session
            else None
        )
        auto_closed_workday_session = (
            None if overnight_open_workday else workday_svc.get_unconfirmed_auto_closed_session(current_user.id)
        )
        auto_closed_suggested_leave_time = (
            workday_svc.suggested_leave_datetime_local(auto_closed_workday_session, current_user)
            if auto_closed_workday_session
            else None
        )
        auto_closed_max_leave_time = (
            auto_closed_workday_session.end_time.strftime("%Y-%m-%dT%H:%M")
            if auto_closed_workday_session and auto_closed_workday_session.end_time
            else None
        )
        pending_violations = WorkingTimeLimitService().get_violations_needing_justification(current_user.id)

    # Overtime for dashboard cards (today and week)
    today_dt = datetime.utcnow().date()
    week_start_dt = get_week_start_for_date(today_dt, current_user)
    today_overtime = calculate_period_overtime(current_user, today_dt, today_dt)
    week_overtime = calculate_period_overtime(current_user, week_start_dt, today_dt)
    overtime_ytd = get_overtime_ytd(current_user)
    standard_hours_per_day = float(getattr(current_user, "standard_hours_per_day", 8.0) or 8.0)

    # Top projects (last 30 days) - not cached (contains ORM refs for template links)
    analytics_service = AnalyticsService()
    top_projects = analytics_service.get_dashboard_top_projects(current_user.id, days=30, limit=5)
    time_by_project_7d = chart_data["series"]
    chart_labels_7d = chart_data["chart_labels"]
    chart_hours_7d = chart_data["chart_hours"]

    # Get current week goal
    current_week_goal = WeeklyTimeGoal.get_current_week_goal(current_user.id)
    if current_week_goal:
        current_week_goal.update_status()

    # Get user's time entry templates (most recently used first)
    from sqlalchemy import desc
    from sqlalchemy.orm import joinedload

    templates = (
        TimeEntryTemplate.query.options(joinedload(TimeEntryTemplate.project), joinedload(TimeEntryTemplate.task))
        .filter_by(user_id=current_user.id)
        .order_by(desc(TimeEntryTemplate.last_used_at))
        .limit(5)
        .all()
    )

    # Get recent activities for activity feed widget
    recent_activities = Activity.get_recent(user_id=None if current_user.is_admin else current_user.id, limit=10)

    # Recent tags for Start Timer modal autocomplete (distinct from user's time entries)
    recent_tags = []
    tag_rows = (
        db.session.query(TimeEntry.tags)
        .filter(
            TimeEntry.user_id == current_user.id,
            TimeEntry.tags.isnot(None),
            TimeEntry.tags != "",
        )
        .order_by(TimeEntry.updated_at.desc())
        .limit(200)
        .all()
    )
    tags_seen = set()
    for (tags_str,) in tag_rows:
        if tags_str:
            for part in tags_str.split(","):
                t = part.strip()
                if t and t not in tags_seen:
                    tags_seen.add(t)
                    recent_tags.append(t)
                    if len(recent_tags) >= 30:
                        break
        if len(recent_tags) >= 30:
            break

    # Last timer context: most recent completed time entry for "Repeat last" / quick start
    last_entry = (
        TimeEntry.query.options(
            joinedload(TimeEntry.project),
            joinedload(TimeEntry.client),
        )
        .filter(
            TimeEntry.user_id == current_user.id,
            TimeEntry.end_time.isnot(None),
        )
        .order_by(TimeEntry.end_time.desc())
        .limit(1)
        .first()
    )
    last_timer_context = None
    if last_entry and (last_entry.project_id or last_entry.client_id):
        last_timer_context = {
            "project_id": last_entry.project_id,
            "task_id": last_entry.task_id,
            "client_id": last_entry.client_id,
            "notes": (last_entry.notes or "").strip(),
            "tags": (last_entry.tags or "").strip(),
            "project_name": last_entry.project.name if last_entry.project else None,
            "client_name": last_entry.client.name if last_entry.client else None,
        }

    # Recent project+task combos for quick-start strip (last 5 unique pairs)
    recent_combos = []
    combo_seen = set()
    combo_entries = (
        TimeEntry.query.options(joinedload(TimeEntry.project), joinedload(TimeEntry.task))
        .filter(
            TimeEntry.user_id == current_user.id,
            TimeEntry.end_time.isnot(None),
            TimeEntry.project_id.isnot(None),
        )
        .order_by(TimeEntry.end_time.desc())
        .limit(50)
        .all()
    )
    for combo_entry in combo_entries:
        combo_key = (combo_entry.project_id, combo_entry.task_id)
        if combo_key in combo_seen:
            continue
        combo_seen.add(combo_key)
        recent_combos.append(
            {
                "project_id": combo_entry.project_id,
                "task_id": combo_entry.task_id,
                "project_name": combo_entry.project.name if combo_entry.project else None,
                "task_name": combo_entry.task.name if combo_entry.task else None,
            }
        )
        if len(recent_combos) >= 5:
            break

    today_seconds = int(round(today_hours * 3600))
    daily_target_seconds = int(round(standard_hours_per_day * 3600))

    from app.services.utilization_service import UtilizationService

    week_utilization = UtilizationService.for_user_period(
        current_user.id,
        datetime.combine(week_start_dt, datetime.min.time()),
        datetime.combine(today_dt, datetime.max.time()),
    )
    is_past_midday = local_now().hour >= 12

    # Tasks due today or overdue (assigned to or created by current user)
    today_date = local_now().date()
    tasks_due_query = (
        Task.query.options(joinedload(Task.project))
        .filter(
            Task.due_date.isnot(None),
            Task.due_date <= today_date,
            Task.status.notin_(["done", "cancelled"]),
        )
        .order_by(Task.due_date.asc(), Task.priority.desc())
    )
    if not current_user.is_admin:
        from app.services.task_service import task_assigned_to_user_clause

        tasks_due_query = tasks_due_query.filter(
            or_(task_assigned_to_user_clause(current_user.id), Task.created_by == current_user.id)
        )
    tasks_due_today = tasks_due_query.limit(5).all()

    # Tasks and milestones due in the next 7 days (excluding today/overdue)
    upcoming_deadline_end = today_date + timedelta(days=7)
    upcoming_tasks_query = (
        Task.query.options(joinedload(Task.project))
        .filter(
            Task.due_date.isnot(None),
            Task.due_date > today_date,
            Task.due_date <= upcoming_deadline_end,
            Task.status.notin_(["done", "cancelled"]),
        )
        .order_by(Task.due_date.asc(), Task.priority.desc())
    )
    if not current_user.is_admin:
        from app.services.task_service import task_assigned_to_user_clause

        upcoming_tasks_query = upcoming_tasks_query.filter(
            or_(task_assigned_to_user_clause(current_user.id), Task.created_by == current_user.id)
        )
    upcoming_tasks = upcoming_tasks_query.limit(8).all()

    from app.utils.scope_filter import get_allowed_project_ids

    scope_project_ids = get_allowed_project_ids(current_user)
    upcoming_milestones_query = (
        Milestone.query.options(joinedload(Milestone.project))
        .filter(
            Milestone.due_date.isnot(None),
            Milestone.due_date > today_date,
            Milestone.due_date <= upcoming_deadline_end,
            Milestone.status != "completed",
        )
        .order_by(Milestone.due_date.asc())
    )
    if scope_project_ids is not None:
        upcoming_milestones_query = upcoming_milestones_query.filter(Milestone.project_id.in_(scope_project_ids))
    upcoming_milestones = upcoming_milestones_query.limit(8).all()

    upcoming_deadlines = []
    for task in upcoming_tasks:
        upcoming_deadlines.append(
            {
                "kind": "task",
                "name": task.name,
                "due_date": task.due_date,
                "project_name": task.project.name if task.project else None,
                "url": url_for("tasks.view_task", task_id=task.id),
            }
        )
    for milestone in upcoming_milestones:
        upcoming_deadlines.append(
            {
                "kind": "milestone",
                "name": milestone.name,
                "due_date": milestone.due_date,
                "project_name": milestone.project.name if milestone.project else None,
                "url": url_for("projects.view_project", project_id=milestone.project_id),
            }
        )
    upcoming_deadlines.sort(key=lambda item: item["due_date"])
    upcoming_deadlines = upcoming_deadlines[:10]

    # Overdue invoice summary for billing users
    overdue_invoices_summary = None
    from app.utils.module_helpers import is_module_enabled

    if is_module_enabled("invoices") and (current_user.is_admin or current_user.has_permission("create_invoices")):
        overdue_query = Invoice.query.filter(
            Invoice.status.in_(["sent", "issued", "overdue"]),
            Invoice.due_date < today_date,
            Invoice.payment_status.in_(["unpaid", "partially_paid"]),
        )
        if not current_user.is_admin:
            # Same rule as the invoice list this banner links to
            overdue_query = overdue_query.filter(Invoice.created_by == current_user.id)
        overdue_rows = overdue_query.order_by(Invoice.due_date.asc()).all()
        # Amounts in different currencies are never added together.
        overdue_totals = {}
        overdue_count = 0
        for inv in overdue_rows:
            outstanding = Decimal(str(inv.outstanding_amount or 0))
            if outstanding > 0:
                overdue_count += 1
                code = (inv.currency_code or "EUR").strip().upper() or "EUR"
                overdue_totals[code] = overdue_totals.get(code, Decimal("0")) + outstanding
        if overdue_count:
            overdue_invoices_summary = {
                "count": overdue_count,
                "totals": [{"currency": code, "amount": overdue_totals[code]} for code in sorted(overdue_totals)],
                "url": url_for("invoices.list_invoices", status="overdue"),
            }

    # Post-timer toast data (show "Logged Xh on Project" + link to time entries)
    timer_stopped_toast = session.pop("timer_stopped_toast", None)
    if timer_stopped_toast:
        timer_stopped_toast["time_entries_url"] = url_for("timer.time_entries_overview")

    # Get user stats for smart banner and donation widget
    support_banner_suppressed_dashboard = False
    try:
        from app.models import DonationInteraction

        user_stats = DonationInteraction.get_user_engagement_metrics(current_user.id)
        # Tip/BMC clicks must not suppress Supporter-key soft prompts
        support_banner_suppressed_dashboard = DonationInteraction.has_recent_key_checkout_click(current_user.id, days=7)
    except Exception:
        # Fallback if table doesn't exist yet. Log it: any *other* database fault lands
        # here too, and silently degrading made a real error look like a slow dashboard.
        current_app.logger.warning("Donation engagement metrics unavailable; using fallback stats", exc_info=True)
        days_since_signup = (datetime.utcnow() - current_user.created_at).days if current_user.created_at else 0
        time_entries_count = TimeEntry.query.filter_by(user_id=current_user.id).count()
        total_hours = current_user.total_hours if hasattr(current_user, "total_hours") else 0.0
        user_stats = {
            "days_since_signup": days_since_signup,
            "time_entries_count": time_entries_count,
            "total_hours": total_hours,
        }

    # Get donation widget stats (separate from user_stats for clarity)
    time_entries_count = user_stats.get("time_entries_count", 0)
    total_hours = user_stats.get("total_hours", 0.0)

    settings_obj = Settings.get_settings()
    from app.services.support_prompt_service import SupportPromptService
    from app.services.usage_stats_service import UsageStatsService

    usage_support_stats = UsageStatsService.get_for_user(current_user.id, month_hours=float(month_hours or 0))
    is_supporter = is_license_activated(settings_obj)
    ui_show_donate = getattr(current_user, "ui_show_donate", True)
    support_dashboard_prompt = SupportPromptService.pick_dashboard_prompt(
        session,
        user_stats,
        ui_show_donate=ui_show_donate,
        is_supporter=is_supporter,
        support_banner_suppressed=support_banner_suppressed_dashboard,
        today_hours=float(today_hours or 0),
    )
    if support_dashboard_prompt:
        v = support_dashboard_prompt.get("variant")
        if v == SupportPromptService.VARIANT_HOURS_MILESTONE:
            SupportPromptService.mark_hours_milestone_shown(
                session, int(support_dashboard_prompt.get("milestone") or 0)
            )
        else:
            SupportPromptService.mark_prompt_shown(session, v)
        if v == SupportPromptService.VARIANT_SEVEN_DAY:
            support_dashboard_prompt = {
                **support_dashboard_prompt,
                "message": _(
                    "A week in — glad you're here. TimeTracker is built by one person, "
                    "and every bit of support helps."
                ),
            }
        elif v == SupportPromptService.VARIANT_ANNIVERSARY_30D:
            support_dashboard_prompt = {
                **support_dashboard_prompt,
                "message": _(
                    "You've been using TimeTracker for a month — thank you for being part of the community. "
                    "Become a Supporter to fund development: badge, clean client PDFs, quieter prompts."
                ),
            }
        elif v == SupportPromptService.VARIANT_HOURS_MILESTONE:
            milestone = int(support_dashboard_prompt.get("milestone") or 0)
            support_dashboard_prompt = {
                **support_dashboard_prompt,
                "message": _(
                    "TimeTracker has kept you on track for %(hours)s hours. "
                    "Become a Supporter to fund development — badge, client-ready PDFs without "
                    "the TimeTracker footer, and quieter prompts for your instance.",
                    hours=milestone,
                ),
                "celebration": True,
                "title": _("%(hours)s hours tracked!", hours=milestone),
                "keyLabel": _("Become a Supporter (€25)"),
                "bmcLabel": _("Or tip any amount"),
                "dismissLabel": _("Maybe later"),
            }
        elif v == SupportPromptService.VARIANT_ACTIVE_TODAY:
            support_dashboard_prompt = {
                **support_dashboard_prompt,
                "message": _(
                    "You've been tracking for a while today. Become a Supporter to fund "
                    "independent development — badge, clean PDFs, quieter prompts as a side benefit."
                ),
            }

    # Prepare template data
    template_data = {
        "active_timer": active_timer,
        "active_workday_session": active_workday_session,
        "attendance_break_active": attendance_break_active,
        "overnight_open_workday": overnight_open_workday,
        "suggested_leave_time": suggested_leave_time,
        "auto_closed_workday_session": auto_closed_workday_session,
        "auto_closed_suggested_leave_time": auto_closed_suggested_leave_time,
        "auto_closed_max_leave_time": auto_closed_max_leave_time,
        "workday_today_hours": workday_today_hours,
        "workday_week_hours": workday_week_hours,
        "workday_month_hours": workday_month_hours,
        "pending_violations": pending_violations,
        "recent_entries": recent_entries,
        "active_projects": active_projects,
        "active_clients": active_clients,
        "only_one_client": only_one_client,
        "single_client": single_client,
        "today_hours": today_hours,
        "week_hours": week_hours,
        "month_hours": month_hours,
        "utilization": utilization,
        "focus_today_cycles": focus_today_cycles,
        "focus_today_minutes": focus_today_minutes,
        "focus_today_sessions": focus_today_sessions,
        "gamification_points": gamification_points,
        "gamification_badge_count": gamification_badge_count,
        "gamification_recent_badges": gamification_recent_badges,
        "standard_hours_per_day": standard_hours_per_day,
        "today_regular_hours": today_overtime["regular_hours"],
        "today_overtime_hours": today_overtime["overtime_hours"],
        "week_regular_hours": week_overtime["regular_hours"],
        "week_overtime_hours": week_overtime["overtime_hours"],
        "overtime_ytd_hours": overtime_ytd["overtime_hours"],
        "overtime_ytd_regular": overtime_ytd["regular_hours"],
        "top_projects": top_projects,
        "time_by_project_7d": time_by_project_7d,
        "chart_labels_7d": chart_labels_7d,
        "chart_hours_7d": chart_hours_7d,
        "current_week_goal": current_week_goal,
        "templates": templates,
        "recent_activities": recent_activities,
        "last_timer_context": last_timer_context,
        "recent_combos": recent_combos,
        "today_seconds": today_seconds,
        "daily_target_seconds": daily_target_seconds,
        "week_utilization": week_utilization,
        "is_past_midday": is_past_midday,
        "recent_tags": recent_tags,
        "tasks_due_today": tasks_due_today,
        "upcoming_deadlines": upcoming_deadlines,
        "overdue_invoices_summary": overdue_invoices_summary,
        "today_date": today_date,
        "user_stats": user_stats,  # For smart banner
        "time_entries_count": time_entries_count,  # For donation widget
        "total_hours": total_hours,  # For donation widget
        "timer_stopped_toast": timer_stopped_toast,
        "usage_support_stats": usage_support_stats,
        "support_dashboard_prompt": support_dashboard_prompt,
        "is_supporter_instance": is_supporter,
    }

    widget_ids, widget_order = get_effective_layout(current_user)
    dashboard_grid = get_effective_grid(current_user)
    template_data["widget_ids"] = widget_ids
    template_data["widget_order"] = widget_order
    template_data["dashboard_grid"] = dashboard_grid
    template_data["dashboard_present_ids"] = [item["id"] for item in dashboard_grid]
    template_data["default_widget_order"] = list(DEFAULT_WIDGET_ORDER)
    template_data["default_dashboard_grid"] = [dict(i) for i in DEFAULT_GRID]

    return render_template("main/dashboard.html", **template_data)


@main_bp.route("/dashboard/preferences", methods=["GET"])
@login_required
def dashboard_preferences_get():
    """Return effective main dashboard widget layout for the current user."""
    widget_ids, widget_order = get_effective_layout(current_user)
    grid = get_effective_grid(current_user)
    return jsonify({"widget_ids": widget_ids, "widget_order": widget_order, "grid": grid})


@main_bp.route("/dashboard/preferences", methods=["POST"])
@login_required
def dashboard_preferences_post():
    """Save main dashboard widget preferences.

    Body: { grid: [{id,x,y,w,h}, ...] } and/or { widget_ids, widget_order }
    or { reset: true }.
    """
    data = request.get_json(silent=True) or {}
    reset = data.get("reset")

    if reset:
        current_user.dashboard_widget_ids = None
        current_user.dashboard_widget_order = None
        current_user.dashboard_grid = None
        db.session.commit()
        ids, order = get_effective_layout(current_user)
        grid = get_effective_grid(current_user)
        return jsonify({"widget_ids": ids, "widget_order": order, "grid": grid})

    raw_grid = data.get("grid")
    if raw_grid is not None:
        cleaned_grid = normalize_grid(raw_grid)
        if not cleaned_grid:
            return jsonify({"error": _("Select at least one widget.")}), 400
        cleaned_ids = grid_to_order(cleaned_grid)
        current_user.dashboard_grid = cleaned_grid
        current_user.dashboard_widget_ids = cleaned_ids
        current_user.dashboard_widget_order = cleaned_ids
        db.session.commit()
        return jsonify(
            {
                "widget_ids": cleaned_ids,
                "widget_order": cleaned_ids,
                "grid": cleaned_grid,
            }
        )

    # Legacy path: ids/order only (pack into grid)
    widget_ids = data.get("widget_ids")
    widget_order = data.get("widget_order")

    if not isinstance(widget_ids, list):
        return jsonify({"error": _("widget_ids must be a list")}), 400
    if len(widget_ids) == 0:
        return jsonify({"error": _("Select at least one widget.")}), 400
    invalid = [w for w in widget_ids if w not in VALID_WIDGET_IDS]
    if invalid:
        return jsonify({"error": _("Invalid widget id: %(id)s", id=invalid[0])}), 400

    if widget_order is not None:
        if not isinstance(widget_order, list):
            return jsonify({"error": _("widget_order must be a list")}), 400
        invalid_order = [w for w in widget_order if w not in VALID_WIDGET_IDS]
        if invalid_order:
            return jsonify({"error": _("Invalid widget id: %(id)s", id=invalid_order[0])}), 400

    seen = set()
    cleaned_ids = []
    for w in widget_ids:
        if w not in seen:
            seen.add(w)
            cleaned_ids.append(w)

    ids_set = set(cleaned_ids)
    if widget_order is not None:
        cleaned_order = []
        seen_o = set()
        for w in widget_order:
            if w in ids_set and w not in seen_o:
                seen_o.add(w)
                cleaned_order.append(w)
        for w in cleaned_ids:
            if w not in seen_o:
                cleaned_order.append(w)
    else:
        cleaned_order = [w for w in DEFAULT_WIDGET_ORDER if w in ids_set]
        for w in cleaned_ids:
            if w not in cleaned_order:
                cleaned_order.append(w)

    from app.models.dashboard_layout import pack_grid_from_ids

    cleaned_grid = pack_grid_from_ids(cleaned_order)
    current_user.dashboard_widget_ids = cleaned_ids
    current_user.dashboard_widget_order = cleaned_order
    current_user.dashboard_grid = cleaned_grid
    db.session.commit()
    return jsonify(
        {
            "widget_ids": cleaned_ids,
            "widget_order": cleaned_order,
            "grid": cleaned_grid,
        }
    )


@main_bp.route("/dashboard/productivity")
@login_required
def productivity_dashboard():
    """Personal productivity dashboard: streaks, focus, project mix, heatmap."""
    track_page_view("productivity_dashboard")

    from app.services.productivity_service import ProductivityService

    summary = ProductivityService.get_summary(current_user)
    daily_breakdown = ProductivityService.get_daily_breakdown(current_user, days=14)
    daily_project_breakdown = ProductivityService.get_daily_project_breakdown(current_user, days=14)
    streak = ProductivityService.get_streak(current_user)
    focus = ProductivityService.get_focus_stats(current_user, days=30)
    projects = ProductivityService.get_project_breakdown(current_user, days=30)
    heatmap = ProductivityService.get_weekly_heatmap(current_user, weeks=12)
    insights = ProductivityService.get_insights(current_user, summary, daily_breakdown, streak, focus, projects)

    standard_hours_per_day = float(getattr(current_user, "standard_hours_per_day", 8.0) or 8.0)

    return render_template(
        "main/productivity_dashboard.html",
        summary=summary,
        daily_breakdown=daily_breakdown,
        daily_project_breakdown=daily_project_breakdown,
        streak=streak,
        focus=focus,
        projects=projects,
        heatmap=heatmap,
        insights=insights,
        standard_hours_per_day=standard_hours_per_day,
        period_days=30,
    )


@main_bp.route("/_health")
@limiter.exempt
def health_check():
    """Liveness probe: shallow checks only, no DB access"""
    return {"status": "healthy"}, 200


@main_bp.route("/_ready")
@limiter.exempt
def readiness_check():
    """Readiness probe: verify DB connectivity and critical dependencies"""
    try:
        db.session.execute(text("SELECT 1"))
        return {"status": "ready", "timestamp": local_now().isoformat()}, 200
    except Exception as e:
        return {"status": "not_ready", "error": "db_unreachable"}, 503


@main_bp.route("/about")
def about():
    """About page"""
    return render_template("main/about.html")


@main_bp.route("/testers")
def testers():
    """How to join the closed test of the Android app (public, to be shared)."""
    group_url = tester_group_url()
    if not group_url:
        abort(404)
    return render_template(
        "main/testers.html",
        group_url=group_url,
        opt_in_url=PLAY_OPT_IN_URL,
        store_url=PLAY_STORE_URL,
    )


@main_bp.route("/help")
def help():
    """Help page"""
    return render_template("main/help.html")


@main_bp.route("/donate")
@login_required
def donate():
    """Donation page explaining why donations are important"""
    from app.models import TimeEntry

    # Get user engagement metrics
    days_since_signup = (datetime.utcnow() - current_user.created_at).days if current_user.created_at else 0
    time_entries_count = TimeEntry.query.filter_by(user_id=current_user.id).count()
    total_hours = current_user.total_hours if hasattr(current_user, "total_hours") else 0.0

    # Record page view (only if table exists)
    try:
        from app.models import DonationInteraction

        DonationInteraction.record_interaction(
            user_id=current_user.id,
            interaction_type="page_viewed",
            source="donate_page",
            user_metrics={
                "days_since_signup": days_since_signup,
                "time_entries_count": time_entries_count,
                "total_hours": total_hours,
            },
        )
    except Exception:
        # Don't fail the page if tracking fails (e.g. table doesn't exist yet).
        current_app.logger.debug("Could not record donate page view", exc_info=True)

    return render_template(
        "main/donate.html",
        days_since_signup=days_since_signup,
        time_entries_count=time_entries_count,
        total_hours=total_hours,
    )


@main_bp.route("/donate/track-click", methods=["POST"])
@login_required
def track_donation_click():
    """Track donation link clicks"""
    try:
        from app.models import DonationInteraction

        data = request.get_json() or {}
        source = data.get("source", "unknown")
        variant = data.get("variant")

        # Get user metrics
        metrics = DonationInteraction.get_user_engagement_metrics(current_user.id)

        # Record click (variant for A/B segmentation)
        DonationInteraction.record_interaction(
            user_id=current_user.id,
            interaction_type="link_clicked",
            source=source,
            user_metrics=metrics,
            variant=variant,
        )

        return jsonify({"success": True})
    except Exception as e:
        # Return success even if tracking fails (e.g., table doesn't exist yet)
        return jsonify({"success": True, "note": "Tracking unavailable"})


@main_bp.route("/donate/track-banner-dismissal", methods=["POST"])
@login_required
def track_banner_dismissal():
    """Track banner dismissals"""
    try:
        from app.models import DonationInteraction

        data = request.get_json() or {}
        variant = data.get("variant")

        # Get user metrics
        metrics = DonationInteraction.get_user_engagement_metrics(current_user.id)

        # Record dismissal (variant for A/B segmentation)
        DonationInteraction.record_interaction(
            user_id=current_user.id,
            interaction_type="banner_dismissed",
            source="banner",
            user_metrics=metrics,
            variant=variant,
        )

        return jsonify({"success": True})
    except Exception as e:
        # Return success even if tracking fails (e.g., table doesn't exist yet)
        return jsonify({"success": True, "note": "Tracking unavailable"})


@main_bp.route("/donate/track-impression", methods=["POST"])
@login_required
def track_support_impression():
    """Track support banner impression (banner_impression -> cta_click funnel)."""
    try:
        from app.models import DonationInteraction

        data = request.get_json() or {}
        source = data.get("source", "banner")
        variant = data.get("variant")

        metrics = DonationInteraction.get_user_engagement_metrics(current_user.id)
        DonationInteraction.record_interaction(
            user_id=current_user.id,
            interaction_type="banner_impression",
            source=source,
            user_metrics=metrics,
            variant=variant,
        )
        return jsonify({"success": True})
    except Exception:
        return jsonify({"success": True, "note": "Tracking unavailable"})


@main_bp.route("/donate/request-soft-prompt", methods=["POST"])
@login_required
def request_soft_support_prompt():
    """Authorize a single long-session soft prompt (session rules enforced server-side)."""
    from app.models import DonationInteraction, Settings
    from app.services.support_prompt_service import SupportPromptService

    data = request.get_json() or {}
    kind = (data.get("kind") or "long_session").strip()
    if kind != "long_session":
        return jsonify({"show": False})

    settings_obj = Settings.get_settings()
    is_supporter = is_license_activated(settings_obj)
    ui_show = getattr(current_user, "ui_show_donate", True)
    try:
        suppressed = DonationInteraction.has_recent_key_checkout_click(current_user.id, days=7)
    except Exception:
        suppressed = False

    if not SupportPromptService.long_session_prompt_allowed(
        session,
        ui_show_donate=ui_show,
        is_supporter=is_supporter,
        support_banner_suppressed=suppressed,
    ):
        return jsonify({"show": False})

    SupportPromptService.mark_prompt_shown(session, SupportPromptService.VARIANT_LONG_SESSION)
    return jsonify({"show": True, "variant": "long_session"})


@main_bp.route("/donate/track-support-event", methods=["POST"])
@login_required
def track_support_event():
    """Telemetry + DonationInteraction funnel for support UI (best-effort)."""
    from app.models import DonationInteraction

    data = request.get_json() or {}
    event = (data.get("event") or "").strip()
    variant = data.get("variant")
    source = (data.get("source") or "support_ui").strip()

    event_map = {
        "modal_opened": ("support.modal_opened", "support_modal_opened"),
        "donation_clicked": ("support.donation_clicked", "support_donation_clicked"),
        "license_clicked": ("support.license_clicked", "support_license_clicked"),
        "prompt_shown": ("support.prompt_shown", "support_prompt_shown"),
        "prompt_dismissed": ("support.prompt_dismissed", "support_prompt_dismissed"),
    }
    if event not in event_map:
        return jsonify({"success": False, "error": "unknown event"}), 400

    analytics_name, interaction_type = event_map[event]
    props = {"variant": variant, "source": source}
    track_event(current_user.id, analytics_name, props)

    try:
        metrics = DonationInteraction.get_user_engagement_metrics(current_user.id)
        DonationInteraction.record_interaction(
            user_id=current_user.id,
            interaction_type=interaction_type,
            source=source,
            user_metrics=metrics,
            variant=variant,
        )
    except Exception:
        current_app.logger.debug("Could not record donation interaction", exc_info=True)

    return jsonify({"success": True})


@main_bp.route("/debug/i18n")
@login_required
def debug_i18n():
    """Debug endpoint to check i18n status (admin only)"""
    from flask_login import current_user

    if not current_user.is_admin:
        return jsonify({"error": "Admin only"}), 403

    import os

    from flask_babel import get_locale

    locale = str(get_locale())
    session_lang = session.get("preferred_language")
    user_lang = getattr(current_user, "preferred_language", None)

    # Check if .mo file exists for current locale
    base_path = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    translations_dir = os.path.join(base_path, "translations")
    mo_path = os.path.join(translations_dir, locale, "LC_MESSAGES", "messages.mo")
    po_path = os.path.join(translations_dir, locale, "LC_MESSAGES", "messages.po")

    return jsonify(
        {
            "current_locale": locale,
            "session_language": session_lang,
            "user_language": user_lang,
            "mo_file_exists": os.path.exists(mo_path),
            "po_file_exists": os.path.exists(po_path),
            "mo_path": mo_path,
            "nb_mo_exists": os.path.exists(os.path.join(translations_dir, "nb", "LC_MESSAGES", "messages.mo")),
            "no_mo_exists": os.path.exists(os.path.join(translations_dir, "no", "LC_MESSAGES", "messages.mo")),
        }
    )


@main_bp.route("/i18n/set-language", methods=["POST", "GET"])
def set_language():
    """Set preferred UI language via session or user profile."""
    lang = (
        request.args.get("lang")
        or (request.form.get("lang") if request.method == "POST" else None)
        or (request.json.get("lang") if request.is_json else None)
        or "en"
    )
    lang = lang.strip().lower()
    from flask import current_app

    supported = list(current_app.config.get("LANGUAGES", {}).keys()) or ["en"]
    if lang not in supported:
        lang = current_app.config.get("BABEL_DEFAULT_LOCALE", "en")

    # Make session permanent to ensure it persists across requests
    session.permanent = True

    # Persist in session for guests
    session["preferred_language"] = lang
    session.modified = True  # Force session save

    # If authenticated, persist to user profile
    try:
        from flask_login import current_user

        if current_user and getattr(current_user, "is_authenticated", False):
            # Update user preference in database
            current_user.preferred_language = lang
            # Add to session and commit
            db.session.add(current_user)
            db.session.commit()
            # Expire all cached objects to ensure fresh load on next request
            db.session.expire_all()
    except Exception as e:
        # If database save fails, rollback but continue with session
        try:
            db.session.rollback()
        except Exception:
            # A rollback that itself fails leaves the session unusable — surface it.
            current_app.logger.error("Rollback failed after settings save error", exc_info=True)

    # Redirect back if referer exists, add timestamp to force reload
    referer = request.headers.get("Referer")
    base_url = safe_redirect_target(referer, allow_absolute_same_host=True)
    # Add cache-busting parameter to ensure fresh page load
    import time

    separator = "&" if "?" in base_url else "?"
    next_url = safe_redirect_target(
        f"{base_url}{separator}_lang_refresh={int(time.time())}",
        allow_absolute_same_host=True,
        fallback=base_url,
    )
    # next_url produced by safe_redirect_target
    # codeql[py/url-redirection]
    response = make_response(redirect(next_url))
    # Ensure no caching
    response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response


@main_bp.route("/search")
@login_required
def search():
    """Search time entries"""
    query = request.args.get("q", "").strip()
    page = request.args.get("page", 1, type=int)

    if not query:
        return redirect(url_for("main.dashboard"))

    # Search in time entries
    from sqlalchemy import or_

    entries = (
        TimeEntry.query.filter(
            TimeEntry.user_id == current_user.id,
            TimeEntry.end_time.isnot(None),
            or_(TimeEntry.notes.ilike(f"%{query}%"), TimeEntry.tags.ilike(f"%{query}%")),
        )
        .order_by(TimeEntry.start_time.desc())
        .paginate(page=page, per_page=20, error_out=False)
    )

    return render_template("main/search.html", entries=entries, query=query)


@main_bp.route("/manifest.webmanifest")
def manifest():
    """Legacy URL: canonical manifest is /static/manifest.json."""
    return redirect(url_for("static", filename="manifest.json"), code=302)


@main_bp.route("/offline")
@limiter.exempt
def offline_page():
    """Public offline fallback for PWA (no login required)."""
    resp = make_response(render_template("offline.html"))
    resp.headers["Cache-Control"] = "public, max-age=3600"
    return resp


@main_bp.route("/service-worker.js")
@limiter.exempt
def service_worker():
    """Site-scoped service worker; implementation lives in app/static/js/sw.js."""
    return send_from_directory(current_app.static_folder, "js/sw.js", mimetype="application/javascript")


@main_bp.route("/csp-report", methods=["POST"])
@csrf.exempt
@limiter.limit("60 per hour")
def csp_report():
    """
    Collection point for Content-Security-Policy violation reports.

    The strict, nonce-based policy ships as Content-Security-Policy-Report-Only (see
    apply_security_headers in app/__init__.py) so violations can be observed before the
    policy is enforced. Without a report-uri the browser has nowhere to send them —
    Firefox warns that such a policy "will not block and cannot report violations" — so
    the reports only reached each user's own console, where nobody sees them.

    Unauthenticated and CSRF-exempt by necessity: the browser posts these itself, with
    no session or token. Rate-limited because the endpoint is world-writable and a
    misconfigured or hostile client could otherwise flood the log.
    """
    payload = request.get_json(force=True, silent=True) or {}
    report = payload.get("csp-report", payload)

    if not isinstance(report, dict):
        return "", 204

    current_app.logger.warning(
        "CSP violation: directive=%s blocked=%s document=%s",
        report.get("violated-directive") or report.get("effective-directive") or "?",
        report.get("blocked-uri") or "?",
        report.get("document-uri") or "?",
    )
    return "", 204
