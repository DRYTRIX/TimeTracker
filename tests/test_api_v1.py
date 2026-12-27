"""Tests for REST API v1"""

import json
import os
import tempfile
import uuid
from datetime import datetime, timedelta

import pytest
from sqlalchemy.pool import NullPool

from app import create_app, db
from app.models import ApiToken, Client, Milestone, Project, Settings, Task, TimeEntry, User

pytestmark = [pytest.mark.api, pytest.mark.integration]


@pytest.fixture
def app():
    """Create and configure a test app instance (isolated SQLite, same engine options as main conftest)."""
    unique_db_path = os.path.join(tempfile.gettempdir(), f"pytest_api_v1_{uuid.uuid4().hex}.sqlite")
    app = create_app(
        {
            "TESTING": True,
            "FLASK_ENV": "testing",
            "AI_ENABLED": False,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{unique_db_path}",
            "SQLALCHEMY_ENGINE_OPTIONS": {
                "pool_pre_ping": True,
                "connect_args": {"timeout": 30},
                "poolclass": NullPool,
            },
            "WTF_CSRF_ENABLED": False,
            "SERVER_NAME": "localhost:5000",
        }
    )

    with app.app_context():
        db.create_all()
        from app.models import Role
        from app.utils.permissions_seed import migrate_legacy_users, seed_permissions, seed_roles

        for role_name in ("admin", "user", "manager", "subcontractor"):
            if Role.query.filter_by(name=role_name).first() is None:
                db.session.add(Role(name=role_name, description=f"Test {role_name} role", is_system_role=True))
        db.session.commit()
        seed_permissions()
        seed_roles(silent=True)
        migrate_legacy_users()

        settings = Settings()
        db.session.add(settings)
        db.session.commit()
        yield app
        db.session.remove()
        try:
            db.drop_all()
        except Exception:
            pass
        try:
            db.engine.dispose()
        except Exception:
            pass
        try:
            if os.path.exists(unique_db_path):
                os.remove(unique_db_path)
        except Exception:
            pass


@pytest.fixture
def client(app):
    """Test client"""
    return app.test_client()


@pytest.fixture
def test_user(app):
    """Create a test user and return its ID"""
    from app.models import Role

    user = User(username="testuser", email="test@example.com", role="user")
    user.set_password("password")
    user.is_active = True
    db.session.add(user)
    db.session.flush()
    user_role = Role.query.filter_by(name="user").first()
    if user_role:
        user.roles.append(user_role)
    db.session.commit()
    from tests.conftest import grant_permissions

    grant_permissions(user, "create_projects", "create_clients")
    # Re-query to avoid relying on possibly expired instance state
    uid = db.session.query(User.id).filter_by(username="testuser").scalar()
    return int(uid)


@pytest.fixture
def admin_user(app):
    """Create an admin user"""
    user = User(username="admin", email="admin@example.com", role="admin")
    user.set_password("password")
    user.is_active = True
    db.session.add(user)
    db.session.commit()
    return user


@pytest.fixture
def api_token(app, test_user):
    """Create an API token with full permissions (uses app fixture's application context)."""
    user_id = int(test_user)
    token, plain_token = ApiToken.create_token(
        user_id=user_id,
        name="Test Token",
        description="For testing",
        scopes="read:projects,write:projects,read:time_entries,write:time_entries,read:tasks,write:tasks,read:clients,write:clients,read:reports,read:users,read:ai,write:ai",
    )
    db.session.add(token)
    db.session.commit()
    return plain_token


@pytest.fixture
def test_project(app, test_user, test_client_model):
    """Create a test project"""
    project = Project(
        name="Test Project",
        description="A test project",
        hourly_rate=75.0,
        status="active",
        client_id=test_client_model.id,
        created_by=int(test_user),
    )
    db.session.add(project)
    db.session.commit()
    return project


@pytest.fixture
def test_client_model(app, test_user):
    """Create a test client"""
    client_model = Client(
        name="Test Client",
        email="client@example.com",
        company="Test Company",
        created_by=int(test_user),
    )
    db.session.add(client_model)
    db.session.commit()
    return client_model


