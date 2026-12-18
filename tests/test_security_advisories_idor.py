"""Regression tests for open GHSA IDOR / authz advisories (2026-11)."""

from __future__ import annotations

import os
import tempfile
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest

pytestmark = [pytest.mark.api, pytest.mark.integration]

from app import create_app, db
from app.models import (
    ApiToken,
    Client,
    Comment,
    Contact,
    Deal,
    Invoice,
    Issue,
    Lead,
    Project,
    Quote,
    RateOverride,
    RecurringInvoice,
    Role,
    Settings,
    Task,
    User,
    UserClient,
)
from app.models.expense_gps import MileageTrack


def _enable_modules(*module_ids):
    settings = Settings.get_settings()
    disabled = list(settings.disabled_module_ids or [])
    settings.disabled_module_ids = [m for m in disabled if m not in module_ids]
    db.session.add(settings)
    db.session.commit()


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


# ----- GHSA-5p8w: SSO mixed-auth takeover + Host-header reset -----


def test_oidc_user_cannot_bootstrap_password_via_local_login(client, app):
    app.config["AUTH_METHOD"] = "both"
    sso = User(username="sso_victim", email="sso_victim@example.com", role="user")
    sso.is_active = True
    sso.auth_provider = "oidc"
    sso.password_hash = None
    db.session.add(sso)
    db.session.commit()

    r = client.post(
        "/login",
        data={"username": "sso_victim", "password": "AttackerSetPw1"},
        follow_redirects=True,
    )
    assert r.status_code == 200
    db.session.refresh(sso)
    assert not sso.has_password
    assert b"single sign-on" in r.data.lower() or b"sso" in r.data.lower()


def test_local_user_can_still_bootstrap_password_via_login(client, app):
    app.config["AUTH_METHOD"] = "both"
    local = User(username="local_bootstrap", email="local_bootstrap@example.com", role="user")
    local.is_active = True
    local.auth_provider = "local"
    local.password_hash = None
    db.session.add(local)
    db.session.commit()

    r = client.post(
        "/login",
        data={"username": "local_bootstrap", "password": "NewLocalPw1"},
        follow_redirects=True,
    )
    assert r.status_code == 200
    db.session.refresh(local)
    assert local.has_password
    assert local.check_password("NewLocalPw1")


def test_password_reset_skips_when_only_detected_base_url(client, app):
    app.config["AUTH_METHOD"] = "local"
    app.config["APP_BASE_URL"] = ""
    app.config["SERVER_NAME"] = None
    app.config["PREFERRED_URL_SCHEME"] = "http"
    app.config["APP_BASE_URL_DETECTED"] = "https://attacker.example/"

    victim = _make_user("reset_victim")
    with patch("app.utils.email.send_email") as mock_send:
        r = client.post(
            "/forgot-password",
            data={"identifier": victim.username},
            headers={"Host": "attacker.example"},
            follow_redirects=True,
        )
        assert r.status_code == 200
        mock_send.assert_not_called()


def test_password_reset_uses_configured_app_base_url(client, app):
    app.config["AUTH_METHOD"] = "local"
    app.config["APP_BASE_URL"] = "https://time.example.com"
    app.config["APP_BASE_URL_DETECTED"] = "https://attacker.example/"
    app.config["SERVER_NAME"] = None

    victim = _make_user("reset_ok")
    with patch("app.utils.email.send_email") as mock_send:
        mock_send.return_value = True
        r = client.post(
            "/forgot-password",
            data={"identifier": victim.username},
            headers={"Host": "attacker.example"},
            follow_redirects=True,
        )
        assert r.status_code == 200
        assert mock_send.called
        kwargs = mock_send.call_args.kwargs
        text = kwargs.get("text_body") or (mock_send.call_args.args[2] if len(mock_send.call_args.args) > 2 else "")
        assert "https://time.example.com" in text
        assert "attacker.example" not in text


# ----- GHSA-pg6g: client notes access control -----


