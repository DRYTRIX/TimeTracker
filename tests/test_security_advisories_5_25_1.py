"""Regression tests for TimeTracker 5.25.1 security advisory remediations."""

from __future__ import annotations

import os
import tempfile
import uuid
from datetime import date, datetime, timedelta
from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import patch

import pytest

pytestmark = [pytest.mark.security, pytest.mark.integration]

from app import create_app, db
from app.models import (
    ApiToken,
    Client,
    Comment,
    Contact,
    Deal,
    Invoice,
    Project,
    Quote,
    Settings,
    Task,
    TimeEntry,
    User,
)
from app.models.invoice_sdi import InvoiceSdiTransmission
from app.models.workflow import WorkflowRule
from app.services.workflow_engine import WorkflowEngine
from app.utils.spreadsheet_safe import csv_writer, sanitize_spreadsheet_value, sanitize_workbook


def _enable_modules(*module_ids):
    settings = Settings.get_settings()
    disabled = list(settings.disabled_module_ids or [])
    settings.disabled_module_ids = [m for m in disabled if m not in module_ids]
    db.session.add(settings)
    db.session.commit()


@pytest.fixture
def app():
    unique_db_path = os.path.join(tempfile.gettempdir(), f"test_sec_5251_{uuid.uuid4().hex}.sqlite")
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
        from app.utils.permissions_seed import seed_permissions, seed_roles

        seed_permissions()
        seed_roles()
        yield app
        db.session.remove()
        db.drop_all()
        db.engine.dispose()
    try:
        os.remove(unique_db_path)
    except OSError:
        pass


@pytest.fixture
def client(app):
    return app.test_client()


def _make_user(username, *, role="user", admin=False):
    u = User(username=username, email=f"{username}@example.com", role="admin" if admin else role)
    u.is_active = True
    u.set_password("password123")
    db.session.add(u)
    db.session.flush()
    from app.models import Role

    role_obj = Role.query.filter_by(name="admin" if admin else role).first()
    if role_obj:
        u.roles.append(role_obj)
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


def _project_bundle(owner, name="Secret"):
    c = Client(name=f"{name} Client", created_by=owner.id)
    db.session.add(c)
    db.session.commit()
    p = Project(name=f"{name} Proj", client_id=c.id, status="active", created_by=owner.id)
    db.session.add(p)
    db.session.commit()
    return c, p


def test_sdi_send_idor_and_resend_guard(client, app):
    _enable_modules("invoices")
    owner = _make_user("sdi_owner", admin=True)
    outsider = _make_user("sdi_outsider")
    c, p = _project_bundle(owner, "SDI")
    inv = Invoice(
        invoice_number=Invoice.generate_invoice_number(),
        project_id=p.id,
        client_name=c.name,
        client_id=c.id,
        due_date=date.today(),
        created_by=owner.id,
        status="sent",
    )
    db.session.add(inv)
    db.session.commit()
    tx = InvoiceSdiTransmission(invoice_id=inv.id, status="sent")
    db.session.add(tx)
    db.session.commit()

    outsider_tok = _token(outsider, "write:invoices")
    r = client.post(f"/api/v1/invoices/{inv.id}/send-sdi", headers=_auth(outsider_tok), json={})
    assert r.status_code in (403, 404)

    owner_tok = _token(owner, "write:invoices")
    r = client.post(f"/api/v1/invoices/{inv.id}/send-sdi", headers=_auth(owner_tok), json={})
    assert r.status_code == 409
    assert r.get_json().get("error_code") == "sdi_already_sent"


def test_inventory_api_requires_role_and_inventory_scope(client, app):
    _enable_modules("inventory")
    viewer = _make_user("inv_viewer")
    tok = _token(viewer, "read:projects,write:projects")
    r = client.get("/api/v1/inventory/items", headers=_auth(tok))
    assert r.status_code == 403

    write_tok = _token(viewer, "read:inventory,write:inventory")
    r = client.post(
        "/api/v1/inventory/items",
        headers=_auth(write_tok),
        json={"sku": "VIEW-1", "name": "Viewer Item"},
    )
    assert r.status_code == 403


def test_workflow_cannot_update_foreign_project(app):
    attacker = _make_user("wf_attacker")
    victim = _make_user("wf_victim", admin=True)
    _c, project = _project_bundle(victim, "WF")
    original = project.name
    rule = WorkflowRule(
        name="Steal project",
        trigger_type="manual",
        actions=[{"type": "update_project", "project_id": project.id, "updates": {"name": "Hacked", "created_by": attacker.id}}],
        user_id=attacker.id,
        created_by=attacker.id,
        enabled=True,
    )
    db.session.add(rule)
    db.session.commit()
    result = WorkflowEngine.execute_rule(rule, {"type": "manual", "data": {"project_id": project.id}})
    db.session.refresh(project)
    assert project.name == original
    assert project.created_by == victim.id
    assert result.get("success") is False