class TestAPIAuthentication:
    """Test API authentication"""

    def test_no_token(self, client):
        """Test request without token"""
        response = client.get("/api/v1/projects")
        assert response.status_code == 401
        data = json.loads(response.data)
        assert "error" in data

    def test_invalid_token(self, client):
        """Test request with invalid token"""
        headers = {"Authorization": "Bearer invalid_token"}
        response = client.get("/api/v1/projects", headers=headers)
        assert response.status_code == 401

    def test_valid_bearer_token(self, client, api_token):
        """Test request with valid Bearer token"""
        headers = {"Authorization": f"Bearer {api_token}"}
        response = client.get("/api/v1/projects", headers=headers)
        assert response.status_code == 200

    def test_valid_api_key_header(self, client, api_token):
        """Test request with valid X-API-Key header"""
        headers = {"X-API-Key": api_token}
        response = client.get("/api/v1/projects", headers=headers)
        assert response.status_code == 200

    def test_insufficient_scope(self, app, client, test_user, test_client_model):
        """Test request with insufficient scope"""
        # Create token with limited scope
        token, plain_token = ApiToken.create_token(
            user_id=int(test_user), name="Limited Token", scopes="read:projects"  # Only read access
        )
        db.session.add(token)
        db.session.commit()

        headers = {"Authorization": f"Bearer {plain_token}"}

        # Should work for read
        response = client.get("/api/v1/projects", headers=headers)
        assert response.status_code == 200

        # Should fail for write (include client_id so we hit scope check, not validation)
        response = client.post(
            "/api/v1/projects",
            json={"name": "New Project", "client_id": test_client_model.id},
            headers=headers,
        )
        assert response.status_code == 403
        data = json.loads(response.data)
        assert "Insufficient permissions" in data["error"]


class TestAIHelperAPI:
    """Test shared AI helper API endpoints."""

    def test_ai_context_preview_uses_token_auth(self, app, client, api_token, test_project):
        app.config["AI_ENABLED"] = True
        headers = {"Authorization": f"Bearer {api_token}"}
        response = client.get("/api/v1/ai/context-preview", headers=headers)

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["success"] is True
        assert "context" in data
        assert "provider" in data

    def test_ai_context_preview_returns_503_when_disabled(self, client, api_token):
        headers = {"Authorization": f"Bearer {api_token}"}
        response = client.get("/api/v1/ai/context-preview", headers=headers)
        assert response.status_code == 503
        data = json.loads(response.data)
        assert data["success"] is False
        assert data["error_code"] == "ai_disabled"

    def test_ai_chat_returns_disabled_error_when_not_enabled(self, client, api_token):
        headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}
        response = client.post("/api/v1/ai/chat", json={"prompt": "What did I do today?"}, headers=headers)

        assert response.status_code == 503
        data = json.loads(response.data)
        assert data["error_code"] == "ai_disabled"


class TestProjects:
    """Test project endpoints"""

    def test_list_projects(self, client, api_token, test_project):
        """Test listing projects"""
        headers = {"Authorization": f"Bearer {api_token}"}
        response = client.get("/api/v1/projects", headers=headers)

        assert response.status_code == 200
        data = json.loads(response.data)
        assert "projects" in data
        assert "pagination" in data
        assert len(data["projects"]) == 1
        assert data["projects"][0]["name"] == "Test Project"

    def test_get_project(self, client, api_token, test_project):
        """Test getting a single project"""
        headers = {"Authorization": f"Bearer {api_token}"}
        response = client.get(f"/api/v1/projects/{test_project.id}", headers=headers)

        assert response.status_code == 200
        data = json.loads(response.data)
        assert "project" in data
        assert data["project"]["name"] == "Test Project"

    def test_create_project(self, client, api_token, test_client_model):
        """Test creating a project"""
        headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}
        project_data = {
            "name": "New Project",
            "description": "A new project",
            "client_id": test_client_model.id,
            "hourly_rate": 100.0,
        }

        response = client.post("/api/v1/projects", json=project_data, headers=headers)

        assert response.status_code == 201
        data = json.loads(response.data)
        assert "project" in data
        assert data["project"]["name"] == "New Project"

    def test_update_project(self, client, api_token, test_project):
        """Test updating a project"""
        headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}
        update_data = {"name": "Updated Project", "hourly_rate": 150.0}

        response = client.put(f"/api/v1/projects/{test_project.id}", json=update_data, headers=headers)

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["project"]["name"] == "Updated Project"
        assert data["project"]["hourly_rate"] == 150.0

    def test_delete_project(self, client, api_token, test_project):
        """Test archiving a project"""
        headers = {"Authorization": f"Bearer {api_token}"}
        response = client.delete(f"/api/v1/projects/{test_project.id}", headers=headers)

        assert response.status_code == 200

        # Verify project is archived
        # Ensure we don't read a stale instance from the identity map
        db.session.expire_all()
        project = Project.query.get(test_project.id)
        assert project.status == "archived"


