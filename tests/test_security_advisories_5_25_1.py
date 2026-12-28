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
        actions=[
            {
                "type": "update_project",
                "project_id": project.id,
                "updates": {"name": "Hacked", "created_by": attacker.id},
            }
        ],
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
    assert sanitize_spreadsheet_value("+1234+cmd|' /C calc'!A0").startswith("'+")
    assert sanitize_spreadsheet_value("-2+3") == "'-2+3"
    assert sanitize_spreadsheet_value("\n=1+1").startswith("'")
    # Amounts exported as text stay numbers.
    assert sanitize_spreadsheet_value("-12.50") == "-12.50"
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
    assert ws["A1"].data_type == "s"
    assert ws["A2"].value == 9
    out = BytesIO()
    wb.save(out)
    out.seek(0)
    from openpyxl import load_workbook

    cell = load_workbook(out).active["A1"]
    assert (cell.value, cell.data_type, cell.quotePrefix) == ("=2+2", "s", True)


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


def _saved_view(owner, scope="private"):
    from app.models import SavedReportView

    view = SavedReportView(
        name="Report", owner_id=owner.id, scope=scope, config_json='{"data_source": "time_entries", "filters": {}}'
    )
    db.session.add(view)
    db.session.commit()
    return view


def test_kiosk_login_does_not_skip_two_factor(client, app):
    settings = Settings.get_settings()
    settings.kiosk_mode_enabled = True
    db.session.add(settings)
    db.session.commit()
    _enable_modules("kiosk")
    user = _make_user("kiosk_2fa")
    user.two_factor_enabled = True
    db.session.commit()

    resp = client.post("/kiosk/login", data={"username": "kiosk_2fa", "password": "password123"})
    assert resp.status_code == 302
    assert "/login/2fa" in resp.headers["Location"]
    with client.session_transaction() as sess:
        assert "_user_id" not in sess
        assert sess["pre_2fa_user_id"] == user.id
        assert sess["pre_2fa_remember"] is False


def test_schedule_cannot_use_another_users_private_view(app):
    from app.services.scheduled_report_service import ScheduledReportService

    owner, other = _make_user("view_owner"), _make_user("view_other")
    view = _saved_view(owner)
    service = ScheduledReportService()
    args = dict(saved_view_id=view.id, recipients="x@example.com", cadence="daily")

    assert not service.create_schedule(created_by=other.id, **args)["success"]
    assert service.create_schedule(created_by=owner.id, **args)["success"]
    assert not service.create_schedule(created_by=owner.id, **{**args, "cadence": "hourly"})["success"]


def test_scheduled_run_uses_the_creators_rights_and_rechecks_access(app):
    from app.models import ReportEmailSchedule
    from app.services.scheduled_report_service import ScheduledReportService

    owner, other = _make_user("run_owner", admin=True), _make_user("run_other")
    view = _saved_view(owner, scope="public")
    service = ScheduledReportService()
    created = service.create_schedule(
        saved_view_id=view.id, recipients="x@example.com", cadence="daily", created_by=other.id
    )
    assert created["success"]
    schedule = ReportEmailSchedule.query.filter_by(created_by=other.id).one()

    with patch("app.routes.custom_reports.generate_report_data", return_value={"data": []}) as generate, patch(
        "app.services.scheduled_report_service.send_email"
    ):
        service.generate_and_send_report(schedule.id)
        assert generate.call_args.args[1] == other.id

        view.scope = "private"
        db.session.commit()
        generate.reset_mock()
        assert not service.generate_and_send_report(schedule.id)["success"]
        generate.assert_not_called()
    assert schedule.active is False


@pytest.mark.parametrize("kind", ["expenses", "mileage", "per-diem"])
def test_owner_cannot_bulk_approve_own_records(client, app, kind):
    from app.models import Expense, Mileage, PerDiem

    _enable_modules("expenses", "mileage", "per_diem")
    user = _make_user("self_approver")
    today = date.today()
    if kind == "expenses":
        row = Expense(user_id=user.id, title="Taxi", category="travel", amount=10, expense_date=today)
        field = "expense_ids[]"
    elif kind == "mileage":
        row = Mileage(
            user_id=user.id,
            trip_date=today,
            purpose="Visit",
            start_location="A",
            end_location="B",
            distance_km=10,
            rate_per_km=1,
        )
        field = "mileage_ids[]"
    else:
        row = PerDiem(
            user_id=user.id,
            trip_purpose="Visit",
            start_date=today,
            end_date=today,
            country="DE",
            full_day_rate=28,
            half_day_rate=14,
        )
        field = "per_diem_ids[]"
    db.session.add(row)
    db.session.commit()
    _login(client, user)

    resp = client.post(f"/{kind}/bulk-status", data={field: [row.id], "status": "approved"})
    assert resp.status_code == 302
    db.session.refresh(row)
    assert row.status == "pending"


