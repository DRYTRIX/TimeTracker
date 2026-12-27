"""
Service for analytics and insights business logic.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Optional

from sqlalchemy import and_, case, func
from sqlalchemy.orm import joinedload

from app import db
from app.models import Project, TimeEntry, WorkdaySession
from app.repositories import ExpenseRepository, InvoiceRepository, ProjectRepository, TimeEntryRepository
from app.utils.invoice_currency import single_currency_totals, sum_by_currency


class AnalyticsService:
    """Service for analytics operations"""

    def __init__(self):
        self.time_entry_repo = TimeEntryRepository()
        self.project_repo = ProjectRepository()
        self.invoice_repo = InvoiceRepository()
        self.expense_repo = ExpenseRepository()

    def get_dashboard_stats(self, user_id: Optional[int] = None) -> Dict[str, Any]:
        """
        Get dashboard statistics.

        Returns:
            dict with dashboard metrics
        """
        # periods are whole calendar days in the app timezone (stored times are naive in
        # that timezone): an entry counts for the day it starts on, even if its start is later than now.
        # The old window "midnight .. now" in the server's timezone dropped entries logged for later today.
        from app.models.time_entry import local_now

        now = local_now()
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        week_start = today - timedelta(days=today.weekday())
        month_start = today.replace(day=1)
        next_month = (month_start + timedelta(days=32)).replace(day=1)
        last_moment = timedelta(microseconds=1)  # get_total_duration's end_date is inclusive

        # Today's time
        today_seconds = self.time_entry_repo.get_total_duration(
            user_id=user_id, start_date=today, end_date=today + timedelta(days=1) - last_moment
        )

        # This week's time
        week_seconds = self.time_entry_repo.get_total_duration(
            user_id=user_id, start_date=week_start, end_date=week_start + timedelta(days=7) - last_moment
        )

        # This month's time
        month_seconds = self.time_entry_repo.get_total_duration(
            user_id=user_id, start_date=month_start, end_date=next_month - last_moment
        )

        # Workday hours (separate axis — never summed with project hours)
        workday_today = 0.0
        workday_week = 0.0
        workday_month = 0.0
        if user_id:
            today_date = today.date()
            workday_today = WorkdaySession.get_total_hours_for_period(user_id, today_date, today_date)
            workday_week = WorkdaySession.get_total_hours_for_period(user_id, week_start.date(), now.date())
            workday_month = WorkdaySession.get_total_hours_for_period(user_id, month_start.date(), now.date())

        # Active projects
        active_projects = self.project_repo.get_active_projects(user_id=user_id)

        # Recent invoices
        recent_invoices = self.invoice_repo.get_by_status("sent", include_relations=False)[:5]

        # Overdue invoices
        overdue_invoices = self.invoice_repo.get_overdue(include_relations=False)
        overdue = sum_by_currency(
            overdue_invoices, {"overdue_amount": lambda inv: inv.total_amount - (inv.amount_paid or 0)}
        )
        overdue_amount = single_currency_totals(overdue, ["overdue_amount"])["overdue_amount"]

        return {
            "time_tracking": {
                "today_hours": round(today_seconds / 3600, 2),
                "week_hours": round(week_seconds / 3600, 2),
                "month_hours": round(month_seconds / 3600, 2),
            },
            "workday_hours": {
                "today": workday_today,
                "week": workday_week,
                "month": workday_month,
            },
            "projects": {"active_count": len(active_projects)},
            "invoices": {
                "recent_count": len(recent_invoices),
                "overdue_count": len(overdue_invoices),
                # One number only while all amounts are in one currency, else None (see overdue_by_currency)
                "overdue_amount": None if overdue_amount is None else float(overdue_amount),
                "overdue_by_currency": {code: float(row["overdue_amount"]) for code, row in overdue.items()},
            },
            "utilization": AnalyticsService._month_utilization(user_id, month_start),
        }

    @staticmethod
    def _month_utilization(user_id, month_start):
        if not user_id:
            return {"rate": 0.0, "billable_hours": 0.0, "total_hours": 0.0}
        from app.services.utilization_service import UtilizationService

        data = UtilizationService.for_user_period(user_id, month_start, datetime.now())
        return {
            "rate": data.get("utilization_rate", 0.0),
            "billable_hours": data.get("billable_hours", 0.0),
            "total_hours": data.get("total_hours", 0.0),
        }

    def get_dashboard_top_projects(self, user_id: int, days: int = 30, limit: int = 5) -> List[Dict[str, Any]]:
        """
        Get top projects by hours for the dashboard (DB GROUP BY to avoid loading all entries).
        Returns list of dicts with keys: project, hours, billable_hours (sorted by hours desc, limited).
        """
        period_start = datetime.utcnow().date() - timedelta(days=days)
        rows = (
            db.session.query(
                TimeEntry.project_id,
                func.sum(TimeEntry.duration_seconds).label("total_seconds"),
                func.sum(
                    case(
                        (and_(TimeEntry.billable == True, Project.billable == True), TimeEntry.duration_seconds),
                        else_=0,
                    )
                ).label("billable_seconds"),
            )
            .join(Project, TimeEntry.project_id == Project.id)
            .filter(
                TimeEntry.end_time.isnot(None),
                TimeEntry.start_time >= period_start,
                TimeEntry.user_id == user_id,
                TimeEntry.project_id.isnot(None),
            )
            .group_by(TimeEntry.project_id)
            .order_by(func.sum(TimeEntry.duration_seconds).desc())
            .limit(limit)
            .all()
        )
        project_ids = [r.project_id for r in rows]
        projects_by_id = (
            {p.id: p for p in Project.query.filter(Project.id.in_(project_ids)).all()} if project_ids else {}
        )
        result = []
        for r in rows:
            project = projects_by_id.get(r.project_id)
            if not project:
                continue
            total_seconds = int(r.total_seconds or 0)
            billable_seconds = int(r.billable_seconds or 0)
            result.append(
                {
                    "project": project,
                    "hours": round(total_seconds / 3600, 2),
                    "billable_hours": round(billable_seconds / 3600, 2),
                }
            )
        return result[:limit]

    def get_time_by_project_chart(self, user_id: int, days: int = 7, limit: int = 10) -> Dict[str, Any]:
        """
        Get time-by-project series for dashboard chart (DB GROUP BY to avoid loading all entries).
        Returns dict with keys: series (list of {label, hours}), chart_labels, chart_hours.
        """
        period_start = datetime.utcnow().date() - timedelta(days=days)
        rows = (
            db.session.query(
                Project.name,
                func.sum(TimeEntry.duration_seconds).label("total_seconds"),
            )
            .join(TimeEntry, TimeEntry.project_id == Project.id)
            .filter(
                TimeEntry.end_time.isnot(None),
                TimeEntry.start_time >= period_start,
                TimeEntry.user_id == user_id,
            )
            .group_by(TimeEntry.project_id, Project.name)
            .order_by(func.sum(TimeEntry.duration_seconds).desc())
            .limit(limit)
            .all()
        )
        series = [{"label": r.name or "", "hours": round((r.total_seconds or 0) / 3600, 2)} for r in rows]
        return {
            "series": series,
            "chart_labels": [x["label"] for x in series],
            "chart_hours": [x["hours"] for x in series],
        }

    def get_trends(self, user_id: Optional[int] = None, days: int = 30) -> Dict[str, Any]:
        """
        Get time tracking trends.

        Returns:
            dict with daily/hourly trends
        """
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days)

        # Get entries
        entries = self.time_entry_repo.get_by_date_range(
            start_date=start_date, end_date=end_date, user_id=user_id, include_relations=False
        )

        # Group by date
        daily_hours = {}
        for entry in entries:
            entry_date = entry.start_time.date()
            hours = (entry.duration_seconds or 0) / 3600
            if entry_date not in daily_hours:
                daily_hours[entry_date] = 0.0
            daily_hours[entry_date] += hours

        # Create trend data
        trend_data = []
        current_date = start_date.date()
        while current_date <= end_date.date():
            trend_data.append({"date": current_date.isoformat(), "hours": round(daily_hours.get(current_date, 0), 2)})
            current_date += timedelta(days=1)

        return {
            "period": {
                "start_date": start_date.date().isoformat(),
                "end_date": end_date.date().isoformat(),
                "days": days,
            },
            "daily_trends": trend_data,
            "total_hours": round(sum(daily_hours.values()), 2),
            "average_daily_hours": round(sum(daily_hours.values()) / days, 2) if days > 0 else 0,
        }