class TestTimeEntries:
    """Test time entry endpoints"""

    def test_list_time_entries(self, client, api_token, test_user, test_project):
        """Test listing time entries"""
        entry = TimeEntry(
            user_id=int(test_user),
            project_id=test_project.id,
            start_time=datetime.utcnow() - timedelta(hours=2),
            end_time=datetime.utcnow(),
            source="api",
            billable=True,
        )
        db.session.add(entry)
        db.session.commit()

        headers = {"Authorization": f"Bearer {api_token}"}
        response = client.get("/api/v1/time-entries", headers=headers)

        assert response.status_code == 200
        data = json.loads(response.data)
        assert "time_entries" in data
        assert len(data["time_entries"]) == 1

    def test_create_time_entry(self, client, api_token, test_project):
        """Test creating a time entry"""
        headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}
        entry_data = {
            "project_id": test_project.id,
            "start_time": "2024-01-15T09:00:00Z",
            "end_time": "2024-01-15T17:00:00Z",
            "notes": "Development work",
            "billable": True,
        }

        response = client.post("/api/v1/time-entries", json=entry_data, headers=headers)

        assert response.status_code == 201
        data = json.loads(response.data)
        assert "time_entry" in data
        assert data["time_entry"]["notes"] == "Development work"

    def test_update_time_entry(self, client, api_token, test_user, test_project):
        """Test updating a time entry"""
        entry = TimeEntry(
            user_id=int(test_user),
            project_id=test_project.id,
            start_time=datetime.utcnow() - timedelta(hours=2),
            end_time=datetime.utcnow(),
            notes="Original notes",
            source="api",
            billable=True,
        )
        db.session.add(entry)
        db.session.commit()
        entry_id = entry.id

        headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}
        update_data = {"notes": "Updated notes", "billable": False}

        response = client.put(f"/api/v1/time-entries/{entry_id}", json=update_data, headers=headers)

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["time_entry"]["notes"] == "Updated notes"
        assert data["time_entry"]["billable"] is False


