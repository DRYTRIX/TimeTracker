"""Regression tests for open GHSA IDOR / authz advisories (2026-11)."""

from __future__ import annotations

import os
import tempfile
import uuid
from datetime import date, datetime, timedelta
from unittest.mock import patch

import pytest

pytestmark = [pytest.mark.api, pytest.mark.integration]

from app import create_app, db
from app.models import (
    ApiToken,
    Client,
    Contact,
    Invoice,
    Project,
    RecurringInvoice,
    Task,
    User,
)
from app.models.expense_gps import MileageTrack


@pytest.fixture
def app():
    unique_db_path = os.path.join(tempfile.gettempdir(), f"test_sec_idor_{uuid.uuid4().hex}.sqlite")
    app = create_app(
        {
            "TESTING": True,
            "SQLALCHEMY_DATABASE_URI": f"sqlite:///{unique_db_path}",
            "WTF_CSRF_ENABLED": False,
            "LOGIN_DISABLED": False,
        }
    )
    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def _make_user(username, *, role="user", admin=False):
    u = User(username=username, email=f"{username}@example.com", role="admin" if admin else role)
    u.is_active = True
    u.set_password("password123")
    db.session.add(u)
    db.session.commit()
    return u


def _token(user, scopes):
    token, plain = ApiToken.create_token(user_id=user.id, name=f"{user.username}-tok", scopes=scopes)
    db.session.add(token)
    db.session.commit()
    return plain


def _auth(t):
    return {"Authorization": f"Bearer {t}", "Content-Type": "application/json"}


def _login(client, user):
    return client.post(
        "/login",
        data={"username": user.username, "password": "password123"},
        follow_redirects=True,
    )


# ----- GHSA-864q / GHSA-mv6q: project update/archive -----


def test_project_update_archive_denied_without_permission(client, app):
    owner = _make_user("proj_owner", admin=True)
    outsider = _make_user("proj_outsider")
    c = Client(name="PClient", created_by=owner.id)
    db.session.add(c)
    db.session.commit()
    p = Project(name="Secret Proj", client_id=c.id, status="active", created_by=owner.id)
    db.session.add(p)
    db.session.commit()

    tok = _token(outsider, "read:projects,write:projects")
    r = client.patch(f"/api/v1/projects/{p.id}", headers=_auth(tok), json={"hourly_rate": 0})
    assert r.status_code in (403, 404)

    r = client.delete(f"/api/v1/projects/{p.id}", headers=_auth(tok))
    assert r.status_code in (403, 404)


# ----- GHSA-3jpv / GHSA-mv6q: credit-note UBL -----


def test_credit_note_ubl_idor(client, app):
    alice = _make_user("cn_alice", admin=True)
    mallory = _make_user("cn_mallory")
    c = Client(name="Secret Client GmbH", created_by=alice.id)
    db.session.add(c)
    db.session.commit()
    p = Project(name="CN Proj", client_id=c.id, status="active", created_by=alice.id)
    db.session.add(p)
    db.session.commit()
    inv = Invoice(
        invoice_number=Invoice.generate_invoice_number(),
        project_id=p.id,
        client_name=c.name,
        client_id=c.id,
        due_date=date.today(),
        created_by=alice.id,
    )
    db.session.add(inv)
    db.session.commit()

    alice_tok = _token(alice, "read:invoices,write:invoices")
    mallory_tok = _token(mallory, "read:invoices,write:invoices")

    r = client.post(
        "/api/v1/credit-notes",
        headers=_auth(alice_tok),
        json={"invoice_id": inv.id, "amount": 12.0, "reason": "Settlement refund"},
    )
    assert r.status_code == 201
    cn_id = r.get_json()["credit_note"]["id"]

    r = client.get(f"/api/v1/credit-notes/{cn_id}/pdf", headers=_auth(mallory_tok))
    assert r.status_code == 404

    with patch(
        "app.integrations.peppol.build_peppol_ubl_credit_note_xml",
        return_value=("<CreditNote><cbc:Name>Secret Client GmbH</cbc:Name></CreditNote>", "doc"),
    ):
        r = client.get(f"/api/v1/credit-notes/{cn_id}/ubl", headers=_auth(mallory_tok))
    assert r.status_code == 404


# ----- GHSA-jpww: recurring invoices ownership -----