def test_time_entry_reassignment_requires_project_scope(client, app):
    owner = _make_user("te_owner", admin=True)
    outsider = _make_user("te_outsider")
    _c, secret = _project_bundle(owner, "TESecret")
    own_client, own_project = _project_bundle(outsider, "TEOwn")
    entry = TimeEntry(
        user_id=outsider.id,
        project_id=own_project.id,
        client_id=own_client.id,
        start_time=datetime.utcnow() - timedelta(hours=1),
        end_time=datetime.utcnow(),
        duration_seconds=3600,
        source="manual",
    )
    db.session.add(entry)
    db.session.commit()

    tok = _token(outsider, "write:time_entries,read:time_entries")
    r = client.patch(
        f"/api/v1/time-entries/{entry.id}",
        headers=_auth(tok),
        json={"project_id": secret.id},
    )
    assert r.status_code in (400, 403, 404)
    db.session.refresh(entry)
    assert entry.project_id == own_project.id


def test_invoice_from_time_entries_idor(client, app):
    _enable_modules("invoices")
    owner = _make_user("fte_owner", admin=True)
    outsider = _make_user("fte_outsider")
    c, p = _project_bundle(owner, "FTE")
    entry = TimeEntry(
        user_id=owner.id,
        project_id=p.id,
        client_id=c.id,
        start_time=datetime.utcnow() - timedelta(hours=2),
        end_time=datetime.utcnow() - timedelta(hours=1),
        duration_seconds=3600,
        billable=True,
        source="manual",
    )
    db.session.add(entry)
    db.session.commit()
    tok = _token(outsider, "write:invoices")
    r = client.post(
        "/api/v1/invoices/from-time-entries",
        headers=_auth(tok),
        json={"project_id": p.id, "time_entry_ids": [entry.id]},
    )
    assert r.status_code in (403, 404)
    assert Invoice.query.filter_by(project_id=p.id).first() is None


def test_deal_contacts_require_ownership_and_client_scope(client, app):
    _enable_modules("deals")
    owner = _make_user("deal_owner", admin=True)
    outsider = _make_user("deal_outsider")
    c, _p = _project_bundle(owner, "Deal")
    contact = Contact(
        client_id=c.id, first_name="Secret", last_name="Contact", email="secret@example.com", created_by=owner.id
    )
    deal = Deal(name="Owner Deal", client_id=c.id, owner_id=owner.id, created_by=owner.id, stage="prospecting")
    db.session.add_all([contact, deal])
    db.session.commit()

    _login(client, outsider)
    r = client.get(f"/api/deals/{deal.id}/contacts")
    assert r.status_code in (302, 403, 404)
    assert b"secret@example.com" not in r.data


def test_peppol_inbox_requires_manage_invoices(client, app):
    _enable_modules("invoices")
    settings = Settings.get_settings()
    settings.peppol_inbox_enabled = True
    db.session.commit()
    outsider = _make_user("pep_outsider")
    _login(client, outsider)
    r = client.get("/invoices/peppol-inbox", follow_redirects=False)
    assert r.status_code in (302, 403)


def test_api_comments_are_project_scoped(client, app):
    owner = _make_user("api_cmt_owner", admin=True)
    outsider = _make_user("api_cmt_outsider")
    _c, p = _project_bundle(owner, "ApiCmt")
    comment = Comment(content="hidden", user_id=owner.id, project_id=p.id, is_internal=True)
    db.session.add(comment)
    db.session.commit()
    tok = _token(outsider, "read:comments")
    r = client.get(f"/api/v1/comments?project_id={p.id}", headers=_auth(tok))
    assert r.status_code == 403


def test_report_builder_and_invoice_pay_are_scoped(client, app):
    _enable_modules("custom_reports", "payment_gateways", "invoices")
    owner = _make_user("scope_owner", admin=True)
    outsider = _make_user("scope_outsider")
    c, p = _project_bundle(owner, "Scope")
    inv = Invoice(
        invoice_number=Invoice.generate_invoice_number(),
        project_id=p.id,
        client_name=c.name,
        client_id=c.id,
        due_date=date.today(),
        created_by=owner.id,
    )
    db.session.add(inv)
    db.session.commit()

    _login(client, outsider)
    r = client.post(
        "/reports/builder/preview",
        json={"config": {"data_source": "projects", "filters": {}}},
    )
    assert r.status_code == 200
    payload = r.get_json() or {}
    rows = ((payload.get("data") or {}).get("data")) or []
    names = {row.get("name") for row in rows}
    assert p.name not in names

    r = client.get(f"/invoices/{inv.id}/pay", follow_redirects=False)
    assert r.status_code in (302, 403)