class TestTimer:
    """Test timer control endpoints"""

    def test_get_timer_status_no_active(self, client, api_token):
        """Test getting timer status when no timer is active"""
        headers = {"Authorization": f"Bearer {api_token}"}
        response = client.get("/api/v1/timer/status", headers=headers)

        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["active"] == False
        assert data["timer"] is None
        assert "idle_timeout_minutes" in data
        assert isinstance(data["idle_timeout_minutes"], int)
        assert data["idle_timeout_minutes"] >= 1

    def test_start_timer(self, client, api_token, test_project):
        """Test starting a timer"""
        headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}
        timer_data = {"project_id": test_project.id}

        response = client.post("/api/v1/timer/start", json=timer_data, headers=headers)

        assert response.status_code == 201
        data = json.loads(response.data)
        assert "timer" in data
        assert data["timer"]["project_id"] == test_project.id

    def test_start_timer_client_only(self, client, api_token, test_client_model):
        """Start a timer with client_id and no project_id."""
        headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}
        response = client.post(
            "/api/v1/timer/start",
            json={"client_id": test_client_model.id, "notes": "Client-only work"},
            headers=headers,
        )

        assert response.status_code == 201
        data = json.loads(response.data)
        assert data["timer"]["client_id"] == test_client_model.id
        assert data["timer"]["project_id"] is None
        assert data["timer"]["task_id"] is None

    def test_start_timer_client_only_rejects_task_id(self, client, api_token, test_client_model):
        """task_id is not allowed for client-only timer starts."""
        headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}
        response = client.post(
            "/api/v1/timer/start",
            json={"client_id": test_client_model.id, "task_id": 1},
            headers=headers,
        )

        assert response.status_code == 400

    def test_start_timer_conflict_includes_active_timer(self, client, api_token, test_user, test_project):
        """Starting while a timer is running returns 409 with the active timer embedded."""
        active = TimeEntry(
            user_id=int(test_user),
            project_id=test_project.id,
            start_time=datetime.utcnow(),
            end_time=None,
            source="api",
            billable=True,
            notes="Already running",
        )
        db.session.add(active)
        db.session.commit()
        active_id = active.id

        headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}
        response = client.post(
            "/api/v1/timer/start",
            json={"project_id": test_project.id},
            headers=headers,
        )

        assert response.status_code == 409
        data = json.loads(response.data)
        assert data["success"] is False
        assert data["error_code"] == "timer_already_running"
        assert data.get("timer") is not None
        assert data["timer"]["id"] == active_id
        assert data["timer"]["project_id"] == test_project.id
        assert data["timer"]["end_time"] is None

    def test_stop_timer(self, client, api_token, test_user, test_project):
        """Test stopping a timer"""
        timer = TimeEntry(
            user_id=int(test_user),
            project_id=test_project.id,
            start_time=datetime.utcnow(),
            end_time=None,
            source="api",
            billable=True,
        )
        db.session.add(timer)
        db.session.commit()

        headers = {"Authorization": f"Bearer {api_token}"}
        response = client.post("/api/v1/timer/stop", headers=headers)

        assert response.status_code == 200
        data = json.loads(response.data)
        assert "time_entry" in data
        assert data["time_entry"]["end_time"] is not None

    def test_stop_timer_with_stop_time(self, client, api_token, test_user, test_project, app):
        """Test idle-style stop with an explicit stop_time"""
        from datetime import timedelta

        from app.models.time_entry import local_now

        start = local_now() - timedelta(hours=1)
        stop_at = start + timedelta(minutes=30)
        timer = TimeEntry(
            user_id=int(test_user),
            project_id=test_project.id,
            start_time=start,
            end_time=None,
            source="api",
            billable=True,
        )
        db.session.add(timer)
        db.session.commit()

        headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}
        # Naive ISO — treated as local app time, matching stored start_time
        response = client.post(
            "/api/v1/timer/stop",
            json={"stop_time": stop_at.isoformat()},
            headers=headers,
        )

        assert response.status_code == 200
        data = json.loads(response.data)
        assert "time_entry" in data
        assert data["time_entry"]["end_time"] is not None
        # Duration should reflect ~30 minutes, not the full hour
        assert data["time_entry"]["duration_seconds"] is not None
        assert 25 * 60 <= data["time_entry"]["duration_seconds"] <= 35 * 60

    def test_timer_heartbeat(self, client, api_token, test_user, test_project, app):
        """Heartbeat updates last_heartbeat_at and clears idle_notified_at."""
        from datetime import timedelta

        from app.models.time_entry import local_now

        start = local_now() - timedelta(hours=1)
        timer = TimeEntry(
            user_id=int(test_user),
            project_id=test_project.id,
            start_time=start,
            end_time=None,
            source="api",
            billable=True,
        )
        timer.last_heartbeat_at = start
        timer.idle_notified_at = local_now() - timedelta(minutes=2)
        db.session.add(timer)
        db.session.commit()
        timer_id = timer.id

        headers = {"Authorization": f"Bearer {api_token}"}
        response = client.post("/api/v1/timer/heartbeat", headers=headers)
        assert response.status_code == 204

        refreshed = db.session.get(TimeEntry, timer_id)
        assert refreshed.last_heartbeat_at is not None
        assert refreshed.last_heartbeat_at > start
        assert refreshed.idle_notified_at is None

    def test_timer_heartbeat_no_active(self, client, api_token):
        headers = {"Authorization": f"Bearer {api_token}"}
        response = client.post("/api/v1/timer/heartbeat", headers=headers)
        assert response.status_code == 400

    def test_check_idle_timers_notifies_then_stops(self, client, api_token, test_user, test_project, app):
        """Server idle job notifies on first pass, then flags for review after
        grace — the timer keeps running so recorded time is never truncated."""
        from datetime import timedelta

        from app.models import Settings
        from app.models.time_entry import local_now
        from app.utils.scheduled_tasks import check_idle_timers

        settings = Settings.get_settings()
        settings.idle_timeout_minutes = 30
        settings.idle_unanswered_action = "review"
        db.session.commit()

        start = local_now() - timedelta(hours=2)
        timer = TimeEntry(
            user_id=int(test_user),
            project_id=test_project.id,
            start_time=start,
            end_time=None,
            source="api",
            billable=True,
        )
        timer.last_heartbeat_at = local_now() - timedelta(hours=1)
        db.session.add(timer)
        db.session.commit()
        timer_id = timer.id

        # First pass: notify
        check_idle_timers()
        refreshed = db.session.get(TimeEntry, timer_id)
        assert refreshed.end_time is None
        assert refreshed.idle_notified_at is not None

        # Second pass after grace: flag for review, timer KEEPS RUNNING
        refreshed.idle_notified_at = local_now() - timedelta(minutes=6)
        db.session.commit()
        check_idle_timers()
        flagged = db.session.get(TimeEntry, timer_id)
        assert flagged.end_time is None
        assert flagged.idle_flagged_at is not None

    def test_check_idle_timers_auto_stop_mode(self, client, api_token, test_user, test_project, app):
        """With idle_unanswered_action=auto_stop, grace expiry stops at credited time."""
        from datetime import timedelta

        from app.models import Settings
        from app.models.time_entry import local_now
        from app.utils.scheduled_tasks import check_idle_timers

        settings = Settings.get_settings()
        settings.idle_timeout_minutes = 30
        settings.idle_unanswered_action = "auto_stop"
        settings.idle_auto_stop_hours = 0
        db.session.commit()

        start = local_now() - timedelta(hours=2)
        last_hb = local_now() - timedelta(hours=1)
        timer = TimeEntry(
            user_id=int(test_user),
            project_id=test_project.id,
            start_time=start,
            end_time=None,
            source="api",
            billable=True,
        )
        timer.last_heartbeat_at = last_hb
        timer.idle_notified_at = local_now() - timedelta(minutes=6)
        db.session.add(timer)
        db.session.commit()
        timer_id = timer.id

        check_idle_timers()
        stopped = db.session.get(TimeEntry, timer_id)
        assert stopped.end_time is not None
        assert stopped.idle_flagged_at is None
        expected_stop = last_hb + timedelta(minutes=30)
        if getattr(expected_stop, "tzinfo", None) is not None:
            expected_stop = expected_stop.replace(tzinfo=None)
        end = stopped.end_time
        if getattr(end, "tzinfo", None) is not None:
            end = end.replace(tzinfo=None)
        assert abs((end - expected_stop).total_seconds()) < 5

    def test_check_idle_timers_safety_cap_stops_and_keeps_flag(self, client, api_token, test_user, test_project, app):
        """With the safety cap enabled, an unanswered flagged timer is stopped
        credited to last activity but stays flagged for review."""
        from datetime import timedelta

        from app.models import Settings
        from app.models.time_entry import local_now
        from app.utils.scheduled_tasks import check_idle_timers

        settings = Settings.get_settings()
        settings.idle_timeout_minutes = 30
        settings.idle_unanswered_action = "review"
        settings.idle_auto_stop_hours = 1
        db.session.commit()

        start = local_now() - timedelta(hours=4)
        timer = TimeEntry(
            user_id=int(test_user),
            project_id=test_project.id,
            start_time=start,
            end_time=None,
            source="api",
            billable=True,
        )
        timer.last_heartbeat_at = local_now() - timedelta(hours=3)
        timer.idle_notified_at = local_now() - timedelta(minutes=30)
        timer.idle_flagged_at = local_now() - timedelta(hours=2)
        db.session.add(timer)
        db.session.commit()
        timer_id = timer.id

        check_idle_timers()
        stopped = db.session.get(TimeEntry, timer_id)
        assert stopped.end_time is not None
        # Still flagged so the user reviews/adjusts the entry
        assert stopped.idle_flagged_at is not None

        expected_stop = timer.last_heartbeat_at + timedelta(minutes=30)
        if getattr(expected_stop, "tzinfo", None) is not None:
            expected_stop = expected_stop.replace(tzinfo=None)
        end = stopped.end_time
        if getattr(end, "tzinfo", None) is not None:
            end = end.replace(tzinfo=None)
        assert abs((end - expected_stop).total_seconds()) < 5

    def test_timer_review_endpoints(self, client, api_token, test_user, test_project, app):
        """POST /api/v1/timer/review supports trim / keep / continue actions."""
        import json as _json
        from datetime import timedelta

        from app.models import Settings
        from app.models.time_entry import local_now

        settings = Settings.get_settings()
        settings.idle_timeout_minutes = 30
        db.session.commit()

        def make_timer():
            # End any still-running timer so active_timer resolves to the new one
            active = TimeEntry.query.filter_by(user_id=int(test_user), end_time=None).all()
            for t in active:
                t.stop_timer()
            timer = TimeEntry(
                user_id=int(test_user),
                project_id=test_project.id,
                start_time=local_now() - timedelta(hours=2),
                end_time=None,
                source="api",
                billable=True,
            )
            timer.last_heartbeat_at = local_now() - timedelta(hours=1)
            timer.idle_flagged_at = local_now() - timedelta(minutes=10)
            db.session.add(timer)
            db.session.commit()
            return timer

        headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}

        # continue: clears the flag, keeps running
        timer = make_timer()
        response = client.post("/api/v1/timer/review", headers=headers, data=_json.dumps({"action": "continue"}))
        assert response.status_code == 200
        data = response.get_json()
        assert data["stopped"] is False
        refreshed = db.session.get(TimeEntry, timer.id)
        assert refreshed.end_time is None
        assert refreshed.idle_flagged_at is None

        # trim: stops credited to last activity + idle timeout
        timer = make_timer()
        response = client.post("/api/v1/timer/review", headers=headers, data=_json.dumps({"action": "trim"}))
        assert response.status_code == 200
        data = response.get_json()
        assert data["stopped"] is True
        trimmed = db.session.get(TimeEntry, timer.id)
        assert trimmed.end_time is not None
        assert (trimmed.duration_seconds or 0) >= 85 * 60

        # keep: stops at now
        timer = make_timer()
        response = client.post("/api/v1/timer/review", headers=headers, data=_json.dumps({"action": "keep"}))
        assert response.status_code == 200
        kept = db.session.get(TimeEntry, timer.id)
        assert kept.end_time is not None
        assert (kept.duration_seconds or 0) >= 115 * 60

    def test_check_idle_timers_skips_paused(self, client, api_token, test_user, test_project, app):
        """Paused timers must not be idle-notified or auto-stopped."""
        from datetime import timedelta

        from app.models import Settings
        from app.models.time_entry import local_now
        from app.utils.scheduled_tasks import check_idle_timers

        settings = Settings.get_settings()
        settings.idle_timeout_minutes = 30
        db.session.commit()

        start = local_now() - timedelta(hours=2)
        timer = TimeEntry(
            user_id=int(test_user),
            project_id=test_project.id,
            start_time=start,
            end_time=None,
            source="api",
            billable=True,
        )
        timer.last_heartbeat_at = local_now() - timedelta(hours=1)
        timer.paused_at = local_now() - timedelta(minutes=10)
        db.session.add(timer)
        db.session.commit()
        timer_id = timer.id

        check_idle_timers()
        refreshed = db.session.get(TimeEntry, timer_id)
        assert refreshed.end_time is None
        assert refreshed.idle_notified_at is None
        assert refreshed.paused_at is not None


