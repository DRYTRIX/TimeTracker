"""
Gamification Service for badges and leaderboards
"""

import logging
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple

from flask_babel import gettext as _
from sqlalchemy import func

from app import db
from app.models import Project, Task, TimeEntry, User
from app.models.gamification import Badge, Leaderboard, LeaderboardEntry, UserBadge

logger = logging.getLogger(__name__)


def flash_awarded_badges(awarded: List[Dict]) -> None:
    """Flash success messages for newly awarded badges (picked up by existing toast UI)."""
    if not awarded:
        return
    from flask import flash

    if len(awarded) == 1:
        flash(_("Badge earned: %(name)s", name=awarded[0].get("name", "Badge")), "success")
        return
    names = ", ".join(b.get("name", "Badge") for b in awarded)
    flash(_("Badges earned: %(names)s", names=names), "success")


class GamificationService:
    """Service for managing badges and leaderboards"""

    SCORE_UNITS = {
        "time_tracked": "hours",
        "tasks_completed": "tasks",
        "projects_completed": "projects",
        "points": "pts",
        "streak": "days",
    }

    def check_and_award_badges(self, user_id: int, event_type: str, event_data: Dict = None) -> List[Dict]:
        """Check if user qualifies for any badges and award them"""
        awarded = []

        badges = Badge.query.filter_by(is_active=True).all()

        for badge in badges:
            existing = UserBadge.query.filter_by(user_id=user_id, badge_id=badge.id).first()
            if existing:
                continue

            if self._check_badge_criteria(user_id, badge, event_type, event_data or {}):
                user_badge = UserBadge(user_id=user_id, badge_id=badge.id, progress=100)
                db.session.add(user_badge)
                awarded.append(badge.to_dict())

        if awarded:
            db.session.commit()
            logger.info(f"Awarded {len(awarded)} badges to user {user_id}")

        return awarded

    def _check_badge_criteria(self, user_id: int, badge: Badge, event_type: str, event_data: Dict) -> bool:
        """Check if badge criteria are met"""
        criteria = badge.criteria or {}
        badge_type = criteria.get("type")

        if badge_type == "time_tracked":
            total_hours = self._get_total_hours(user_id, criteria)
            target = criteria.get("target_hours", 0)
            return total_hours >= target

        elif badge_type == "tasks_completed":
            count = self._get_completed_tasks(user_id, criteria)
            target = criteria.get("target_count", 0)
            return count >= target

        elif badge_type == "streak":
            streak = self._get_streak(user_id, criteria)
            target = criteria.get("target_days", 0)
            return streak >= target

        elif badge_type == "projects_completed":
            count = self._get_completed_projects(user_id, criteria)
            target = criteria.get("target_count", 0)
            return count >= target

        elif badge_type == "milestone":
            milestone_type = criteria.get("milestone_type")
            if milestone_type == "first_time_entry":
                return event_type == "time_entry_created"
            elif milestone_type == "first_task":
                return event_type == "task_completed"
            elif milestone_type == "first_project":
                return event_type == "project_created"
            elif milestone_type == "first_invoice":
                return event_type == "invoice_created"

        return False

    def _get_total_hours(self, user_id: int, criteria: Dict) -> float:
        """Get total hours tracked for user"""
        query = TimeEntry.query.filter_by(user_id=user_id, billable=True).filter(TimeEntry.end_time.isnot(None))

        if criteria.get("date_from"):
            query = query.filter(TimeEntry.start_time >= criteria["date_from"])
        if criteria.get("date_to"):
            query = query.filter(TimeEntry.start_time <= criteria["date_to"])

        entries = query.all()
        return sum(e.duration_hours for e in entries)

    def _get_completed_tasks(self, user_id: int, criteria: Dict) -> int:
        """Get completed tasks count for an assignee (status uses 'done')."""
        from app.models import TaskAssignee

        query = (
            Task.query.join(TaskAssignee, TaskAssignee.task_id == Task.id)
            .filter(Task.status == "done", TaskAssignee.user_id == user_id)
        )

        if criteria.get("date_from"):
            query = query.filter(Task.updated_at >= criteria["date_from"])
        if criteria.get("date_to"):
            query = query.filter(Task.updated_at <= criteria["date_to"])

        return query.count()

    def _get_streak(self, user_id: int, criteria: Dict) -> int:
        """Get current streak of days with time entries"""
        today = date.today()
        streak = 0

        for i in range(365):
            check_date = today - timedelta(days=i)
            has_entry = TimeEntry.query.filter(
                TimeEntry.user_id == user_id, func.date(TimeEntry.start_time) == check_date
            ).first()

            if has_entry:
                streak += 1
            else:
                break

        return streak

    def _get_completed_projects(self, user_id: int, criteria: Dict) -> int:
        """Count archived projects the user has tracked time on."""
        query = (
            db.session.query(func.count(func.distinct(Project.id)))
            .select_from(Project)
            .join(TimeEntry, TimeEntry.project_id == Project.id)
            .filter(Project.status == "archived", TimeEntry.user_id == user_id)
        )

        if criteria.get("date_from"):
            query = query.filter(Project.updated_at >= criteria["date_from"])
        if criteria.get("date_to"):
            query = query.filter(Project.updated_at <= criteria["date_to"])

        return int(query.scalar() or 0)

    def get_user_streak(self, user_id: int) -> int:
        """Public current tracking streak (days with time entries)."""
        return self._get_streak(user_id, {})

    def _progress_for_badge(self, user_id: int, badge: Badge) -> Dict[str, Any]:
        """Compute live progress toward an unearned badge."""
        criteria = badge.criteria or {}
        badge_type = criteria.get("type")
        current = 0.0
        target = 0.0
        unit = None

        if badge_type == "time_tracked":
            current = float(self._get_total_hours(user_id, criteria))
            target = float(criteria.get("target_hours") or 0)
            unit = "hours"
        elif badge_type == "tasks_completed":
            current = float(self._get_completed_tasks(user_id, criteria))
            target = float(criteria.get("target_count") or 0)
            unit = "tasks"
        elif badge_type == "streak":
            current = float(self._get_streak(user_id, criteria))
            target = float(criteria.get("target_days") or 0)
            unit = "days"
        elif badge_type == "projects_completed":
            current = float(self._get_completed_projects(user_id, criteria))
            target = float(criteria.get("target_count") or 0)
            unit = "projects"
        elif badge_type == "milestone":
            # Milestones are binary: 0 until awarded, then handled as earned.
            current = 0.0
            target = 1.0
            unit = None
        else:
            return {"progress": 0, "current": 0, "target": 0, "unit": None}

        if target <= 0:
            progress = 100 if current > 0 else 0
        else:
            progress = int(min(100, max(0, round((current / target) * 100))))

        return {
            "progress": progress,
            "current": current,
            "target": target,
            "unit": unit,
        }

    def get_badge_catalog(self, user_id: int) -> List[Dict]:
        """Active badges with earned state and live progress for the user."""
        badges = Badge.query.filter_by(is_active=True).order_by(Badge.points.asc(), Badge.name.asc()).all()
        earned_by_id = {
            ub.badge_id: ub
            for ub in UserBadge.query.filter_by(user_id=user_id).all()
        }

        catalog = []
        for badge in badges:
            earned = earned_by_id.get(badge.id)
            item = badge.to_dict()
            if earned:
                item.update(
                    {
                        "earned": True,
                        "earned_at": earned.earned_at.isoformat() if earned.earned_at else None,
                        "progress": 100,
                        "current": None,
                        "target": None,
                        "unit": None,
                    }
                )
            else:
                prog = self._progress_for_badge(user_id, badge)
                item.update(
                    {
                        "earned": False,
                        "earned_at": None,
                        **prog,
                    }
                )
            catalog.append(item)
        return catalog

    def get_user_rank(self, leaderboard_id: int, user_id: int) -> Optional[Dict]:
        """Return the current user's entry on a board, if present."""
        leaderboard = Leaderboard.query.get(leaderboard_id)
        if not leaderboard:
            return None
        period_start, _period_end = self._get_period_dates(leaderboard.period)
        entry = (
            LeaderboardEntry.query.filter_by(leaderboard_id=leaderboard_id, user_id=user_id)
            .filter(LeaderboardEntry.period_start == period_start)
            .first()
        )
        return entry.to_dict() if entry else None

    @classmethod
    def score_unit_for(cls, leaderboard_type: str) -> str:
        return cls.SCORE_UNITS.get(leaderboard_type or "", "pts")

    def get_user_badges(self, user_id: int) -> List[Dict]:
        """Get all badges earned by user"""
        user_badges = UserBadge.query.filter_by(user_id=user_id).order_by(UserBadge.earned_at.desc()).all()

        return [ub.to_dict() for ub in user_badges]

    def get_user_points(self, user_id: int) -> int:
        """Get total points for user from badges"""
        user_badges = UserBadge.query.join(Badge).filter(UserBadge.user_id == user_id).all()

        return sum(ub.badge.points for ub in user_badges)

    def calculate_leaderboard(
        self, leaderboard_id: int, period_start: datetime = None, period_end: datetime = None
    ) -> List[Dict]:
        """Calculate and update leaderboard rankings"""
        leaderboard = Leaderboard.query.get_or_404(leaderboard_id)

        if not period_start or not period_end:
            period_start, period_end = self._get_period_dates(leaderboard.period)

        assert period_start is not None and period_end is not None

        scores = self._calculate_scores(leaderboard, period_start, period_end)

        sorted_scores = sorted(scores.items(), key=lambda x: x[1], reverse=True)

        LeaderboardEntry.query.filter_by(leaderboard_id=leaderboard_id).filter(
            LeaderboardEntry.period_start == period_start
        ).delete()

        entries = []
        for rank, (user_id, score) in enumerate(sorted_scores, start=1):
            entry = LeaderboardEntry(
                leaderboard_id=leaderboard_id,
                user_id=user_id,
                rank=rank,
                score=score,
                period_start=period_start,
                period_end=period_end,
            )
            db.session.add(entry)
            entries.append(entry)

        db.session.commit()

        return [e.to_dict() for e in entries[:100]]

    def _get_period_dates(self, period: str) -> Tuple[datetime, datetime]:
        """Get period start and end dates"""
        today = datetime.now().date()

        if period == "daily":
            start = datetime.combine(today, datetime.min.time())
            end = datetime.combine(today, datetime.max.time())
        elif period == "weekly":
            days_since_monday = today.weekday()
            start = datetime.combine(today - timedelta(days=days_since_monday), datetime.min.time())
            end = datetime.combine(start.date() + timedelta(days=6), datetime.max.time())
        elif period == "monthly":
            start = datetime(today.year, today.month, 1)
            if today.month == 12:
                end = datetime(today.year + 1, 1, 1) - timedelta(seconds=1)
            else:
                end = datetime(today.year, today.month + 1, 1) - timedelta(seconds=1)
        else:  # all_time
            start = datetime(2000, 1, 1)
            end = datetime.now()

        return start, end

    def _calculate_scores(self, leaderboard: Leaderboard, start: datetime, end: datetime) -> Dict[int, float]:
        """Calculate scores for leaderboard"""
        scores = {}
        leaderboard_type = leaderboard.leaderboard_type

        if leaderboard_type == "time_tracked":
            query = (
                db.session.query(TimeEntry.user_id, func.sum(TimeEntry.duration_seconds).label("total_seconds"))
                .filter(TimeEntry.start_time >= start, TimeEntry.start_time <= end, TimeEntry.end_time.isnot(None))
                .group_by(TimeEntry.user_id)
            )

            for user_id, total_seconds in query.all():
                scores[user_id] = (total_seconds or 0) / 3600

        elif leaderboard_type == "tasks_completed":
            from app.models import TaskAssignee

            query = (
                db.session.query(TaskAssignee.user_id.label("user_id"), func.count(Task.id).label("count"))
                .join(Task, Task.id == TaskAssignee.task_id)
                .filter(Task.status == "done", Task.updated_at >= start, Task.updated_at <= end)
                .group_by(TaskAssignee.user_id)
            )

            for user_id, count in query.all():
                if user_id:
                    scores[user_id] = count or 0

        elif leaderboard_type == "points":
            query = (
                db.session.query(UserBadge.user_id, func.sum(Badge.points).label("total_points"))
                .join(Badge)
                .filter(UserBadge.earned_at >= start, UserBadge.earned_at <= end)
                .group_by(UserBadge.user_id)
            )

            for user_id, total_points in query.all():
                scores[user_id] = total_points or 0

        elif leaderboard_type == "streak":
            for user in User.query.filter_by(is_active=True).all():
                scores[user.id] = float(self._get_streak(user.id, {}))

        elif leaderboard_type == "projects_completed":
            query = (
                db.session.query(TimeEntry.user_id, func.count(func.distinct(Project.id)).label("count"))
                .join(Project, Project.id == TimeEntry.project_id)
                .filter(
                    Project.status == "archived",
                    TimeEntry.end_time.isnot(None),
                    Project.updated_at >= start,
                    Project.updated_at <= end,
                )
                .group_by(TimeEntry.user_id)
            )
            for user_id, count in query.all():
                scores[user_id] = count or 0

        return scores

    def get_leaderboard(self, leaderboard_id: int, limit: int = 100) -> List[Dict]:
        """Get current leaderboard rankings"""
        leaderboard = Leaderboard.query.get_or_404(leaderboard_id)
        period_start, period_end = self._get_period_dates(leaderboard.period)

        entries = (
            LeaderboardEntry.query.filter_by(leaderboard_id=leaderboard_id)
            .filter(LeaderboardEntry.period_start == period_start)
            .order_by(LeaderboardEntry.rank.asc())
            .limit(limit)
            .all()
        )

        return [e.to_dict() for e in entries]