def test_legacy_client_notes_api_requires_client_access(client, app):
    from app.models import ClientNote

    admin = _make_user("notes_admin", admin=True)
    outsider = _make_user("notes_outsider")
    c = Client(name="Secret Notes Client", created_by=admin.id)
    c.status = "active"
    db.session.add(c)
    db.session.commit()
    note = ClientNote(content="secret payment terms", user_id=admin.id, client_id=c.id, is_important=True)
    db.session.add(note)
    db.session.commit()

    _login(client, outsider)
    r = client.get(f"/api/clients/{c.id}/notes")
    assert r.status_code == 403

    r = client.get(f"/api/client-notes/{note.id}")
    assert r.status_code == 403

    r = client.get("/api/client-notes/important")
    assert r.status_code == 200
    ids = [n["id"] for n in r.get_json().get("notes", [])]
    assert note.id not in ids


# ----- GHSA-33g5 / GHSA-pcfj / GHSA-968v: project sub-pages + recurring costs + time entries -----


def test_project_subpages_require_access(client, app):
    owner = _make_user("subpage_owner", admin=True)
    outsider = _make_user("subpage_outsider")
    c = Client(name="Subpage Client", created_by=owner.id)
    db.session.add(c)
    db.session.commit()
    p = Project(name="Secret Subpage Proj", client_id=c.id, status="active", created_by=owner.id)
    db.session.add(p)
    db.session.commit()

    _login(client, outsider)
    for path in (
        f"/projects/{p.id}/dashboard",
        f"/projects/{p.id}/costs",
        f"/projects/{p.id}/time-entries-overview",
    ):
        r = client.get(path)
        assert r.status_code == 403, path


def test_recurring_costs_api_requires_project_access(client, app):
    owner = _make_user("rc_owner", admin=True)
    outsider = _make_user("rc_outsider")
    c = Client(name="RC Client", created_by=owner.id)
    db.session.add(c)
    db.session.commit()
    p = Project(name="RC Proj", client_id=c.id, status="active", created_by=owner.id)
    db.session.add(p)
    db.session.commit()

    tok = _token(outsider, "read:projects,write:projects")
    r = client.get(f"/api/v1/projects/{p.id}/recurring-costs", headers=_auth(tok))
    assert r.status_code in (403, 404)

    r = client.post(
        f"/api/v1/projects/{p.id}/recurring-costs",
        headers=_auth(tok),
        json={
            "description": "pwn",
            "amount": 100,
            "frequency": "monthly",
            "next_run_date": "2027-01-01",
            "category": "other",
        },
    )
    assert r.status_code in (403, 404)


def test_time_entry_create_requires_project_access(client, app):
    owner = _make_user("te_owner", admin=True)
    outsider = _make_user("te_outsider")
    c = Client(name="TE Client", created_by=owner.id)
    db.session.add(c)
    db.session.commit()
    p = Project(name="TE Proj", client_id=c.id, status="active", created_by=owner.id)
    db.session.add(p)
    db.session.commit()

    tok = _token(outsider, "read:time_entries,write:time_entries")
    r = client.post(
        "/api/v1/time-entries",
        headers=_auth(tok),
        json={
            "project_id": p.id,
            "start_time": "2026-12-02T09:00:00",
            "end_time": "2026-12-02T10:00:00",
            "notes": "x",
            "billable": True,
        },
    )
    assert r.status_code in (403, 404)


# ----- Open advisories (2026-12 triage) -----


def _make_subcontractor(username, client_id):
    role = Role.query.filter_by(name="subcontractor").first()
    if not role:
        role = Role(name="subcontractor", description="Restricted to assigned clients")
        db.session.add(role)
        db.session.flush()
    u = User(username=username, email=f"{username}@example.com", role="user")
    u.is_active = True
    u.set_password("password123")
    db.session.add(u)
    db.session.flush()
    u.roles.append(role)
    db.session.add(UserClient(user_id=u.id, client_id=client_id))
    db.session.commit()
    db.session.refresh(u)
    _ = list(u.roles)
    _ = list(u.assigned_clients.all())
    return u