class TestTasks:
    """Test task endpoints"""

    def test_list_tasks(self, client, api_token, test_user, test_project):
        """Test listing tasks"""
        task = Task(
            name="Test Task",
            project_id=test_project.id,
            status="todo",
            priority="medium",
            created_by=int(test_user),
        )
        db.session.add(task)
        db.session.commit()

        headers = {"Authorization": f"Bearer {api_token}"}
        response = client.get(f"/api/v1/tasks?project_id={test_project.id}", headers=headers)

        assert response.status_code == 200
        data = json.loads(response.data)
        assert "tasks" in data
        assert len(data["tasks"]) == 1

    def test_create_task(self, client, api_token, test_project):
        """Test creating a task"""
        headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}
        task_data = {
            "name": "New Task",
            "description": "Task description",
            "project_id": test_project.id,
            "status": "todo",
            "priority": "medium",
        }

        response = client.post("/api/v1/tasks", json=task_data, headers=headers)

        assert response.status_code == 201
        data = json.loads(response.data)
        assert "task" in data
        assert data["task"]["name"] == "New Task"

    def test_list_tasks_status_active_alias(self, client, api_token, test_user, test_project):
        """status=active excludes done/cancelled and includes custom Kanban keys."""
        open_task = Task(
            name="Open Task",
            project_id=test_project.id,
            status="todo",
            priority="medium",
            created_by=int(test_user),
        )
        on_hold_task = Task(
            name="On Hold Task",
            project_id=test_project.id,
            status="on_hold",
            priority="medium",
            created_by=int(test_user),
        )
        blocked_task = Task(
            name="Blocked Task",
            project_id=test_project.id,
            status="blocked",
            priority="medium",
            created_by=int(test_user),
        )
        done_task = Task(
            name="Done Task",
            project_id=test_project.id,
            status="done",
            priority="medium",
            created_by=int(test_user),
        )
        cancelled_task = Task(
            name="Cancelled Task",
            project_id=test_project.id,
            status="cancelled",
            priority="medium",
            created_by=int(test_user),
        )
        db.session.add_all([open_task, on_hold_task, blocked_task, done_task, cancelled_task])
        db.session.commit()

        headers = {"Authorization": f"Bearer {api_token}"}
        response = client.get(
            f"/api/v1/tasks?project_id={test_project.id}&status=active",
            headers=headers,
        )

        assert response.status_code == 200
        data = json.loads(response.data)
        names = {t["name"] for t in data["tasks"]}
        assert names == {"Open Task", "On Hold Task", "Blocked Task"}

    def test_list_tasks_status_exact_match(self, client, api_token, test_user, test_project):
        """status=done returns only done tasks"""
        open_task = Task(
            name="Open Task",
            project_id=test_project.id,
            status="todo",
            priority="medium",
            created_by=int(test_user),
        )
        done_task = Task(
            name="Done Task",
            project_id=test_project.id,
            status="done",
            priority="medium",
            created_by=int(test_user),
        )
        db.session.add_all([open_task, done_task])
        db.session.commit()

        headers = {"Authorization": f"Bearer {api_token}"}
        response = client.get(
            f"/api/v1/tasks?project_id={test_project.id}&status=done",
            headers=headers,
        )

        assert response.status_code == 200
        data = json.loads(response.data)
        assert len(data["tasks"]) == 1
        assert data["tasks"][0]["name"] == "Done Task"

    def test_list_tasks_status_comma_separated(self, client, api_token, test_user, test_project):
        """Comma-separated status values return tasks matching any listed status"""
        todo_task = Task(
            name="Todo Task",
            project_id=test_project.id,
            status="todo",
            priority="medium",
            created_by=int(test_user),
        )
        review_task = Task(
            name="Review Task",
            project_id=test_project.id,
            status="review",
            priority="medium",
            created_by=int(test_user),
        )
        done_task = Task(
            name="Done Task",
            project_id=test_project.id,
            status="done",
            priority="medium",
            created_by=int(test_user),
        )
        db.session.add_all([todo_task, review_task, done_task])
        db.session.commit()

        headers = {"Authorization": f"Bearer {api_token}"}
        response = client.get(
            f"/api/v1/tasks?project_id={test_project.id}&status=todo,review",
            headers=headers,
        )

        assert response.status_code == 200
        data = json.loads(response.data)
        names = {task["name"] for task in data["tasks"]}
        assert names == {"Todo Task", "Review Task"}

    def test_create_task_with_milestone(self, client, api_token, test_user, test_project):
        """POST /tasks accepts milestone_id when it belongs to the project."""
        milestone = Milestone(project_id=test_project.id, name="M1", created_by=int(test_user))
        db.session.add(milestone)
        db.session.commit()

        headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}
        response = client.post(
            "/api/v1/tasks",
            json={
                "name": "Milestone Task",
                "project_id": test_project.id,
                "priority": "medium",
                "milestone_id": milestone.id,
            },
            headers=headers,
        )

        assert response.status_code == 201
        data = json.loads(response.data)
        assert data["task"]["milestone_id"] == milestone.id

    def test_create_task_rejects_foreign_milestone(self, client, api_token, test_user, test_project, test_client_model):
        """POST /tasks returns 400 when milestone belongs to another project."""
        other_project = Project(
            name="Other Project",
            description="Other",
            hourly_rate=50.0,
            status="active",
            client_id=test_client_model.id,
            created_by=int(test_user),
        )
        db.session.add(other_project)
        db.session.flush()
        foreign_milestone = Milestone(project_id=other_project.id, name="Foreign", created_by=int(test_user))
        db.session.add(foreign_milestone)
        db.session.commit()

        headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}
        response = client.post(
            "/api/v1/tasks",
            json={
                "name": "Bad Milestone Task",
                "project_id": test_project.id,
                "priority": "medium",
                "milestone_id": foreign_milestone.id,
            },
            headers=headers,
        )

        assert response.status_code == 400

    def test_update_task_milestone_unlink_and_reject(
        self, client, api_token, test_user, test_project, test_client_model
    ):
        """PATCH can set, clear, and reject invalid milestone_id."""
        milestone = Milestone(project_id=test_project.id, name="M1", created_by=int(test_user))
        other_project = Project(
            name="Other Project",
            description="Other",
            hourly_rate=50.0,
            status="active",
            client_id=test_client_model.id,
            created_by=int(test_user),
        )
        db.session.add_all([milestone, other_project])
        db.session.flush()
        foreign_milestone = Milestone(project_id=other_project.id, name="Foreign", created_by=int(test_user))
        task = Task(
            name="Linked Task",
            project_id=test_project.id,
            status="todo",
            priority="medium",
            created_by=int(test_user),
        )
        db.session.add_all([foreign_milestone, task])
        db.session.commit()
        task.milestone_id = milestone.id
        db.session.commit()

        headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}

        bad = client.patch(
            f"/api/v1/tasks/{task.id}",
            json={"milestone_id": foreign_milestone.id},
            headers=headers,
        )
        assert bad.status_code == 400

        unlink = client.patch(
            f"/api/v1/tasks/{task.id}",
            json={"milestone_id": None},
            headers=headers,
        )
        assert unlink.status_code == 200
        assert json.loads(unlink.data)["task"]["milestone_id"] is None

        relink = client.patch(
            f"/api/v1/tasks/{task.id}",
            json={"milestone_id": milestone.id},
            headers=headers,
        )
        assert relink.status_code == 200
        assert json.loads(relink.data)["task"]["milestone_id"] == milestone.id

    def test_list_tasks_filter_by_milestone(self, client, api_token, test_user, test_project):
        """GET /tasks?milestone_id= returns only tasks linked to that milestone."""
        milestone = Milestone(project_id=test_project.id, name="M1", created_by=int(test_user))
        db.session.add(milestone)
        db.session.flush()
        linked = Task(
            name="Linked",
            project_id=test_project.id,
            status="todo",
            priority="medium",
            created_by=int(test_user),
        )
        unlinked = Task(
            name="Unlinked",
            project_id=test_project.id,
            status="todo",
            priority="medium",
            created_by=int(test_user),
        )
        db.session.add_all([linked, unlinked])
        db.session.commit()
        linked.milestone_id = milestone.id
        db.session.commit()

        headers = {"Authorization": f"Bearer {api_token}"}
        response = client.get(
            f"/api/v1/tasks?project_id={test_project.id}&milestone_id={milestone.id}",
            headers=headers,
        )

        assert response.status_code == 200
        data = json.loads(response.data)
        names = {t["name"] for t in data["tasks"]}
        assert names == {"Linked"}

    def test_task_write_follows_web_rules(self, client, api_token, test_user, test_project):
        """Creator may change and delete their task; a project viewer who is neither creator nor editor gets 403."""
        from app.models import Permission, Role

        viewer_role = Role(name="project_viewer", description="Sees all projects, cannot edit them")
        db.session.add(viewer_role)
        for name in ("view_projects", "view_clients", "create_tasks"):
            viewer_role.add_permission(Permission.query.filter_by(name=name).first())
        viewer = User(username="viewer", email="viewer@example.com", role="user")
        viewer.is_active = True
        viewer.roles.append(viewer_role)
        task = Task(name="Owned", project_id=test_project.id, status="todo", priority="medium", created_by=test_user)
        db.session.add_all([viewer, task])
        db.session.commit()
        viewer_token, viewer_plain = ApiToken.create_token(
            user_id=viewer.id, name="Viewer", scopes="read:tasks,write:tasks"
        )
        db.session.add(viewer_token)
        db.session.commit()

        viewer_headers = {"Authorization": f"Bearer {viewer_plain}", "Content-Type": "application/json"}
        assert client.patch(f"/api/v1/tasks/{task.id}", json={"name": "x"}, headers=viewer_headers).status_code == 403
        assert client.delete(f"/api/v1/tasks/{task.id}", headers=viewer_headers).status_code == 403
        # Seeing the project is enough to add a task to it, as in the web UI
        created = client.post(
            "/api/v1/tasks", json={"name": "From viewer", "project_id": test_project.id}, headers=viewer_headers
        )
        assert created.status_code == 201

        owner_headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}
        assert (
            client.patch(f"/api/v1/tasks/{task.id}", json={"name": "Renamed"}, headers=owner_headers).status_code == 200
        )
        assert client.delete(f"/api/v1/tasks/{task.id}", headers=owner_headers).status_code == 200

    def test_task_create_hidden_project_is_404(self, client, app, test_project):
        """A user who cannot see the project cannot add tasks to it."""
        from app.models import Role

        outsider = User(username="outsider", email="outsider@example.com", role="user")
        outsider.is_active = True
        outsider.roles.append(Role.query.filter_by(name="user").first())
        db.session.add(outsider)
        db.session.commit()
        token, plain = ApiToken.create_token(user_id=outsider.id, name="Outsider", scopes="read:tasks,write:tasks")
        db.session.add(token)
        db.session.commit()
        headers = {"Authorization": f"Bearer {plain}", "Content-Type": "application/json"}
        r = client.post("/api/v1/tasks", json={"name": "Nope", "project_id": test_project.id}, headers=headers)
        assert r.status_code == 404