def test_api_owner_cannot_set_claim_status(client, app):
    from app.models import Mileage, PerDiem

    user = _make_user("api_self_approver")
    today = date.today()
    trip = Mileage(
        user_id=user.id,
        trip_date=today,
        purpose="Visit",
        start_location="A",
        end_location="B",
        distance_km=10,
        rate_per_km=1,
    )
    claim = PerDiem(
        user_id=user.id,
        trip_purpose="Visit",
        start_date=today,
        end_date=today,
        country="DE",
        full_day_rate=28,
        half_day_rate=14,
    )
    db.session.add_all([trip, claim])
    db.session.commit()
    headers = _auth(_token(user, "write:mileage,write:per_diem"))
    for url, row in ((f"/api/v1/mileage/{trip.id}", trip), (f"/api/v1/per-diems/{claim.id}", claim)):
        assert client.patch(url, headers=headers, json={"status": "approved"}).status_code == 403
        assert client.patch(url, headers=headers, json={"notes": "ok"}).status_code == 200
        db.session.refresh(row)
        assert row.status == "pending"


def test_chat_never_serves_svg_inline():
    from app.routes.team_chat import _safe_attachment_name, _safe_serve_mimetype

    assert _safe_attachment_name("x.svg", "uploads/chat_attachments/a.png") == "a.png"
    assert _safe_attachment_name("../../photo.png", "uploads/chat_attachments/a.png") == "photo.png"
    assert "svg" not in str(_safe_serve_mimetype("x.svg", "image/svg+xml"))


def test_comment_text_is_escaped(app):
    rendered = app.jinja_env.from_string("{{ c | nl2br }}").render(c="<img src=x onerror=alert(1)>\nnext")
    assert rendered == "&lt;img src=x onerror=alert(1)&gt;<br>next"


def test_portal_only_account_has_no_inventory_permission(app):
    from app.utils.api_permissions import api_user_has_permission

    user = _make_user("portal_only", role="manager")
    assert api_user_has_permission(user, "view_inventory")
    user.portal_only = True
    db.session.commit()
    assert not api_user_has_permission(user, "view_inventory")


@pytest.mark.parametrize(
    "url", ["/expenses/create", "/mileage/create", "/per-diem/create", "/tasks", "/timer/bulk", "/gantt", "/calendar"]
)
def test_form_lists_do_not_name_foreign_projects_or_clients(client, app, url):
    _enable_modules("expenses", "mileage", "per_diem", "gantt", "calendar")
    _project_bundle(_make_user("list_owner", admin=True), "Titan Hidden")
    _login(client, _make_user("list_reader"))
    page = client.get(url, follow_redirects=True)
    assert page.status_code == 200
    assert b"Titan Hidden" not in page.data


def test_edit_form_keeps_a_project_the_owner_may_no_longer_see(client, app):
    from app.models import Expense

    _enable_modules("expenses")
    user = _make_user("keeps_target")
    c, p = _project_bundle(_make_user("keeps_owner", admin=True), "Kept")
    row = Expense(user_id=user.id, title="Taxi", category="travel", amount=10, expense_date=date.today())
    row.project_id, row.client_id = p.id, c.id
    db.session.add(row)
    db.session.commit()
    _login(client, user)
    assert b"Kept Proj" in client.get(f"/expenses/{row.id}/edit").data


@pytest.fixture
def shared_project_payments(app):
    """One project with an admin's payment and the worker's own; three of the worker's entries on it."""
    from app.models import Payment

    _enable_modules("analytics", "reports", "payments")
    admin, worker = _make_user("pay_admin", admin=True), _make_user("pay_worker")
    customer = Client(name="Payment client")
    db.session.add(customer)
    db.session.flush()
    project = Project(name="Shared", client_id=customer.id)
    db.session.add(project)
    db.session.flush()
    today = datetime.now().date()
    for creator, amount, fee, method in ((admin, 1000, 30, "paypal"), (worker, 5000, 150, "cash")):
        invoice = Invoice(
            invoice_number=f"PAY-{creator.username}",
            project_id=project.id,
            client_name=customer.name,
            client_id=customer.id,
            due_date=today,
            created_by=creator.id,
        )
        db.session.add(invoice)
        db.session.flush()
        db.session.add(
            Payment(
                invoice_id=invoice.id,
                amount=amount,
                gateway_fee=fee,
                net_amount=amount - fee,
                payment_date=today,
                method=method,
                status="completed",
            )
        )
    start = datetime.now() - timedelta(days=1)
    for hours in range(3):
        db.session.add(
            TimeEntry(
                user_id=worker.id,
                project_id=project.id,
                start_time=start - timedelta(hours=hours + 1),
                end_time=start - timedelta(hours=hours),
                duration_seconds=3600,
            )
        )
    db.session.commit()
    return admin, worker