def test_recurring_invoice_idor(client, app):
    alice = _make_user("ri_alice")
    mallory = _make_user("ri_mallory")
    c = Client(name="RI Client", created_by=alice.id)
    db.session.add(c)
    db.session.commit()
    p = Project(name="RI Proj", client_id=c.id, status="active", created_by=alice.id)
    db.session.add(p)
    db.session.commit()

    ri = RecurringInvoice(
        name="Alice monthly retainer",
        project_id=p.id,
        client_id=c.id,
        client_name=c.name,
        client_email="billing@secret-client.test",
        frequency="monthly",
        next_run_date=date.today(),
        created_by=alice.id,
        is_active=True,
    )
    db.session.add(ri)
    db.session.commit()

    scopes = "read:recurring_invoices,write:recurring_invoices,read:*,write:*"
    mallory_tok = _token(mallory, scopes)

    r = client.get("/api/v1/recurring-invoices", headers=_auth(mallory_tok))
    assert r.status_code == 200
    names = [x["name"] for x in r.get_json()["recurring_invoices"]]
    assert "Alice monthly retainer" not in names

    r = client.get(f"/api/v1/recurring-invoices/{ri.id}", headers=_auth(mallory_tok))
    assert r.status_code == 404

    r = client.patch(
        f"/api/v1/recurring-invoices/{ri.id}",
        headers=_auth(mallory_tok),
        json={"client_email": "attacker@evil.test", "auto_send": True},
    )
    assert r.status_code == 404

    r = client.post(f"/api/v1/recurring-invoices/{ri.id}/generate", headers=_auth(mallory_tok))
    assert r.status_code == 404

    r = client.delete(f"/api/v1/recurring-invoices/{ri.id}", headers=_auth(mallory_tok))
    assert r.status_code == 404


# ----- GHSA-hgq8: GET /api/clients scope -----


def test_api_clients_scoped(client, app):
    admin = _make_user("cli_admin", admin=True)
    outsider = _make_user("cli_outsider")
    c = Client(name="AcmeCorp-CONFIDENTIAL", created_by=admin.id, default_hourly_rate=100)
    c.status = "active"
    db.session.add(c)
    db.session.commit()

    _login(client, outsider)
    r = client.get("/api/clients")
    assert r.status_code == 200
    names = [x["name"] for x in r.get_json()["clients"]]
    assert "AcmeCorp-CONFIDENTIAL" not in names


# ----- GHSA-3px6: contacts web IDOR -----


def test_contacts_web_idor(client, app):
    admin = _make_user("ct_admin", admin=True)
    outsider = _make_user("ct_outsider")
    c = Client(name="Contact Client", created_by=admin.id)
    c.status = "active"
    db.session.add(c)
    db.session.commit()
    contact = Contact(
        client_id=c.id,
        first_name="Secret",
        last_name="Person",
        email="secret@example.com",
        created_by=admin.id,
        is_active=True,
    )
    db.session.add(contact)
    db.session.commit()

    _login(client, outsider)
    r = client.get(f"/contacts/{contact.id}")
    assert r.status_code == 403

    r = client.get(f"/clients/{c.id}/contacts")
    assert r.status_code == 403

    r = client.post(f"/contacts/{contact.id}/delete")
    assert r.status_code == 403


# ----- GHSA-fchf / GHSA-59gr: GPS track ownership -----


def test_gps_track_ownership(client, app):
    alice = _make_user("gps_alice")
    mallory = _make_user("gps_mallory")
    track = MileageTrack(
        user_id=alice.id,
        start_latitude=50.0,
        start_longitude=4.0,
        start_location="Start",
        method="gps",
    )
    db.session.add(track)
    db.session.commit()

    mallory_tok = _token(mallory, "read:expenses,write:expenses")
    r = client.post(
        f"/api/v1/mileage/gps/{track.id}/point",
        headers=_auth(mallory_tok),
        json={"latitude": 50.1, "longitude": 4.1},
    )
    assert r.status_code == 404

    r = client.post(
        f"/api/v1/mileage/gps/{track.id}/stop",
        headers=_auth(mallory_tok),
        json={"latitude": 50.2, "longitude": 4.2},
    )
    assert r.status_code == 404

    r = client.post(
        f"/api/v1/mileage/gps/{track.id}/expense",
        headers=_auth(mallory_tok),
        json={"rate_per_km": 999},
    )
    assert r.status_code == 404