class TestClients:
    """Test client endpoints"""

    def test_list_clients(self, client, api_token, test_client_model):
        """Test listing clients"""
        headers = {"Authorization": f"Bearer {api_token}"}
        response = client.get("/api/v1/clients", headers=headers)

        assert response.status_code == 200
        data = json.loads(response.data)
        assert "clients" in data
        assert len(data["clients"]) == 1

    def test_create_client(self, client, api_token):
        """Test creating a client"""
        headers = {"Authorization": f"Bearer {api_token}", "Content-Type": "application/json"}
        client_data = {"name": "New Client", "email": "newclient@example.com", "company": "New Company"}

        response = client.post("/api/v1/clients", json=client_data, headers=headers)

        assert response.status_code == 201
        data = json.loads(response.data)
        assert "client" in data
        assert data["client"]["name"] == "New Client"

    def test_get_client_by_id(self, client, api_token, test_client_model):
        """Issue #716: GET /api/v1/clients/<id> must not 500 on dynamic projects."""
        headers = {"Authorization": f"Bearer {api_token}"}
        response = client.get(f"/api/v1/clients/{test_client_model.id}", headers=headers)
        assert response.status_code == 200
        data = json.loads(response.data)
        assert "client" in data
        assert data["client"]["id"] == test_client_model.id
        assert data["client"]["name"] == test_client_model.name


