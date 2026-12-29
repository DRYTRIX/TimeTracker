"""Regression tests for the advisories reported against 5.25.2."""

from __future__ import annotations

from io import BytesIO

import pytest
from flask import g
from test_security_advisories_5_25_1 import (  # noqa: F401
    _auth,
    _enable_modules,
    _login,
    _make_user,
    _project_bundle,
    _token,
    app,
    client,
)

from app import db, socketio
from app.models import Activity, Client, Contact, Deal, Integration, IntegrationCredential, Lead, Quote, User
from app.models.email_thread import EmailThread
from app.services.email_sync_service import EmailSyncService
from app.services.external_identity_service import provision_external_user
from app.services.team_chat_service import TeamChatService

pytestmark = [pytest.mark.security, pytest.mark.integration]


# --- global integrations -------------------------------------------------------------------------


@pytest.fixture
def datev(app, tmp_path):
    _enable_modules("integrations")
    integration = Integration(
        name="DATEV",
        provider="datev",
        is_global=True,
        is_active=True,
        config={"last_export_filename": "export.csv", "last_export_content": "SECRET-INVOICE"},
        last_error="connected as boss@company.test",
    )
    db.session.add(integration)
    db.session.commit()
    return integration


def test_users_cannot_use_a_global_integration(client, datev, monkeypatch):
    synced = []
    monkeypatch.setattr("app.integrations.datev.DatevConnector.sync_data", lambda self: synced.append(1) or {})
    monkeypatch.setattr("app.integrations.datev.DatevConnector.test_connection", lambda self: synced.append(1) or {})
    _login(client, _make_user("mallory", role="viewer"))

    for method, url in (
        ("post", f"/integrations/{datev.id}/sync"),
        ("post", f"/integrations/{datev.id}/test"),
        ("get", f"/integrations/{datev.id}/export/download"),
    ):
        response = getattr(client, method)(url)
        assert response.status_code == 302, url
        assert b"SECRET-INVOICE" not in response.data
    assert client.post("/integrations/datev/wizard/test-connection").status_code == 403
    assert synced == []

    page = client.get(f"/integrations/{datev.id}").get_data(as_text=True)
    assert "boss@company.test" not in page
    assert f"/integrations/{datev.id}/sync" not in page
    page = client.get("/integrations/datev/manage").get_data(as_text=True)
    assert "DATEV" in page
    assert "boss@company.test" not in page and "update_config" not in page
    assert f"/integrations/{datev.id}/sync" not in page


def test_admin_can_still_download_the_export(client, datev):
    _login(client, _make_user("boss", admin=True))
    assert client.get(f"/integrations/{datev.id}/export/download").data == b"SECRET-INVOICE"
    assert f"/integrations/{datev.id}/sync" in client.get(f"/integrations/{datev.id}").get_data(as_text=True)


@pytest.mark.parametrize("provider", ["quickbooks", "xero", "sage"])
def test_users_cannot_replace_the_company_account(client, app, provider):
    _enable_modules("integrations")
    integration = Integration(
        name=provider, provider=provider, is_global=True, is_active=True, config={"realm_id": "1111"}
    )
    db.session.add(integration)
    db.session.commit()
    _login(client, _make_user("mallory"))

    response = client.get(f"/integrations/{provider}/connect")
    assert response.status_code == 302 and response.location.endswith("/integrations")
    with client.session_transaction() as session:
        assert f"integration_oauth_state_{integration.id}" not in session
        session[f"integration_oauth_state_{integration.id}"] = "known"  # even with a valid state
    client.get(f"/integrations/{provider}/callback?code=x&state=known&realmId=9999")
    db.session.refresh(integration)
    assert integration.config["realm_id"] == "1111"
    assert IntegrationCredential.query.filter_by(integration_id=integration.id).count() == 0


# --- activity feed -------------------------------------------------------------------------------


def test_activity_feed_shows_users_only_their_own(client, app):
    _enable_modules("activity_feed")
    boss, mallory = _make_user("boss", admin=True), _make_user("mallory")
    for user, text in ((boss, "Takeover of Beta"), (mallory, "My own thing")):
        db.session.add(
            Activity(user_id=user.id, action="created", entity_type="project", entity_id=1, description=text)
        )
    db.session.commit()

    _login(client, mallory)
    for url in ("/activity", "/api/activity", f"/activity?user_id={boss.id}", f"/api/activity?user_id={boss.id}"):
        body = client.get(url).get_data(as_text=True)
        assert "Takeover of Beta" not in body, url
        assert "My own thing" in body, url


def test_admin_sees_all_activities(client, app):
    _enable_modules("activity_feed")
    boss, other = _make_user("boss", admin=True), _make_user("other")
    db.session.add(
        Activity(user_id=other.id, action="created", entity_type="project", entity_id=1, description="Theirs")
    )
    db.session.commit()
    _login(client, boss)
    assert "Theirs" in client.get("/api/activity").get_data(as_text=True)


