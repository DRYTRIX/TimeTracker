"""Estimates vs Actuals: a project's actual hours include time logged without a task.

Hand-computed example, "Website", estimated at 100 hours:

    40 h on the task "Design"
    20 h on the task "Build"
    70 h on the project, without a task

    40 + 20 + 70 = 130 hours, 30 over the estimate.
    Counting the tasks only gives 60 hours, 40 under it.
"""

import re
from datetime import datetime, timedelta

import pytest
from sqlalchemy import event

from app import db
from app.models import Project, Settings, Task, TimeEntry
from app.services.estimate_actuals_service import EstimateActualsService

pytestmark = [pytest.mark.unit, pytest.mark.routes]

START = datetime(2026, 3, 2, 8, 0)


@pytest.fixture(autouse=True)
def reports_module_enabled(app):
    settings = Settings.get_settings()
    disabled = list(settings.disabled_module_ids or [])
    if "reports" in disabled:
        settings.disabled_module_ids = [m for m in disabled if m != "reports"]
        db.session.add(settings)
        db.session.commit()


def _project(client, owner, name="Website", estimated=None):
    project = Project(name=name, client_id=client.id, created_by=owner.id)
    project.status = "active"
    project.estimated_hours = estimated
    db.session.add(project)
    db.session.commit()
    return project


def _task(project, user, name, estimated=None):
    task = Task(project_id=project.id, name=name, created_by=user.id, estimated_hours=estimated)
    db.session.add(task)
    db.session.commit()
    return task


def _log(user, project, hours, task=None):
    entry = TimeEntry(
        user_id=user.id,
        project_id=project.id,
        task_id=task.id if task else None,
        start_time=START,
        end_time=START + timedelta(hours=hours),
    )
    db.session.add(entry)
    db.session.commit()
    return entry


@pytest.fixture
def website(test_client, user):
    project = _project(test_client, user, estimated=100)
    _log(user, project, 40, _task(project, user, "Design", estimated=50))
    _log(user, project, 20, _task(project, user, "Build"))
    _log(user, project, 70)
    return project


def _report(**kwargs):
    return EstimateActualsService().get_report(**{"is_admin": True, **kwargs})


def _figures(report, project):
    row = next(r for r in report["projects"] if r["project_id"] == project.id)
    return row["estimated_hours"], row["actual_hours"], row["variance_hours"]


def test_time_with_and_without_a_task_counts(website):
    report = _report()

    assert _figures(report, website) == (100.0, 130.0, 30.0)
    assert report["projects"][0]["task_count"] == 2
    assert website.total_hours == 130.0  # what the project list and dashboard show


def test_task_rows_keep_their_own_time(website):
    rows = {r["task_name"]: (r["estimated_hours"], r["actual_hours"], r["variance_hours"]) for r in _report()["tasks"]}

    assert rows == {"Design": (50.0, 40.0, -10.0), "Build": (None, 20.0, None)}


def test_time_only_on_tasks(test_client, user):
    project = _project(test_client, user, estimated=100)
    _log(user, project, 60, _task(project, user, "Design"))

    assert _figures(_report(), project) == (100.0, 60.0, -40.0)


def test_time_only_without_a_task(test_client, user):
    project = _project(test_client, user, estimated=100)
    _log(user, project, 70)

    assert _figures(_report(), project) == (100.0, 70.0, -30.0)


def test_no_time_at_all(test_client, user):
    project = _project(test_client, user, estimated=100)

    assert _figures(_report(), project) == (100.0, 0.0, -100.0)


def test_task_estimates_are_compared_with_task_time(test_client, user):
    """Without an estimate of its own the project uses its tasks' estimates: 30 + 20 = 50.

    They say nothing about the 70 hours without a task: 45 - 50 = -5, not 115 - 50 = 65.
    """
    project = _project(test_client, user)
    _log(user, project, 45, _task(project, user, "Design", estimated=30))
    _task(project, user, "Build", estimated=20)
    _log(user, project, 70)

    assert _figures(_report(), project) == (50.0, 45.0, -5.0)