class TestReports:
    """Test report endpoints"""

    def test_summary_report(self, client, api_token, test_user, test_project):
        """Test getting summary report"""
        now = datetime.utcnow()
        entry1 = TimeEntry(
            user_id=int(test_user),
            project_id=test_project.id,
            start_time=now - timedelta(hours=10),
            end_time=now - timedelta(hours=8),
            source="api",
            billable=True,
        )
        entry2 = TimeEntry(
            user_id=int(test_user),
            project_id=test_project.id,
            start_time=now - timedelta(hours=5),
            end_time=now - timedelta(hours=3),
            billable=True,
            source="api",
        )
        db.session.add_all([entry1, entry2])
        db.session.commit()

        headers = {"Authorization": f"Bearer {api_token}"}
        response = client.get("/api/v1/reports/summary", headers=headers)

        assert response.status_code == 200
        data = json.loads(response.data)
        assert "summary" in data
        assert data["summary"]["total_entries"] == 2


class TestPagination:
    """Test pagination"""

    def test_pagination_params(self, client, api_token, test_project, test_client_model):
        """Test pagination parameters"""
        for i in range(15):
            project = Project(
                name=f"Paginate Project {i}",
                status="active",
                client_id=test_client_model.id,
                created_by=test_project.created_by,
            )
            db.session.add(project)
        db.session.commit()

        headers = {"Authorization": f"Bearer {api_token}"}

        # Test per_page (1 from test_project fixture + 15 new = 16 active projects)
        response = client.get("/api/v1/projects?per_page=5", headers=headers)
        assert response.status_code == 200
        data = json.loads(response.data)
        assert len(data["projects"]) == 5
        assert data["pagination"]["per_page"] == 5

        # Test page
        response = client.get("/api/v1/projects?page=2&per_page=5", headers=headers)
        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["pagination"]["page"] == 2


class TestSystemEndpoints:
    """Test system endpoints"""

    def test_api_info(self, client):
        """Test API info endpoint (no auth required)"""
        response = client.get("/api/v1/info")
        assert response.status_code == 200
        data = json.loads(response.data)
        assert "api_version" in data
        assert "endpoints" in data
        assert "setup_required" in data
        assert isinstance(data["setup_required"], bool)

    def test_health_check(self, client):
        """Test health check endpoint (no auth required)"""
        response = client.get("/api/v1/health")
        assert response.status_code == 200
        data = json.loads(response.data)
        assert data["status"] == "healthy"