def _socket(app, user):
    """Connect as *user*, or as a client portal login without one.

    One at a time: each new test client clears the rooms of the ones before.
    """
    from app.routes import api, team_chat_socket

    # The handlers are registered on import, so only the first app of the test run has them
    socketio.on_event("connect", api.api_legacy_module.handle_connect)
    socketio.on_event("chat_join", team_chat_socket.handle_chat_join)
    g.pop("_login_user", None)  # the app context of the fixture would keep the user of the last request
    http = app.test_client()
    if user:
        _login(http, user)
    else:
        with http.session_transaction() as session:
            session["client_portal_id"] = 1
    g.pop("_login_user", None)
    sock = socketio.test_client(app, flask_test_client=http)
    assert sock.is_connected()
    sock.get_received()
    return sock


def test_live_activities_reach_only_the_user_and_admins(app):
    boss, alice, mallory = _make_user("boss", admin=True), _make_user("alice"), _make_user("mallory")
    got = {}
    for listener in (boss, alice, mallory, None):
        sock = _socket(app, listener)
        for actor in (alice, boss):
            Activity.log(
                user_id=actor.id, action="created", entity_type="project", entity_id=1, description=actor.username
            )
        got[listener.username if listener else "portal"] = [
            e["args"][0]["activity"]["description"] for e in sock.get_received() if e["name"] == "activity_created"
        ]
    assert got == {"boss": ["alice", "boss"], "alice": ["alice"], "mallory": [], "portal": []}


# --- team chat -----------------------------------------------------------------------------------


def test_live_chat_checks_the_member_and_not_the_channel_number(app):
    chat = TeamChatService()
    bruno, mallory = _make_user("bruno"), _make_user("mallory")
    channels = []
    while len(channels) < max(bruno.id, mallory.id) + 1:
        channels.append(chat.create_channel(name=f"c{len(channels)}", created_by=mallory.id, channel_type="private"))
    private = chat.create_channel(name="private", created_by=bruno.id, channel_type="private")
    # A user with the number of the private channel, in the channel with mallory's number
    while db.session.query(db.func.max(User.id)).scalar() < private.id:
        _make_user(f"filler{User.query.count()}")
    own = next(c for c in channels if c.id == mallory.id)
    chat.add_members(mallory, own, [private.id])

    received = {}
    for user in (bruno, mallory):
        sock = _socket(app, user)
        sock.emit("chat_join", {"channel_id": private.id})
        sock.get_received()
        chat._emit_to_channel(private.id, "chat:message:new", {"text": "secret"})
        received[user.username] = [e["name"] for e in sock.get_received()].count("chat:message:new")
    assert received == {"bruno": 1, "mallory": 0}


# --- SSO -----------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "claim,role",
    [(False, "user"), ("false", "user"), (0, "user"), (True, "admin"), ("true", "admin"), (None, "admin")],
)
def test_unverified_address_never_gives_the_admin_role(app, monkeypatch, claim, role):
    monkeypatch.setattr(
        "app.services.external_identity_service.ConfigManager.get_setting",
        staticmethod(lambda key, default=None: True if key == "allow_self_register" else default),
    )

    def sign_in(email, verified):
        return provision_external_user(
            "oidc",
            "sub-1",
            "https://idp.test",
            email=email,
            username="mallory",
            admin_emails=["boss@company.test"],
            email_verified=verified,
        )

    assert sign_in("mallory@company.test", True).user.role == "user"
    assert sign_in("boss@company.test", claim).user.role == role


# --- client import -------------------------------------------------------------------------------


def _import(client, text):
    return client.post(
        "/api/import/csv/clients?skip_duplicates=false",
        data={"file": (BytesIO(text.encode()), "c.csv")},
        content_type="multipart/form-data",
    ).get_json()["summary"]


@pytest.mark.parametrize("role", ["user", "viewer"])
def test_client_import_follows_the_client_permissions(client, app, role):
    _enable_modules("import_export")
    boss = _make_user("boss", admin=True)
    acme, _project = _project_bundle(boss, "Acme")
    acme.email = "billing@acme.test"
    db.session.commit()
    _login(client, _make_user("mallory", role=role))

    summary = _import(client, f"name,email\n{acme.name},mallory@evil.test\nUnknown,mallory@evil.test\n")
    assert summary["successful"] == 0
    assert [e.split(": ")[1] for e in summary["errors"]] == ["no permission to create or change this client"] * 2
    db.session.refresh(acme)
    assert acme.email == "billing@acme.test"
    assert Client.query.filter_by(name="Unknown").count() == 0


def test_admin_can_still_import_clients(client, app):
    _enable_modules("import_export")
    boss = _make_user("boss", admin=True)
    acme, _project = _project_bundle(boss, "Acme")
    db.session.commit()
    _login(client, boss)
    assert _import(client, f"name,email\n{acme.name},new@acme.test\nFresh,a@b.test\n")["successful"] == 2
    db.session.refresh(acme)
    assert acme.email == "new@acme.test"
    assert Client.query.filter_by(name="Fresh").one().created_by == boss.id


# --- deals ---------------------------------------------------------------------------------------