def test_no_estimate_anywhere_shows_all_time(test_client, user):
    project = _project(test_client, user)
    _log(user, project, 60, _task(project, user, "Design"))
    _log(user, project, 70)

    assert _figures(_report(), project) == (None, 130.0, None)


def test_unfinished_entries_do_not_count(website, user):
    db.session.add(TimeEntry(user_id=user.id, project_id=website.id, start_time=START, source="auto"))
    # An entry can hold a duration without an end time; the project dashboard leaves it out too.
    db.session.add(TimeEntry(user_id=user.id, project_id=website.id, start_time=START, duration_seconds=5 * 3600))
    db.session.commit()

    assert _figures(_report(), website) == (100.0, 130.0, 30.0)
    assert website.total_hours == 130.0


def test_time_belongs_to_the_project_of_the_entry(website, test_client, user):
    """Invoiced entries stay on the old project when their task moves to another one."""
    shop = _project(test_client, user, name="Shop", estimated=10)
    task = Task.query.filter_by(name="Build").one()
    task.project_id = shop.id
    db.session.commit()

    report = _report()
    assert _figures(report, website) == (100.0, 130.0, 30.0)
    assert _figures(report, shop) == (10.0, 0.0, -10.0)
    assert shop.total_hours == 0


def test_each_project_gets_its_own_time(website, test_client, user):
    shop = _project(test_client, user, name="Shop", estimated=10)
    _log(user, shop, 4)

    report = _report()
    assert [r["project_name"] for r in report["projects"]] == ["Shop", "Website"]
    assert _figures(report, shop) == (10.0, 4.0, -6.0)
    assert _figures(report, website) == (100.0, 130.0, 30.0)


def test_project_filter(website, test_client, user):
    shop = _project(test_client, user, name="Shop", estimated=10)
    _log(user, shop, 4)

    report = _report(project_id=shop.id)
    assert [r["project_name"] for r in report["projects"]] == ["Shop"]
    assert _figures(report, shop) == (10.0, 4.0, -6.0)


def test_non_admin_sees_own_projects_with_all_their_time(website, test_client, user, admin_user):
    _log(admin_user, website, 6)
    other = _project(test_client, admin_user, name="Not mine", estimated=10)
    _log(admin_user, other, 8)

    report = _report(user_id=user.id, is_admin=False)
    assert [r["project_name"] for r in report["projects"]] == ["Website"]
    assert _figures(report, website) == (100.0, 136.0, 36.0)


def test_number_of_queries_does_not_grow_with_projects(website, test_client, user):
    def count_queries():
        db.session.expire_all()
        statements = []

        def record(conn, cursor, statement, *args):
            statements.append(statement)

        event.listen(db.engine, "before_cursor_execute", record)
        try:
            _report()
        finally:
            event.remove(db.engine, "before_cursor_execute", record)
        return len(statements)

    with_one = count_queries()
    for number in range(5):
        _log(user, _project(test_client, user, name=f"Project {number}", estimated=1), 2)

    assert count_queries() == with_one


def test_page_shows_the_project_over_its_estimate(website, admin_authenticated_client):
    html = admin_authenticated_client.get("/reports/estimates-vs-actuals").get_data(as_text=True)

    cells = re.search(r"<td[^>]*>Website</td>(.*?)</tr>", html, re.S).group(1)
    assert re.findall(r"<td[^>]*>([^<]*)</td>", cells) == ["100.0", "130.0", "30.0"]


def test_page_data_route(website, authenticated_client):
    report = authenticated_client.get("/reports/api/estimates-vs-actuals").get_json()

    assert _figures(report, website) == (100.0, 130.0, 30.0)


def test_api_v1_agrees_with_project_health(website, client_with_token):
    """The MCP tool report_budget returns these two answers side by side."""
    report = client_with_token.get(f"/api/v1/reports/estimates-vs-actuals?project_id={website.id}").get_json()
    health = client_with_token.get(f"/api/v1/projects/{website.id}/health").get_json()["health"]

    assert _figures(report, website) == (100.0, 130.0, 30.0)
    assert health["hours"] == {"tracked": 130.0, "budget": 100.0, "remaining": -30.0}