def test_reports_summary_counts_only_own_invoice_payments(shared_project_payments):
    from app.services import ReportingService

    admin, worker = shared_project_payments
    own = ReportingService().get_reports_summary(user_id=worker.id, is_admin=False)["summary"]
    assert (own["total_payments"], own["payment_count"], own["payment_fees"]) == (5000, 1, 150)
    everything = ReportingService().get_reports_summary(user_id=admin.id, is_admin=True)["summary"]
    assert (everything["total_payments"], everything["payment_count"]) == (6000, 2)


def test_payment_analytics_count_only_own_invoice_payments(client, shared_project_payments):
    _, worker = shared_project_payments
    _login(client, worker)

    def get(name):
        response = client.get(f"/api/analytics/{name}")
        assert response.status_code == 200, name
        return response.get_json()

    comparison = get("summary-with-comparison")
    assert (comparison["total_payments"], comparison["payment_count"]) == (5000, 1)
    assert sum(get("payments-over-time")["datasets"][0]["data"]) == 5000
    by_status = get("payments-by-status")
    assert (by_status["count_dataset"]["data"], by_status["amount_dataset"]["data"]) == ([1], [5000])
    by_method = get("payments-by-method")
    assert (by_method["labels"], by_method["datasets"][0]["data"]) == (["Cash"], [5000])
    summary = get("payment-summary")
    assert (summary["total_amount"], summary["payment_count"], summary["completed_amount"]) == (5000, 1, 5000)
    assert get("revenue-vs-payments")["actual_payments"] == 5000


def test_payment_method_filter_lists_only_own_methods(client, shared_project_payments):
    from flask import template_rendered

    _, worker = shared_project_payments
    _login(client, worker)
    seen = []

    def record(sender, template, context, **extra):
        if template.name == "payments/list.html":
            seen.append(context["payment_methods"])

    with template_rendered.connected_to(record, client.application):
        assert client.get("/payments").status_code == 200
    assert seen == [["cash"]]


def test_profitability_shows_non_admins_only_their_own_figures(client, shared_project_payments):
    from app.models import Expense, ProjectCost

    admin, worker = shared_project_payments
    project = Project.query.filter_by(name="Shared").one()
    other = Project(name="Admin only", client_id=project.client_id)
    db.session.add(other)
    db.session.flush()
    today = datetime.now().date()
    for project_id, user, amount in ((project.id, admin, 700), (project.id, worker, 20), (other.id, admin, 900)):
        db.session.add(
            Expense(
                user_id=user.id,
                title="Expense",
                category="travel",
                amount=amount,
                expense_date=today,
                project_id=project_id,
            )
        )
        db.session.add(
            ProjectCost(
                project_id=project_id,
                user_id=user.id,
                description="Cost",
                category="materials",
                amount=amount,
                cost_date=today,
            )
        )
    db.session.commit()

    _login(client, worker)
    rows = client.get("/api/analytics/profitability").get_json()["projects"]
    assert [row["project_id"] for row in rows] == [project.id]
    assert (rows[0]["revenue"], rows[0]["expenses"], rows[0]["project_costs"]) == (5000, 20, 20)


def test_overdue_banner_counts_only_invoices_the_user_can_open(client, app):
    from flask import template_rendered

    _enable_modules("invoices")
    admin, manager = _make_user("due_admin", admin=True), _make_user("due_manager", role="manager")
    customer = Client(name="Late client")
    db.session.add(customer)
    db.session.flush()
    project = Project(name="Late project", client_id=customer.id)
    db.session.add(project)
    db.session.flush()
    for creator, total in ((admin, 1000), (manager, 250)):
        invoice = Invoice(
            invoice_number=f"DUE-{creator.username}",
            project_id=project.id,
            client_name=customer.name,
            client_id=customer.id,
            due_date=date.today() - timedelta(days=10),
            created_by=creator.id,
            total_amount=total,
        )
        invoice.status = "sent"
        db.session.add(invoice)
    db.session.commit()

    _login(client, manager)
    seen = []

    def record(sender, template, context, **extra):
        if template.name == "main/dashboard.html":
            seen.append(context["overdue_invoices_summary"])

    with template_rendered.connected_to(record, client.application):
        assert client.get("/dashboard").status_code == 200
    assert seen[0]["count"] == 1
