"""Tests for client-level billable enforcement and super_admin bootstrap heal."""

from datetime import timedelta

import pytest

from app import db
from app.models import Client, Project, Role, User
from app.models.time_entry import local_now
from app.services import ProjectService, TimeTrackingService
from app.utils.billable import (
    cascade_projects_non_billable,
    enforce_project_billable,
    resolve_default_billable,
)
from app.utils.database_bootstrap import ensure_super_admin_exists


@pytest.mark.unit
def test_resolve_default_billable_from_client_and_project(app, test_client, test_user):
    billable_client = test_client
    billable_client.billable = True
    non_billable = Client(name="Internal Co", billable=False, created_by=test_user.id)
    non_billable.status = "active"
    db.session.add(non_billable)
    db.session.commit()

    project_on = Project(
        name="External Work",
        client_id=billable_client.id,
        billable=True,
        created_by=test_user.id,
    )
    project_off = Project(
        name="Internal Work",
        client_id=non_billable.id,
        billable=False,
        created_by=test_user.id,
    )
    db.session.add_all([project_on, project_off])
    db.session.commit()

    assert resolve_default_billable(client=billable_client, project=project_on) is True
    assert resolve_default_billable(client=billable_client, project=project_on, requested=False) is False
    assert resolve_default_billable(client=non_billable, project=project_off, requested=True) is False
    assert resolve_default_billable(project=project_off, requested=True) is False
    assert enforce_project_billable(non_billable, True) is False
    assert enforce_project_billable(billable_client, True) is True


@pytest.mark.unit
def test_project_service_forces_non_billable_under_non_billable_client(app, test_user):
    client = Client(name="Non Bill Client", billable=False, created_by=test_user.id)
    client.status = "active"
    db.session.add(client)
    db.session.commit()

    service = ProjectService()
    result = service.create_project(
        name="Should Be Non Billable",
        client_id=client.id,
        billable=True,
        created_by=test_user.id,
    )
    assert result["success"] is True
    assert result["project"].billable is False

    result2 = service.update_project(
        project_id=result["project"].id,
        user_id=test_user.id,
        billable=True,
    )
    assert result2["success"] is True
    assert result2["project"].billable is False


@pytest.mark.unit
def test_cascade_projects_when_client_made_non_billable(app, test_user):
    client = Client(name="Cascade Client", billable=True, created_by=test_user.id)
    client.status = "active"
    db.session.add(client)
    db.session.flush()
    p1 = Project(name="P1", client_id=client.id, billable=True, created_by=test_user.id)
    p2 = Project(name="P2", client_id=client.id, billable=True, created_by=test_user.id)
    db.session.add_all([p1, p2])
    db.session.commit()

    client.billable = False
    updated = cascade_projects_non_billable(client)
    db.session.commit()

    assert updated == 2
    assert Project.query.get(p1.id).billable is False
    assert Project.query.get(p2.id).billable is False


@pytest.mark.unit
def test_manual_entry_inherits_and_locks_non_billable_client(app, test_user):
    client = Client(name="NB Hours Client", billable=False, created_by=test_user.id)
    client.status = "active"
    db.session.add(client)
    db.session.flush()
    project = Project(name="NB Project", client_id=client.id, billable=False, created_by=test_user.id)
    db.session.add(project)
    db.session.commit()

    now = local_now()
    service = TimeTrackingService()
    result = service.create_manual_entry(
        user_id=test_user.id,
        project_id=project.id,
        start_time=now - timedelta(hours=1),
        end_time=now,
        billable=True,
        skip_entry_requirements=True,
    )
    assert result["success"] is True
    assert result["entry"].billable is False

    client_only = service.create_manual_entry(
        user_id=test_user.id,
        client_id=client.id,
        start_time=now - timedelta(hours=3),
        end_time=now - timedelta(hours=2),
        billable=True,
        skip_entry_requirements=True,
    )
    assert client_only["success"] is True
    assert client_only["entry"].billable is False


@pytest.mark.unit
def test_timer_start_uses_project_billable_default(app, test_user, test_client):
    test_client.billable = True
    project = Project(
        name="Billable Timer Project",
        client_id=test_client.id,
        billable=False,
        created_by=test_user.id,
    )
    db.session.add(project)
    db.session.commit()

    service = TimeTrackingService()
    result = service.start_timer(user_id=test_user.id, project_id=project.id)
    assert result["success"] is True
    assert result["timer"].billable is False


@pytest.mark.unit
def test_ensure_super_admin_promotes_existing_admin(app):
    from app.utils.permissions_seed import seed_permissions, seed_roles

    seed_permissions()
    seed_roles(silent=True)

    # Clear any existing super_admin assignments from fixtures
    super_role = Role.query.filter_by(name="super_admin").first()
    admin_role = Role.query.filter_by(name="admin").first()
    assert super_role and admin_role

    for user in User.query.all():
        if super_role in list(user.roles):
            user.roles.remove(super_role)
    db.session.commit()

    # Ensure at least one admin-tier user exists without super_admin
    candidate = User.query.filter_by(role="admin").order_by(User.id.asc()).first()
    if candidate is None:
        candidate = User(username="bootstrap_admin_heal", role="admin")
        candidate.is_active = True
        candidate.set_password("password123")
        candidate.roles.append(admin_role)
        db.session.add(candidate)
        db.session.commit()
    else:
        if admin_role not in candidate.roles:
            candidate.roles.append(admin_role)
            db.session.commit()

    assert not any(r.name == "super_admin" for r in candidate.roles)

    ensure_super_admin_exists(app)

    db.session.refresh(candidate)
    assert any(r.name == "super_admin" for r in candidate.roles)
    assert candidate.is_super_admin is True