def test_quote_comments_fail_closed_without_project(client, app):
    owner = _make_user("qc_owner")
    outsider = _make_user("qc_outsider")
    c = Client(name="Quote Comment Client", created_by=owner.id)
    db.session.add(c)
    db.session.commit()
    quote = Quote(
        quote_number=Quote.generate_quote_number(),
        client_id=c.id,
        title="Unprojected Quote",
        created_by=owner.id,
        status="draft",
    )
    db.session.add(quote)
    db.session.commit()

    _login(client, outsider)
    r = client.get(f"/api/comments?quote_id={quote.id}")
    assert r.status_code == 403
    r = client.post("/comments/create", data={"quote_id": quote.id, "content": "nope"}, follow_redirects=False)
    assert Comment.query.filter_by(quote_id=quote.id, content="nope").first() is None


def test_api_create_project_and_client_require_permission(client, app):
    outsider = _make_user("create_outsider")
    tok = _token(outsider, "write:projects,write:clients")
    r = client.post("/api/v1/projects", headers=_auth(tok), json={"name": "Nope Project"})
    assert r.status_code == 403
    r = client.post("/api/v1/clients", headers=_auth(tok), json={"name": "Nope Client"})
    assert r.status_code == 403


def test_invoice_approval_and_unbilled_require_owner_or_permission(client, app):
    _enable_modules("invoice_approvals", "invoices", "clients")
    owner = _make_user("appr_owner", admin=True)
    outsider = _make_user("appr_outsider")
    c, p = _project_bundle(owner, "Appr")
    inv = Invoice(
        invoice_number=Invoice.generate_invoice_number(),
        project_id=p.id,
        client_name=c.name,
        client_id=c.id,
        due_date=date.today(),
        created_by=owner.id,
    )
    db.session.add(inv)
    db.session.commit()

    _login(client, outsider)
    r = client.get(f"/invoices/{inv.id}/request-approval", follow_redirects=False)
    assert r.status_code in (302, 403)

    tok = _token(outsider, "write:invoices")
    r = client.post(f"/api/v1/clients/{c.id}/invoice-unbilled", headers=_auth(tok), json={})
    assert r.status_code == 403


def test_kanban_columns_require_project_access(client, app):
    _enable_modules("kanban")
    owner = _make_user("kb_owner", admin=True)
    outsider = _make_user("kb_outsider")
    _c, p = _project_bundle(owner, "Kanban")
    _login(client, outsider)
    r = client.get(f"/kanban/columns?project_id={p.id}", follow_redirects=False)
    assert r.status_code in (302, 403)


def test_spreadsheet_formula_injection_is_neutralized():
    assert sanitize_spreadsheet_value("=CMD()") == "'=CMD()"
    assert sanitize_spreadsheet_value("+1234") == "'+1234"
    assert sanitize_spreadsheet_value("-2+3") == "'-2+3"
    assert sanitize_spreadsheet_value("@SUM(A1)") == "'@SUM(A1)"
    assert sanitize_spreadsheet_value(12.5) == 12.5

    buf = StringIO()
    writer = csv_writer(buf)
    writer.writerow(["=1+1", "ok", 3])
    exported = buf.getvalue()
    assert "'=1+1" in exported
    assert exported.lstrip('"').startswith("=") is False

    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws["A1"] = "=2+2"
    ws["A2"] = 9
    sanitize_workbook(wb)
    assert ws["A1"].value == "'=2+2"
    assert ws["A1"].data_type == "s"
    assert ws["A2"].value == 9
    out = BytesIO()
    wb.save(out)


def test_xss_templates_keep_untrusted_values_as_text():
    root = Path(__file__).resolve().parents[1]
    quote_scripts = (root / "app/templates/quotes/_edit_quote_form_scripts.html").read_text(encoding="utf-8")
    assert "tojson" in quote_scripts
    assert "|safe" not in quote_scripts
    gantt = (root / "app/templates/gantt/view.html").read_text(encoding="utf-8")
    assert "textContent" in gantt
    assert "escapeHtml" in gantt
    chips = (root / "app/static/enhanced-ui.js").read_text(encoding="utf-8")
    assert "textContent" in chips
    helper = (root / "app/static/js/escape-html.js").read_text(encoding="utf-8")
    assert "escapeHtml" in helper
