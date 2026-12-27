"""
Service for time tracking business logic.
"""

from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional

from flask_login import current_user

from app import db
from app.constants import TimeEntrySource, TimeEntryStatus, WebhookEvent
from app.models import Project, Settings, Task, TimeEntry
from app.models.time_entry import local_now
from app.repositories import ProjectRepository, TimeEntryRepository
from app.utils.db import safe_commit
from app.utils.event_bus import emit_event
from app.utils.time_entry_validation import validate_time_entry_requirements
from app.utils.timezone import parse_local_datetime


class TimeTrackingService:
    """Service for time tracking operations"""

    def __init__(self):
        self.time_entry_repo = TimeEntryRepository()
        self.project_repo = ProjectRepository()

    def _is_locked_period(self, user_id: int, start_time: datetime, end_time: Optional[datetime] = None) -> bool:
        from app.services.workforce_governance_service import WorkforceGovernanceService

        return WorkforceGovernanceService().is_time_entry_locked(
            user_id=user_id,
            start_time=start_time,
            end_time=end_time,
        )

    # entries logged as hours only start here on an empty day
    DURATION_ENTRY_DAY_START = time(9, 0)

    def place_duration_entry(
        self, user_id: int, day: date, duration_seconds: int, exclude_entry_id: Optional[int] = None
    ) -> Dict[str, Any]:
        """Pick start/end for an entry logged as a duration on a day, without a start time.

        The entry goes right after the user's last entry that starts on ``day`` (a running timer
        counts as ending now), or at DURATION_ENTRY_DAY_START on an empty day. If it does not fit
        before midnight, it takes the latest earlier free gap of the day that is long enough, placed
        at the end of that gap (for example just before 09:00 on a long release day). Only when no
        gap fits is there no room. Times are naive, in the app timezone, like every stored entry.
        ``exclude_entry_id`` leaves one entry out of the busy time, for moving an entry that is being edited.
        """
        try:
            duration_seconds = int(duration_seconds)
        except (TypeError, ValueError):
            return {"success": False, "message": "Invalid duration", "error": "invalid_duration"}
        if duration_seconds <= 0:
            return {"success": False, "message": "Duration must be positive", "error": "invalid_duration"}

        day_start = datetime.combine(day, time(0, 0))
        next_day = day_start + timedelta(days=1)
        duration = timedelta(seconds=duration_seconds)
        if duration > timedelta(days=1):
            return {"success": False, "message": "Duration is longer than a day", "error": "invalid_duration"}

        # Busy intervals that touch this day: finished entries, and a running timer up to now
        busy = []
        busy_query = TimeEntry.query.filter(
            TimeEntry.user_id == user_id,
            TimeEntry.start_time < next_day,
            db.or_(TimeEntry.end_time.is_(None), TimeEntry.end_time > day_start),
        )
        if exclude_entry_id is not None:
            busy_query = busy_query.filter(TimeEntry.id != exclude_entry_id)
        for e in busy_query.all():
            end = e.end_time if e.end_time is not None else max(local_now(), e.start_time)
            busy.append((max(e.start_time, day_start), min(end, next_day)))
        busy.sort()

        def _no_clash(start, end):
            return all(not (b_start < end and b_end > start) for b_start, b_end in busy)

        same_day_ends = [b_end for b_start, b_end in busy if b_start >= day_start]
        start = datetime.combine(day, self.DURATION_ENTRY_DAY_START)
        if same_day_ends:
            start = max(start, max(same_day_ends))
        if start + duration <= next_day and _no_clash(start, start + duration):
            return {"success": True, "start_time": start, "end_time": start + duration}

        # Free gaps of the day, latest first; the entry sits at the end of the gap
        gaps, cursor = [], day_start
        for b_start, b_end in busy:
            if b_start > cursor:
                gaps.append((cursor, b_start))
            cursor = max(cursor, b_end)
        if cursor < next_day:
            gaps.append((cursor, next_day))
        for gap_start, gap_end in reversed(gaps):
            if gap_end - gap_start >= duration:
                return {"success": True, "start_time": gap_end - duration, "end_time": gap_end}

        logged = sum(((b_end - b_start).total_seconds() for b_start, b_end in busy), 0.0) / 3600
        return {
            "success": False,
            "message": f"No room left on {day.isoformat()}: {logged:.2f}h already logged that day.",
            "error": "no_room_in_day",
        }

    def can_start_timer(self, user_id: int) -> tuple[bool, Optional[str]]:
        """Return (True, None) if the user may start a new timer, else (False, message).

        Always enforces a single active timer per user. Migration 010 creates a
        partial unique index (``ux_time_entries_one_active_per_user``) that the
        database always enforces; ``Settings.single_active_timer`` is kept for
        display/compatibility but is not consulted for enforcement.
        """
        if self.time_entry_repo.get_active_timer(user_id):
            return False, "You already have an active timer. Stop it before starting a new one."
        return True, None

    def start_timer(
        self,
        user_id: int,
        project_id: Optional[int] = None,
        task_id: Optional[int] = None,
        notes: Optional[str] = None,
        template_id: Optional[int] = None,
        client_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        Start a new timer for a user.

        Requires project_id or client_id (project takes precedence when both are set).

        Returns:
            dict with 'success', 'message', and 'timer' keys
        """
        if self._is_locked_period(user_id, local_now()):
            return {
                "success": False,
                "message": "Timesheet period is closed for this date",
                "error": "timesheet_period_locked",
            }

        ok, conflict_msg = self.can_start_timer(user_id)
        if not ok:
            return {
                "success": False,
                "message": conflict_msg or "You already have an active timer. Stop it before starting a new one.",
                "error": "timer_already_running",
            }

        # Resolve template defaults before project/client validation
        if template_id:
            from app.models import TimeEntryTemplate

            template = TimeEntryTemplate.query.filter_by(id=template_id, user_id=user_id).first()
            if template:
                if not project_id and template.project_id:
                    project_id = template.project_id
                if not task_id and template.task_id:
                    task_id = template.task_id
                if not notes and template.default_notes:
                    notes = template.default_notes
                template.record_usage()

        if not project_id and not client_id:
            return {
                "success": False,
                "message": "Either project or client must be selected",
                "error": "missing_project_or_client",
            }

        # Project takes precedence (storage stays project XOR client)
        if project_id:
            client_id = None

        project = None
        client = None
        if project_id:
            project = self.project_repo.get_by_id(project_id)
            if not project:
                return {"success": False, "message": "Invalid project selected", "error": "invalid_project"}

            if project.status == "archived":
                return {
                    "success": False,
                    "message": "Cannot start timer for an archived project. Please unarchive the project first.",
                    "error": "project_archived",
                }

            if project.status != "active":
                return {
                    "success": False,
                    "message": "Cannot start timer for an inactive project",
                    "error": "project_inactive",
                }

            if task_id:
                task = Task.query.filter_by(id=task_id, project_id=project_id).first()
                if not task:
                    return {
                        "success": False,
                        "message": "Selected task is invalid for the chosen project",
                        "error": "invalid_task",
                    }

            project.touch_last_used()
        else:
            # Client-only timer
            from app.repositories import ClientRepository

            client = ClientRepository().get_by_id(client_id)
            if not client or client.status != "active":
                return {"success": False, "message": "Invalid client selected", "error": "invalid_client"}

            if task_id:
                return {
                    "success": False,
                    "message": "Tasks can only be selected for project-based timers",
                    "error": "task_not_allowed",
                }

        from app.utils.time_entry_access import deny_if_cannot_assign_time_entry

        denied = deny_if_cannot_assign_time_entry(user_id, project_id=project_id, client_id=client_id)
        if denied:
            return denied

        # Validate time entry requirements (task, description)
        settings = Settings.get_settings()
        err = validate_time_entry_requirements(
            settings, project_id=project_id, client_id=client_id, task_id=task_id, notes=notes
        )
        if err:
            return err

        from app.utils.billable import resolve_default_billable

        timer_billable = resolve_default_billable(client=client, project=project, requested=None)

        timer = self.time_entry_repo.create_timer(
            user_id=user_id,
            project_id=project_id,
            client_id=client_id,
            task_id=task_id,
            notes=notes,
            source=TimeEntrySource.AUTO.value,
            billable=timer_billable,
        )

        commit_data = {"user_id": user_id}
        if project_id:
            commit_data["project_id"] = project_id
        if client_id:
            commit_data["client_id"] = client_id
        if not safe_commit("start_timer", commit_data):
            # Partial unique index (ux_time_entries_one_active_per_user) may reject a race
            if self.time_entry_repo.get_active_timer(user_id):
                return {
                    "success": False,
                    "message": "You already have an active timer. Stop it before starting a new one.",
                    "error": "timer_already_running",
                }
            return {
                "success": False,
                "message": "Could not start timer due to a database error",
                "error": "database_error",
            }

        event_payload = {"entry_id": timer.id, "user_id": user_id}
        if project_id:
            event_payload["project_id"] = project_id
        if client_id:
            event_payload["client_id"] = client_id
        emit_event(WebhookEvent.TIME_ENTRY_CREATED.value, event_payload)

        return {"success": True, "message": "Timer started successfully", "timer": timer}

    def stop_timer(
        self, user_id: int, entry_id: Optional[int] = None, end_time: Optional[datetime] = None
    ) -> Dict[str, Any]:
        """
        Stop the active timer for a user.

        Args:
            user_id: Owner of the timer
            entry_id: Optional specific entry id
            end_time: Optional local-naive stop timestamp (idle adjustment). Defaults to now.

        Returns:
            dict with 'success', 'message', and 'entry' keys
        """
        if entry_id:
            entry = self.time_entry_repo.get_by_id(entry_id)
        else:
            entry = self.time_entry_repo.get_active_timer(user_id)

        if not entry:
            return {"success": False, "message": "No active timer found", "error": "no_active_timer"}

        if entry.user_id != user_id:
            return {"success": False, "message": "You can only stop your own timer", "error": "unauthorized"}

        if entry.end_time is not None:
            return {"success": False, "message": "Timer is already stopped", "error": "timer_already_stopped"}

        stop_at = end_time if end_time is not None else local_now()
        if end_time is not None:
            if stop_at <= entry.start_time:
                return {
                    "success": False,
                    "message": "stop_time must be after start time",
                    "error": "invalid_stop_time",
                }
            now_local = local_now()
            if stop_at > now_local:
                stop_at = now_local

        # Stop the timer
        entry.end_time = stop_at
        entry.idle_notified_at = None
        entry.calculate_duration()

        if not safe_commit("stop_timer", {"user_id": user_id, "entry_id": entry.id}):
            return {
                "success": False,
                "message": "Could not stop timer due to a database error",
                "error": "database_error",
            }

        from app.utils.workflow_bridge import fire_time_logged_workflow

        fire_time_logged_workflow(entry, user_id)

        return {"success": True, "message": "Timer stopped successfully", "entry": entry}

    def resolve_idle_prompt(
        self,
        user,
        answer: str,
        notified_at: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Resolve a "Still working?" idle prompt on the user's active timer.

        Single authoritative entry point for every client (web, desktop,
        extension, mobile, Issue #722): the first device to answer wins, and
        stale answers (the check was already resolved by another device, a
        heartbeat, or the server sweep) return ``already_resolved`` so callers
        can dismiss silently instead of acting on outdated state.

        Args:
            user: the user owning the active timer
            answer: "yes" (still working — reset the idle window), "stop"
                (stop at now), or "trim" (stop credited to last activity +
                idle timeout)
            notified_at: the idle check token the client was shown
                (``idle_notified_at`` as ISO). Clients that answer without a
                token (e.g. the needs-review banner) skip the staleness check.

        Returns:
            dict with ``already_resolved``, ``stopped`` and, when stopped,
            ``time_entry``.
        """
        if answer not in ("yes", "stop", "trim"):
            raise ValueError("answer must be yes, stop or trim")

        entry = self.time_entry_repo.get_active_timer(user.id)
        if not entry or entry.user_id != user.id:
            raise LookupError("no_active_timer")

        token = self._parse_idle_token(notified_at)
        if token is not None:
            current = entry.idle_notified_at
            if current is None:
                return {"already_resolved": True, "stopped": False}
            if getattr(current, "tzinfo", None) is not None:
                current = current.replace(tzinfo=None)
            if abs((current - token).total_seconds()) > 5:
                return {"already_resolved": True, "stopped": False}

        result: Dict[str, Any] = {"already_resolved": False}
        if answer == "yes":
            entry.record_heartbeat()
            if not safe_commit("idle_response", {"user_id": user.id, "entry_id": entry.id}):
                raise RuntimeError("database_error")
            result["stopped"] = False
        else:
            if answer == "trim":
                settings = Settings.get_settings()
                idle_minutes = max(1, min(480, int(getattr(settings, "idle_timeout_minutes", 30) or 30)))
                end_time = entry.idle_credited_stop_time(idle_minutes)
            else:  # stop at now
                end_time = None
            try:
                entry.stop_timer(end_time=end_time, commit=False)
            except ValueError:
                # Another device stopped the timer between the token check and
                # here — treat this answer as stale rather than erroring.
                db.session.rollback()
                return {"already_resolved": True, "stopped": True}
            if not safe_commit("idle_response", {"user_id": user.id, "entry_id": entry.id}):
                db.session.rollback()
                raise RuntimeError("database_error")
            result["stopped"] = True
            result["time_entry"] = entry
            self._emit_idle_stop_side_effects(user, entry)

        self._emit_idle_prompt_resolved(user, entry, notified_at, answer, result["stopped"])
        return result

    @staticmethod
    def _parse_idle_token(raw: Optional[str]) -> Optional[datetime]:
        """Parse the idle check token a client echoed back; None = absent/invalid."""
        if not raw:
            return None
        try:
            token = datetime.fromisoformat(str(raw))
        except (TypeError, ValueError):
            return None
        if getattr(token, "tzinfo", None) is not None:
            token = token.replace(tzinfo=None)
        return token

    @staticmethod
    def _emit_idle_stop_side_effects(user, entry) -> None:
        """Mirror /api/timer/stop side effects after an idle stop/trim.

        Best-effort: failures must not undo the already-committed stop.
        """
        try:
            from app.utils.workflow_bridge import fire_time_logged_workflow

            fire_time_logged_workflow(entry, user.id)
        except Exception:
            pass
        try:
            from app import socketio

            socketio.emit(
                "timer_stopped",
                {
                    "user_id": user.id,
                    "timer_id": entry.id,
                    "duration": entry.duration_formatted,
                    "reason": "idle_response",
                },
                room=f"user_{user.id}",
            )
        except Exception:
            pass
        try:
            from app.integrations.slack_connector import SlackConnector

            SlackConnector.notify_for_user(user, entry, event="stop")
        except Exception:
            pass

    @staticmethod
    def _emit_idle_prompt_resolved(user, entry, notified_at: Optional[str], answer: str, stopped: bool) -> None:
        """Tell every device of the user that the pending prompt was resolved."""
        try:
            from app import socketio

            socketio.emit(
                "idle_prompt_resolved",
                {
                    "user_id": user.id,
                    "timer_id": entry.id,
                    "notified_at": notified_at,
                    "answer": answer,
                    "stopped": stopped,
                },
                room=f"user_{user.id}",
            )
        except Exception:
            pass

    def pause_timer(self, user_id: int) -> Dict[str, Any]:
        """Pause the active timer for a user. Clock stops; break accumulates on resume."""
        entry = self.time_entry_repo.get_active_timer(user_id)
        if not entry:
            return {"success": False, "message": "No active timer found", "error": "no_active_timer"}
        if entry.user_id != user_id:
            return {"success": False, "message": "You can only pause your own timer", "error": "unauthorized"}
        try:
            entry.pause_timer(commit=False)
        except ValueError as e:
            return {"success": False, "message": str(e), "error": "invalid_state"}
        if not safe_commit("pause_timer", {"user_id": user_id, "entry_id": entry.id}):
            return {"success": False, "message": "Could not pause timer", "error": "database_error"}
        return {"success": True, "message": "Timer paused", "entry": entry}

    def resume_timer(self, user_id: int) -> Dict[str, Any]:
        """Resume a paused timer; time since pause is added to break_seconds."""
        entry = self.time_entry_repo.get_active_timer(user_id)
        if not entry:
            return {"success": False, "message": "No active timer found", "error": "no_active_timer"}
        if entry.user_id != user_id:
            return {"success": False, "message": "You can only resume your own timer", "error": "unauthorized"}
        try:
            entry.resume_timer(commit=False)
        except ValueError as e:
            return {"success": False, "message": str(e), "error": "invalid_state"}
        if not safe_commit("resume_timer", {"user_id": user_id, "entry_id": entry.id}):
            return {"success": False, "message": "Could not resume timer", "error": "database_error"}
        return {"success": True, "message": "Timer resumed", "entry": entry}

    def create_manual_entry(
        self,
        user_id: int,
        project_id: Optional[int] = None,
        client_id: Optional[int] = None,
        start_time: datetime = None,
        end_time: datetime = None,
        duration_seconds: Optional[int] = None,
        break_seconds: Optional[int] = None,
        task_id: Optional[int] = None,
        notes: Optional[str] = None,
        tags: Optional[str] = None,
        billable: bool = True,
        paid: bool = False,
        invoice_number: Optional[str] = None,
        custom_fields: Optional[dict] = None,
        skip_entry_requirements: bool = False,
        source: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Create a manual time entry.

        Returns:
            dict with 'success', 'message', and 'entry' keys
        """
        # Validate that either project_id or client_id is provided
        if not project_id and not client_id:
            return {
                "success": False,
                "message": "Either project or client must be selected",
                "error": "missing_project_or_client",
            }

        # Project takes precedence over client (UI may send both for hierarchy; storage stays project XOR client)
        if project_id:
            client_id = None

        # Validate project if provided
        project = None
        if project_id:
            project = self.project_repo.get_by_id(project_id)
            if not project:
                return {"success": False, "message": "Invalid project", "error": "invalid_project"}

            if project.status == "archived":
                return {
                    "success": False,
                    "message": "Cannot create time entries for an archived project. Please unarchive the project first.",
                    "error": "project_archived",
                }

            # Validate task if provided (only valid when project_id is set)
            if task_id:
                task = Task.query.filter_by(id=task_id, project_id=project_id).first()
                if not task:
                    return {"success": False, "message": "Invalid task for selected project", "error": "invalid_task"}

            project.touch_last_used()

        from app.utils.time_entry_access import deny_if_cannot_assign_time_entry

        denied = deny_if_cannot_assign_time_entry(user_id, project_id=project_id, client_id=client_id)
        if denied:
            return denied

        # Validate client if provided
        client = None
        if client_id:
            from app.repositories import ClientRepository

            client_repo = ClientRepository()
            client = client_repo.get_by_id(client_id)
            if not client:
                return {"success": False, "message": "Invalid client", "error": "invalid_client"}

            # Task cannot be set when billing directly to client
            if task_id:
                return {
                    "success": False,
                    "message": "Tasks can only be assigned to project-based time entries",
                    "error": "task_not_allowed",
                }

        from app.utils.billable import resolve_default_billable

        billable = resolve_default_billable(
            client=client,
            project=project,
            requested=billable,
        )

        # Validate time entry requirements (task, description) - skip for imports
        if not skip_entry_requirements:
            settings = Settings.get_settings()
            err = validate_time_entry_requirements(
                settings, project_id=project_id, client_id=client_id, task_id=task_id, notes=notes
            )
            if err:
                return err

        if start_time is None or end_time is None:
            return {
                "success": False,
                "message": "start_time and end_time are required",
                "error": "missing_time_range",
            }

        # Validate time range
        if self._is_locked_period(user_id, start_time, end_time):
            return {
                "success": False,
                "message": "Timesheet period is closed for the selected date range",
                "error": "timesheet_period_locked",
            }

        if end_time <= start_time:
            return {"success": False, "message": "End time must be after start time", "error": "invalid_time_range"}

        # Check for overlapping entries (unless skipped for imports)
        if not skip_entry_requirements:
            overlapping = TimeEntry.query.filter(
                TimeEntry.user_id == user_id,
                TimeEntry.start_time < end_time,
                TimeEntry.end_time > start_time,
                TimeEntry.end_time.isnot(None),
            ).first()
            if overlapping:
                return {
                    "success": False,
                    "message": "This time overlaps with an existing entry. Please choose a different time range or edit the existing entry.",
                    "error": "overlapping_entry",
                }

        if duration_seconds is not None:
            try:
                duration_seconds = int(duration_seconds)
            except (TypeError, ValueError):
                return {"success": False, "message": "Invalid duration", "error": "invalid_duration"}
            if duration_seconds <= 0:
                return {"success": False, "message": "Duration must be positive", "error": "invalid_duration"}

            # Apply per-user rounding so all callers (UI, API, integrations) are covered.
            # Idempotent when the UI already rounded (values on an interval stay put).
            # For boundary mode, adjust timestamps and clear the override so duration
            # is derived from rounded start/end (apply_user_rounding alone would leave
            # raw timestamps).
            from app.models import User
            from app.utils.time_rounding import apply_user_rounding, get_user_rounding_settings, round_entry_boundaries

            rounding_user = db.session.get(User, user_id)
            if rounding_user is not None:
                settings = get_user_rounding_settings(rounding_user)
                if settings["enabled"] and settings["method"] == "boundary" and settings["minutes"] > 1:
                    start_time, end_time = round_entry_boundaries(start_time, end_time, settings["minutes"])
                    duration_seconds = None
                else:
                    duration_seconds = apply_user_rounding(duration_seconds, rounding_user)

        # Create entry (duration_seconds is net; break_seconds is stored and subtracted when computing from start/end)
        if break_seconds is not None:
            break_seconds = max(0, int(break_seconds))
        allowed_sources = {s.value for s in TimeEntrySource}
        entry_source = source if source in allowed_sources else TimeEntrySource.MANUAL.value
        entry = self.time_entry_repo.create_manual_entry(
            user_id=user_id,
            project_id=project_id,
            client_id=client_id,
            start_time=start_time,
            end_time=end_time,
            duration_seconds=duration_seconds,
            break_seconds=break_seconds,
            task_id=task_id,
            notes=notes,
            tags=tags,
            billable=billable,
            paid=paid,
            invoice_number=invoice_number,
            custom_fields=custom_fields,
            source=entry_source,
        )

        commit_data = {"user_id": user_id}
        if project_id:
            commit_data["project_id"] = project_id
        if client_id:
            commit_data["client_id"] = client_id

        if not safe_commit("create_manual_entry", commit_data):
            return {
                "success": False,
                "message": "Could not create time entry due to a database error",
                "error": "database_error",
            }

        from app.telemetry.otel_setup import business_span

        with business_span(
            "timer.persist",
            user_id=user_id,
            project_based=bool(project_id),
            client_only=bool(client_id and not project_id),
            has_task=bool(task_id),
        ):
            pass

        from app.utils.workflow_bridge import fire_time_logged_workflow

        fire_time_logged_workflow(entry, user_id)

        return {"success": True, "message": "Time entry created successfully", "entry": entry}

    def get_user_entries(
        self,
        user_id: int,
        limit: Optional[int] = None,
        offset: int = 0,
        project_id: Optional[int] = None,
        client_id: Optional[int] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> List[TimeEntry]:
        """Get time entries for a user with optional filters"""
        if start_date and end_date:
            return self.time_entry_repo.get_by_date_range(
                start_date=start_date,
                end_date=end_date,
                user_id=user_id,
                project_id=project_id,
                client_id=client_id,
                include_relations=True,
            )
        elif project_id:
            return self.time_entry_repo.get_by_project(
                project_id=project_id, limit=limit, offset=offset, include_relations=True
            )
        else:
            return self.time_entry_repo.get_by_user(user_id=user_id, limit=limit, offset=offset, include_relations=True)

    def get_active_timer(self, user_id: int) -> Optional[TimeEntry]:
        """Get the active timer for a user"""
        return self.time_entry_repo.get_active_timer(user_id)

    def update_entry(
        self,
        entry_id: int,
        user_id: int,
        is_admin: bool = False,
        project_id: Optional[int] = None,
        client_id: Optional[int] = None,
        task_id: Optional[int] = None,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
        break_seconds: Optional[int] = None,
        notes: Optional[str] = None,
        tags: Optional[str] = None,
        billable: Optional[bool] = None,
        paid: Optional[bool] = None,
        invoice_number: Optional[str] = None,
        reason: Optional[str] = None,
        expected_updated_at: Optional[datetime] = None,
        custom_fields: Optional[dict] = None,
    ) -> Dict[str, Any]:
        """
        Update a time entry.

        Args:
            entry_id: ID of the time entry to update
            user_id: ID of the user performing the update
            is_admin: Whether the user is an admin
            project_id: Optional new project ID
            client_id: Optional new client ID
            task_id: Optional new task ID
            start_time: Optional new start time
            end_time: Optional new end time
            notes: Optional new notes
            tags: Optional new tags
            billable: Optional new billable status
            paid: Optional new paid status
            invoice_number: Optional new invoice number
            reason: Optional reason for the change

        Returns:
            dict with 'success', 'message', and 'entry' keys
        """
        entry = self.time_entry_repo.get_by_id(entry_id)

        if not entry:
            return {"success": False, "message": "Time entry not found", "error": "not_found"}

        # Check permissions
        if not is_admin and entry.user_id != user_id:
            return {"success": False, "message": "Access denied", "error": "access_denied"}

        # An entry an invoice bills is frozen, for admins too
        from app.services.invoice_time_service import InvoiceTimeService

        locked = InvoiceTimeService().edit_lock(entry)
        if locked:
            return locked

        # Optimistic concurrency (optional): mobile / API clients send last known updated_at
        if expected_updated_at is not None and entry.updated_at is not None:
            if abs((entry.updated_at - expected_updated_at).total_seconds()) > 2:
                return {
                    "success": False,
                    "message": "Time entry was modified on the server. Refresh and try again.",
                    "error": "conflict",
                    "entry": entry,
                }

        # Block non-admin edits in closed periods
        if (not is_admin) and self._is_locked_period(
            entry.user_id, entry.start_time, entry.end_time or entry.start_time
        ):
            return {
                "success": False,
                "message": "Timesheet period is closed for this entry",
                "error": "timesheet_period_locked",
            }

        # Don't allow updating active entries to have end_time
        if entry.is_active and end_time is not None:
            return {
                "success": False,
                "message": "Cannot set end_time on active timer. Stop the timer first.",
                "error": "timer_active",
            }

        # Capture old state before changes
        from app.utils.audit import capture_timeentry_metadata, capture_timeentry_state

        full_old_state = capture_timeentry_state(entry)
        entity_metadata = capture_timeentry_metadata(entry)

        # Update fields
        if project_id is not None:
            # Validate project
            project = self.project_repo.get_by_id(project_id)
            if not project:
                return {"success": False, "message": "Invalid project", "error": "invalid_project"}
            from app.utils.time_entry_access import deny_if_cannot_assign_time_entry

            changed_project_id = project_id if project_id != entry.project_id else None
            denied = deny_if_cannot_assign_time_entry(user_id, project_id=changed_project_id, is_admin=is_admin)
            if denied:
                return denied
            entry.project_id = project_id
            # Clear client_id when setting project_id
            entry.client_id = None

        # Handle client_id update
        if client_id is not None:
            from app.repositories import ClientRepository

            client_repo = ClientRepository()
            client = client_repo.get_by_id(client_id)
            if not client:
                return {"success": False, "message": "Invalid client", "error": "invalid_client"}
            from app.utils.time_entry_access import deny_if_cannot_assign_time_entry

            changed_client_id = client_id if client_id != entry.client_id else None
            denied = deny_if_cannot_assign_time_entry(user_id, client_id=changed_client_id, is_admin=is_admin)
            if denied:
                return denied
            entry.client_id = client_id
            # Clear project_id and task_id when setting client_id
            entry.project_id = None
            entry.task_id = None

        if task_id is not None:
            # task_id == 0 clears the task (0 is never a valid DB id)
            if task_id == 0:
                entry.task_id = None
            else:
                # Task can only be set when project_id is set
                if not entry.project_id:
                    return {
                        "success": False,
                        "message": "Task can only be assigned to project-based time entries",
                        "error": "task_requires_project",
                    }
                entry.task_id = task_id
        if start_time is not None:
            entry.start_time = start_time
        if end_time is not None:
            entry.end_time = end_time
        if break_seconds is not None:
            entry.break_seconds = max(0, int(break_seconds))
        # Recompute stored duration when start, end, or break changed
        if entry.end_time and (start_time is not None or end_time is not None or break_seconds is not None):
            entry.calculate_duration()
        if notes is not None:
            entry.notes = notes
        if tags is not None:
            entry.tags = tags
        if billable is not None:
            from app.utils.billable import resolve_default_billable

            entry_project = entry.project if entry.project_id else None
            entry_client = entry.client if entry.client_id else None
            if entry_project is not None and entry_client is None:
                entry_client = getattr(entry_project, "client_obj", None)
            entry.billable = resolve_default_billable(
                client=entry_client,
                project=entry_project,
                requested=billable,
            )
        if paid is not None:
            entry.paid = paid
            # Clear invoice number if marking as unpaid
            if not entry.paid:
                entry.invoice_number = None
        if invoice_number is not None:
            entry.invoice_number = invoice_number.strip() if invoice_number else None
        if custom_fields is not None:
            from app.services.custom_field_service import CustomFieldService

            CustomFieldService().apply_from_dict(entry, "time_entry", custom_fields, merge=True)

        # Validate time entry requirements on updated state (entry reflects changes applied above)
        settings = Settings.get_settings()
        err = validate_time_entry_requirements(
            settings,
            project_id=entry.project_id,
            client_id=entry.client_id,
            task_id=entry.task_id,
            notes=entry.notes,
        )
        if err:
            # Rollback uncommitted changes
            db.session.rollback()
            return err

        # Check for overlapping entries (exclude this entry) when times were changed
        if entry.end_time and (start_time is not None or end_time is not None):
            overlapping = TimeEntry.query.filter(
                TimeEntry.user_id == entry.user_id,
                TimeEntry.id != entry_id,
                TimeEntry.start_time < entry.end_time,
                TimeEntry.end_time > entry.start_time,
                TimeEntry.end_time.isnot(None),
            ).first()
            if overlapping:
                db.session.rollback()
                return {
                    "success": False,
                    "message": "This time overlaps with an existing entry. Please choose a different time range.",
                    "error": "overlapping_entry",
                }

        entry.updated_at = local_now()

        if not safe_commit("update_entry", {"user_id": user_id, "entry_id": entry_id}):
            return {
                "success": False,
                "message": "Could not update time entry due to a database error",
                "error": "database_error",
            }

        # Capture new state after changes and create comprehensive audit log
        try:
            # Refresh entry to get updated values
            db.session.refresh(entry)
            full_new_state = capture_timeentry_state(entry)
            updated_metadata = capture_timeentry_metadata(entry)

            from app.models.audit_log import AuditLog
            from app.utils.audit import get_request_info

            ip_address, user_agent, request_path = get_request_info()

            entity_name = entry.project.name if entry.project else (entry.client.name if entry.client else "Unknown")

            AuditLog.log_change(
                user_id=user_id,
                action="updated",
                entity_type="TimeEntry",
                entity_id=entry_id,
                entity_name=entity_name,
                change_description=f"Updated time entry for {entity_name}",
                reason=reason,
                entity_metadata=updated_metadata,
                full_old_state=full_old_state,
                full_new_state=full_new_state,
                ip_address=ip_address,
                user_agent=user_agent,
                request_path=request_path,
            )
            db.session.commit()
        except Exception as e:
            # Don't fail update if audit logging fails
            import logging

            logging.getLogger(__name__).warning(f"Failed to create audit log for TimeEntry update: {e}")

        return {"success": True, "message": "Time entry updated successfully", "entry": entry}

    def delete_entry(
        self, user_id: int, entry_id: int, is_admin: bool = False, reason: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Delete a time entry.

        Args:
            user_id: ID of the user performing the deletion
            entry_id: ID of the time entry to delete
            is_admin: Whether the user is an admin
            reason: Optional reason for deletion

        Returns:
            dict with 'success' and 'message' keys
        """
        entry = self.time_entry_repo.get_by_id(entry_id)

        if not entry:
            return {"success": False, "message": "Time entry not found", "error": "not_found"}

        # Check permissions
        if not is_admin and entry.user_id != user_id:
            return {"success": False, "message": "Access denied", "error": "access_denied"}

        # An entry an invoice bills cannot be deleted, by admins either
        from app.services.invoice_time_service import InvoiceTimeService

        locked = InvoiceTimeService().edit_lock(entry)
        if locked:
            return locked

        # Block non-admin deletes in closed periods
        if (not is_admin) and self._is_locked_period(
            entry.user_id, entry.start_time, entry.end_time or entry.start_time
        ):
            return {
                "success": False,
                "message": "Timesheet period is closed for this entry",
                "error": "timesheet_period_locked",
            }

        # Don't allow deletion of active entries
        if entry.is_active:
            return {
                "success": False,
                "message": "Cannot delete active time entry. Stop the timer first.",
                "error": "timer_active",
            }

        # Capture entry info for logging before deletion
        project_name = entry.project.name if entry.project else None
        client_name = entry.client.name if entry.client else None
        entity_name = project_name or client_name or "Unknown"
        duration_formatted = entry.duration_formatted

        # Capture full state and metadata for audit logging
        from app.models.audit_log import AuditLog
        from app.utils.audit import capture_timeentry_metadata, capture_timeentry_state, get_request_info

        full_old_state = capture_timeentry_state(entry)
        entity_metadata = capture_timeentry_metadata(entry)
        ip_address, user_agent, request_path = get_request_info()

        if self.time_entry_repo.delete(entry):
            if safe_commit("delete_entry", {"user_id": user_id, "entry_id": entry_id}):
                # Create comprehensive audit log entry
                try:
                    AuditLog.log_change(
                        user_id=user_id,
                        action="deleted",
                        entity_type="TimeEntry",
                        entity_id=entry_id,
                        entity_name=entity_name,
                        change_description=f"Deleted time entry for {entity_name} - {duration_formatted}",
                        reason=reason,
                        entity_metadata=entity_metadata,
                        full_old_state=full_old_state,
                        ip_address=ip_address,
                        user_agent=user_agent,
                        request_path=request_path,
                    )
                    db.session.commit()
                except Exception as e:
                    # Don't fail deletion if audit logging fails
                    import logging

                    logging.getLogger(__name__).warning(f"Failed to create audit log for TimeEntry deletion: {e}")

                # Log activity
                from flask import request

                from app.models import Activity

                Activity.log(
                    user_id=user_id,
                    action="deleted",
                    entity_type="time_entry",
                    entity_id=entry_id,
                    entity_name=entity_name,
                    description=f"Deleted time entry for {entity_name} - {duration_formatted}",
                    extra_data={
                        "project_name": project_name,
                        "client_name": client_name,
                        "duration_formatted": duration_formatted,
                        "reason": reason,
                    },
                    ip_address=ip_address,
                    user_agent=user_agent,
                )
                return {"success": True, "message": "Time entry deleted successfully"}

        return {"success": False, "message": "Could not delete time entry", "error": "database_error"}