def test_quote_invalidate_approval_on_edit(app):
    """GHSA-v994: material edits clear prior approval."""
    admin = _make_user("quote_admin", admin=True)
    c = Client(name="Quote Client", created_by=admin.id)
    db.session.add(c)
    db.session.commit()
    quote = Quote(
        quote_number=Quote.generate_quote_number(),
        client_id=c.id,
        title="Approved Quote",
        created_by=admin.id,
        requires_approval=True,
    )
    db.session.add(quote)
    db.session.commit()
    quote.request_approval()
    quote.approve(admin.id)
    db.session.commit()
    assert quote.approval_status == "approved"
    assert quote.approved_by == admin.id

    changed = quote.invalidate_approval()
    db.session.commit()
    assert changed is True
    assert quote.approval_status == "pending"
    assert quote.approved_by is None
    assert quote.approved_at is None
    assert quote.can_be_sent is False


def test_task_create_requires_project_scope(client, app):
    """GHSA-9fwx: web/session task create must respect project scope."""
    owner = _make_user("task_scope_owner", admin=True)
    outsider = _make_user("task_scope_outsider")
    c = Client(name="Task Scope Client", created_by=owner.id)
    db.session.add(c)
    db.session.commit()
    p = Project(name="Secret Task Proj", client_id=c.id, status="active", created_by=owner.id)
    db.session.add(p)
    db.session.commit()

    _login(client, outsider)
    r = client.post(
        "/tasks/create",
        data={"project_id": p.id, "name": "Unauthorized task", "priority": "medium"},
        follow_redirects=False,
    )
    assert r.status_code in (200, 302, 403)
    assert Task.query.filter_by(name="Unauthorized task", project_id=p.id).first() is None

    r = client.post(
        "/api/tasks/create",
        json={"project_id": p.id, "name": "Unauthorized inline"},
        headers={"X-Requested-With": "XMLHttpRequest"},
    )
    assert r.status_code == 403
    assert Task.query.filter_by(name="Unauthorized inline", project_id=p.id).first() is None


def test_issue_mutate_routes_require_access(client, app):
    """GHSA-w9rx: status/assign/priority require issue access."""
    _enable_modules("issues")
    owner = _make_user("issue_owner", admin=True)
    outsider = _make_user("issue_outsider")
    c = Client(name="Issue Client", created_by=owner.id)
    db.session.add(c)
    db.session.commit()
    p = Project(name="Issue Proj", client_id=c.id, status="active", created_by=owner.id)
    db.session.add(p)
    db.session.commit()
    issue = Issue(client_id=c.id, project_id=p.id, title="Secret Issue", created_by=owner.id)
    db.session.add(issue)
    db.session.commit()

    _login(client, outsider)
    for path, data in (
        (f"/issues/{issue.id}/status", {"status": "closed"}),
        (f"/issues/{issue.id}/assign", {"user_id": outsider.id}),
        (f"/issues/{issue.id}/priority", {"priority": "urgent"}),
    ):
        r = client.post(path, data=data, follow_redirects=False)
        assert r.status_code in (302, 403), path

    db.session.refresh(issue)
    assert issue.status == "open"
    assert issue.priority == "medium"
    assert issue.assigned_to is None


def test_comment_get_and_recent_respect_project_scope(client, app):
    """GHSA-m4ff / GHSA-cqv8: comment get/recent must not leak other projects."""
    owner = _make_user("cmt_owner", admin=True)
    outsider = _make_user("cmt_outsider")
    c = Client(name="Cmt Client", created_by=owner.id)
    db.session.add(c)
    db.session.commit()
    p = Project(name="Cmt Proj", client_id=c.id, status="active", created_by=owner.id)
    db.session.add(p)
    db.session.commit()
    comment = Comment(content="secret note", user_id=owner.id, project_id=p.id, is_internal=True)
    db.session.add(comment)
    db.session.commit()

    _login(client, outsider)
    r = client.get(f"/api/comments/{comment.id}")
    assert r.status_code == 403

    r = client.get("/api/comments/recent?limit=20")
    assert r.status_code == 200
    ids = [c["id"] for c in r.get_json().get("comments", [])]
    assert comment.id not in ids