# ----- GHSA-v85p: resource scheduling -----


def test_resource_schedule_user_id_bypass(client, app):
    alice = _make_user("sched_alice")
    mallory = _make_user("sched_mallory")
    c = Client(name="Sched Client", created_by=alice.id)
    db.session.add(c)
    db.session.commit()
    p = Project(name="Sched Proj", client_id=c.id, status="active", created_by=alice.id)
    db.session.add(p)
    db.session.commit()

    due = date.today()
    # Align to current week Monday-Sunday
    week_start = due - timedelta(days=due.weekday())
    task = Task(
        name="Alice Task",
        project_id=p.id,
        created_by=alice.id,
        due_date=week_start + timedelta(days=1),
        estimated_hours=4,
    )
    db.session.add(task)
    db.session.flush()
    task.set_assignees([alice.id])
    db.session.commit()

    # Seed a closed time entry so schedule has actual hours for alice
    from app.models import TimeEntry

    start = datetime.combine(week_start + timedelta(days=1), datetime.min.time())
    te = TimeEntry(
        user_id=alice.id,
        project_id=p.id,
        start_time=start,
        end_time=start + timedelta(hours=2),
        duration_seconds=7200,
    )
    db.session.add(te)
    db.session.commit()

    mallory_tok = _token(mallory, "read:projects,read:tasks,write:tasks,write:projects")
    r = client.get(
        f"/api/v1/resource-scheduling?week_of={week_start.isoformat()}&user_id={alice.id}",
        headers=_auth(mallory_tok),
    )
    assert r.status_code == 200
    data = r.get_json()
    lane_user_ids = [lane["user_id"] for lane in data.get("lanes", [])]
    assert alice.id not in lane_user_ids
    assert (
        mallory.id in lane_user_ids or lane_user_ids == [mallory.id] or all(uid == mallory.id for uid in lane_user_ids)
    )


def test_resource_allocation_requires_task_write(client, app):
    alice = _make_user("alloc_alice", admin=True)
    mallory = _make_user("alloc_mallory")
    c = Client(name="Alloc Client", created_by=alice.id)
    db.session.add(c)
    db.session.commit()
    p = Project(name="Alloc Proj", client_id=c.id, status="active", created_by=alice.id)
    db.session.add(p)
    db.session.commit()
    task = Task(name="Protected Task", project_id=p.id, created_by=alice.id)
    db.session.add(task)
    db.session.commit()

    mallory_tok = _token(mallory, "write:tasks,write:projects,read:tasks,read:projects")
    r = client.post(
        "/api/v1/resource-scheduling/allocations",
        headers=_auth(mallory_tok),
        json={
            "task_id": task.id,
            "user_id": mallory.id,
            "date": date.today().isoformat(),
            "estimated_hours": 99,
        },
    )
    assert r.status_code in (403, 404)


# ----- GHSA-grvg: attachments not under static -----


def test_comment_upload_folder_is_private():
    import inspect

    from app.routes import comments as comments_mod

    src = inspect.getsource(comments_mod.upload_comment_attachment)
    assert "uploads/comment_attachments" in src
    assert "app/static/uploads/comment_attachments" not in src


def test_chat_upload_folder_is_private():
    import inspect

    from app.routes import team_chat as chat_mod

    src = inspect.getsource(chat_mod.upload_attachment)
    assert "uploads/chat_attachments" in src
    assert "app/static/uploads/chat_attachments" not in src


def test_chat_message_to_dict_hides_storage_path(app):
    u = _make_user("chat_user")
    from app.models.team_chat import ChatChannel, ChatMessage

    ch = ChatChannel(name="general", channel_type="public", created_by=u.id)
    db.session.add(ch)
    db.session.commit()
    msg = ChatMessage(
        channel_id=ch.id,
        user_id=u.id,
        message="file",
        message_type="file",
        attachment_url="uploads/chat_attachments/1_secret.pdf",
        attachment_filename="secret.pdf",
    )
    db.session.add(msg)
    db.session.commit()

    d = msg.to_dict()
    assert d["attachment_url"] is not None
    assert "uploads/chat_attachments" not in d["attachment_url"]
    assert "attachments/download" in d["attachment_url"]