@pytest.fixture
def foreign(app):
    """Records of the admin that mallory can't open."""
    _enable_modules("deals", "leads")
    boss, mallory = _make_user("boss", admin=True), _make_user("mallory")
    other, project = _project_bundle(boss, "Northwind")
    contact = Contact(client_id=other.id, first_name="Marta", last_name="Bianchi", created_by=boss.id)
    lead = Lead(first_name="Paolo", last_name="Greco", owner_id=boss.id, created_by=boss.id)
    quote = Quote(quote_number="Q-1", title="Secret", client_id=other.id, created_by=boss.id)
    db.session.add_all([contact, lead, quote])
    db.session.commit()
    links = {
        "client_id": other.id,
        "contact_id": contact.id,
        "lead_id": lead.id,
        "related_quote_id": quote.id,
        "related_project_id": project.id,
    }
    return boss, mallory, links


FIELDS = ["client_id", "contact_id", "lead_id", "related_quote_id", "related_project_id"]


@pytest.mark.parametrize("field", FIELDS)
def test_a_deal_cannot_name_records_the_user_cannot_open(client, foreign, field):
    _boss, mallory, links = foreign
    own = Deal(name="Mine", owner_id=mallory.id, created_by=mallory.id, stage="prospecting")
    db.session.add(own)
    db.session.commit()
    auth = _auth(_token(mallory, "read:deals,write:deals"))
    link = {field: links[field]}

    assert client.post("/api/v1/deals", json={"name": "x", **link}, headers=auth).status_code == 403
    assert client.put(f"/api/v1/deals/{own.id}", json=link, headers=auth).status_code == 403
    _login(client, mallory)
    client.post("/deals/create", data={"name": "x", **link})
    client.post(f"/deals/{own.id}/edit", data={"name": "Mine", **link})
    assert Deal.query.count() == 1
    db.session.refresh(own)
    assert getattr(own, field) is None


def test_admin_can_link_everything_and_owner_keeps_the_links(client, foreign):
    boss, mallory, links = foreign
    auth = _auth(_token(boss, "read:deals,write:deals"))
    created = client.post("/api/v1/deals", json={"name": "Big", "owner_id": mallory.id, **links}, headers=auth)
    assert created.status_code == 201
    deal = Deal.query.one()
    _login(client, mallory)
    client.post(f"/deals/{deal.id}/edit", data={"name": "Renamed", **links})
    db.session.refresh(deal)
    assert deal.name == "Renamed"
    assert {field: getattr(deal, field) for field in FIELDS} == links


def test_api_user_cannot_give_a_deal_away(client, foreign):
    boss, mallory, _links = foreign
    auth = _auth(_token(mallory, "read:deals,write:deals"))
    client.post("/api/v1/deals", json={"name": "x", "owner_id": boss.id}, headers=auth)
    deal = Deal.query.one()
    assert deal.owner_id == mallory.id
    assert client.put(f"/api/v1/deals/{deal.id}", json={"owner_id": boss.id}, headers=auth).status_code == 403


# --- synced e-mails ------------------------------------------------------------------------------


def test_synced_emails_need_a_permission(client, foreign):
    boss, mallory, _links = foreign
    lead = Lead(first_name="x", last_name="y", email="office@company.test", owner_id=mallory.id, created_by=mallory.id)
    deal = Deal(name="x", owner_id=mallory.id, created_by=mallory.id, stage="prospecting")
    db.session.add_all([lead, deal])
    db.session.flush()
    for link in ({"lead_id": lead.id}, {"deal_id": deal.id}):
        db.session.add(EmailThread(provider="gmail", external_thread_id=str(link), subject="December payroll", **link))
    db.session.commit()
    pages = [f"/leads/{lead.id}", f"/deals/{deal.id}"]
    apis = [f"/api/v1/leads/{lead.id}/email-threads", f"/api/v1/deals/{deal.id}/email-threads"]
    auth = _auth(_token(mallory, "read:deals,read:leads"))

    _login(client, mallory)
    for url in pages:
        response = client.get(url)
        assert response.status_code == 200 and b"December payroll" not in response.data
    assert [client.get(url, headers=auth).status_code for url in apis] == [403, 403]

    from app.models import Permission

    mallory.roles[0].permissions.append(Permission.query.filter_by(name="view_synced_emails").one())
    db.session.commit()
    for url in pages:
        assert b"December payroll" in client.get(url).data
    assert [client.get(url, headers=auth).status_code for url in apis] == [200, 200]


def test_the_mailbox_itself_matches_no_record(foreign):
    _boss, mallory, _links = foreign
    lead = Lead(first_name="x", last_name="y", email="office@company.test", owner_id=mallory.id, created_by=mallory.id)
    db.session.add(lead)
    db.session.commit()
    thread = {"id": "1", "subject": "Payroll", "participants": ["Office@company.test", "payroll@accounting.test"]}
    EmailSyncService().ingest_threads("gmail", [thread], own_address="office@company.test")
    assert EmailThread.query.one().lead_id is None