def test_legacy_api_projects_respect_scope(client, app):
    """GHSA-9g88: GET /api/projects and project tasks respect scope."""
    owner = _make_user("leg_owner", admin=True)
    c_allowed = Client(name="Leg Allowed", created_by=owner.id)
    c_secret = Client(name="Leg Secret", created_by=owner.id)
    db.session.add_all([c_allowed, c_secret])
    db.session.commit()
    p_allowed = Project(name="Allowed Proj", client_id=c_allowed.id, status="active", created_by=owner.id)
    p_secret = Project(name="Secret Proj", client_id=c_secret.id, status="active", created_by=owner.id)
    db.session.add_all([p_allowed, p_secret])
    db.session.commit()
    task = Task(project_id=p_secret.id, name="Secret Task", created_by=owner.id, status="todo")
    db.session.add(task)
    db.session.commit()

    sub = _make_subcontractor("leg_sub", c_allowed.id)
    _login(client, sub)

    r = client.get("/api/projects")
    assert r.status_code == 200
    names = {p["name"] for p in r.get_json().get("projects", [])}
    assert "Allowed Proj" in names
    assert "Secret Proj" not in names

    r = client.get(f"/api/projects/{p_secret.id}/tasks")
    assert r.status_code == 403

    r = client.get(f"/api/tasks?project_id={p_secret.id}")
    assert r.status_code == 403


def test_crm_web_routes_enforce_ownership(client, app):
    """GHSA-mfr4: CRM web deals/leads are owner-scoped for non-admins."""
    _enable_modules("deals", "leads")
    alice = _make_user("crm_alice")
    bob = _make_user("crm_bob")
    deal = Deal(name="AliceOnlyDealXYZ", created_by=alice.id, owner_id=alice.id, stage="prospecting")
    lead = Lead(first_name="UniqueAlice", last_name="OnlyLeadXYZ", created_by=alice.id, owner_id=alice.id)
    db.session.add_all([deal, lead])
    db.session.commit()

    _login(client, bob)
    r = client.get(f"/deals/{deal.id}", follow_redirects=False)
    assert r.status_code in (302, 403)
    r = client.get("/deals")
    assert r.status_code == 200
    assert b"AliceOnlyDealXYZ" not in r.data

    r = client.get(f"/leads/{lead.id}", follow_redirects=False)
    assert r.status_code in (302, 403)
    r = client.get("/leads")
    assert r.status_code == 200
    assert b"UniqueAlice" not in r.data
    assert b"OnlyLeadXYZ" not in r.data


def test_rate_override_requires_edit_permission(client, app):
    """GHSA-x3wr: rate-override mutations need project edit permission."""
    owner = _make_user("rate_owner", admin=True)
    c = Client(name="Rate Scope Client", created_by=owner.id)
    db.session.add(c)
    db.session.commit()
    p = Project(name="Rate Scope Proj", client_id=c.id, status="active", created_by=owner.id, hourly_rate=Decimal("50"))
    db.session.add(p)
    db.session.commit()
    sub = _make_subcontractor("rate_sub", c.id)

    tok = _token(sub, "read:projects,write:projects")
    r = client.post(
        f"/api/v1/projects/{p.id}/rate-overrides",
        headers=_auth(tok),
        json={"hourly_rate": 999},
    )
    assert r.status_code in (403, 404)

    override = RateOverride(project_id=p.id, hourly_rate=Decimal("80"))
    db.session.add(override)
    db.session.commit()

    r = client.patch(
        f"/api/v1/rate-overrides/{override.id}",
        headers=_auth(tok),
        json={"hourly_rate": 1},
    )
    assert r.status_code in (403, 404)

    r = client.delete(f"/api/v1/rate-overrides/{override.id}", headers=_auth(tok))
    assert r.status_code in (403, 404)
    assert RateOverride.query.get(override.id) is not None
