"""Tests for GamificationService scoring, catalog progress, and awards."""

from datetime import datetime, timedelta

import pytest

from app import db
from app.models import Project, Task, TimeEntry
from app.models.gamification import Badge, UserBadge
from app.models.task_assignee import TaskAssignee
from app.services.gamification_service import GamificationService


def _make_badge(**kwargs):
    defaults = {
        "name": "Test Badge",
        "description": "Test",
        "icon": "fa-medal",
        "badge_type": "achievement",
        "criteria": {"type": "tasks_completed", "target_count": 2},
        "points": 10,
        "rarity": "common",
        "is_active": True,
    }
    defaults.update(kwargs)
    badge = Badge(**defaults)
    db.session.add(badge)
    db.session.commit()
    return badge


def _add_done_task(user, project, name="Done task"):
    task = Task(name=name, project_id=project.id, status="done", created_by=user.id)
    db.session.add(task)
    db.session.flush()
    db.session.add(TaskAssignee(task_id=task.id, user_id=user.id))
    db.session.commit()
    return task


def _add_entry(user_id, project_id, hours=1.0):
    start = datetime.utcnow() - timedelta(hours=hours)
    end = datetime.utcnow()
    entry = TimeEntry(
        user_id=user_id,
        project_id=project_id,
        start_time=start,
        end_time=end,
        duration_seconds=int(hours * 3600),
        notes="gamification test",
        source="manual",
        billable=True,
    )
    db.session.add(entry)
    db.session.commit()
    return entry


@pytest.mark.unit
def test_completed_tasks_use_done_status(app, user, project):
    svc = GamificationService()
    _add_done_task(user, project, "A")
    _add_done_task(user, project, "B")
    # Wrong status should not count
    wrong = Task(name="Legacy completed", project_id=project.id, status="completed", created_by=user.id)
    db.session.add(wrong)
    db.session.flush()
    db.session.add(TaskAssignee(task_id=wrong.id, user_id=user.id))
    db.session.commit()

    assert svc._get_completed_tasks(user.id, {}) == 2


@pytest.mark.unit
def test_completed_projects_count_archived_with_time(app, user, project):
    svc = GamificationService()
    _add_entry(user.id, project.id, hours=1)
    project.status = "archived"
    db.session.commit()

    assert svc._get_completed_projects(user.id, {}) == 1

    # Active project with time does not count
    other = Project(
        name="Still active",
        client_id=project.client_id,
        description="x",
        billable=True,
        created_by=user.id,
    )
    db.session.add(other)
    db.session.commit()
    _add_entry(user.id, other.id, hours=1)
    assert svc._get_completed_projects(user.id, {}) == 1


@pytest.mark.unit
def test_badge_catalog_progress_for_tasks(app, user, project):
    svc = GamificationService()
    _make_badge(
        name="Task Duo",
        criteria={"type": "tasks_completed", "target_count": 2},
        points=20,
    )
    _add_done_task(user, project, "One")

    catalog = svc.get_badge_catalog(user.id)
    item = next(c for c in catalog if c["name"] == "Task Duo")
    assert item["earned"] is False
    assert item["progress"] == 50
    assert item["current"] == 1
    assert item["target"] == 2
    assert item["unit"] == "tasks"

    _add_done_task(user, project, "Two")
    awarded = svc.check_and_award_badges(user.id, "task_completed", {})
    assert any(a["name"] == "Task Duo" for a in awarded)

    catalog = svc.get_badge_catalog(user.id)
    item = next(c for c in catalog if c["name"] == "Task Duo")
    assert item["earned"] is True
    assert item["progress"] == 100


@pytest.mark.unit
def test_award_project_closer_on_archived(app, user, project):
    svc = GamificationService()
    _make_badge(
        name="Project Closer Test",
        badge_type="achievement",
        criteria={"type": "projects_completed", "target_count": 1},
        points=40,
        rarity="rare",
        icon="fa-flag-checkered",
    )
    _add_entry(user.id, project.id, hours=2)
    project.status = "archived"
    db.session.commit()

    awarded = svc.check_and_award_badges(user.id, "project_archived", {"project_id": project.id})
    assert any(a["name"] == "Project Closer Test" for a in awarded)
    assert UserBadge.query.filter_by(user_id=user.id).count() == 1


@pytest.mark.unit
def test_get_user_streak_counts_consecutive_days(app, user, project):
    svc = GamificationService()
    today = datetime.utcnow().replace(hour=10, minute=0, second=0, microsecond=0)
    for i in range(3):
        day = today - timedelta(days=i)
        entry = TimeEntry(
            user_id=user.id,
            project_id=project.id,
            start_time=day,
            end_time=day + timedelta(hours=1),
            duration_seconds=3600,
            notes="streak",
            source="manual",
            billable=True,
        )
        db.session.add(entry)
    db.session.commit()

    assert svc.get_user_streak(user.id) >= 3
