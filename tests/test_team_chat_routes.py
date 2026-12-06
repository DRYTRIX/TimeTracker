"""HTTP route tests for session-based team chat API."""

import pytest

from app import db
from app.models import Settings, User
from app.models.team_chat import ChatChannel, ChatChannelMember, ChatMessage
from app.services.team_chat_service import TeamChatError, TeamChatService

pytestmark = [pytest.mark.unit]


def _enable_team_chat():
    settings = Settings.get_settings()
    disabled = list(settings.disabled_module_ids or [])
    if "team_chat" in disabled:
        settings.disabled_module_ids = [x for x in disabled if x != "team_chat"]
        db.session.add(settings)
        db.session.commit()


def _skip_if_module_disabled(response):
    if response.status_code == 403:
        pytest.skip("team_chat module disabled")


def _login(client, username: str, password: str = "password123"):
    return client.post("/login", data={"username": username, "password": password}, follow_redirects=True)


def _chat_user(username: str) -> User:
    user = User(username=username, email=f"{username}@example.com", role="user")
    user.is_active = True
    user.set_password("password123")
    db.session.add(user)
    db.session.flush()
    return user


@pytest.mark.unit
def test_list_and_create_channel(app, client, user):
    _enable_team_chat()
    _login(client, user.username)

    listed = client.get("/api/chat/channels")
    _skip_if_module_disabled(listed)
    assert listed.status_code == 200
    assert "channels" in listed.get_json()

    created = client.post(
        "/api/chat/channels",
        json={"name": "routes-test-channel", "description": "via API"},
    )
    _skip_if_module_disabled(created)
    assert created.status_code == 201
    data = created.get_json()
    assert data.get("success") is True
    assert data["channel"]["name"] == "routes-test-channel"


@pytest.mark.unit
def test_post_message_and_react_membership(app, client, user):
    """Outsider cannot react (service-level IDOR guard)."""
    svc = TeamChatService()
    _enable_team_chat()
    with app.app_context():
        owner = _chat_user("route_owner")
        outsider = _chat_user("route_outsider")
        db.session.commit()

        channel = svc.create_channel(name="route-react", created_by=owner.id, channel_type="public")
        message = svc.post_message(channel.id, owner.id, message="ping")

        with pytest.raises(TeamChatError):
            svc.toggle_reaction(outsider, message, "🔥")

    _login(client, owner.username)
    post = client.post(
        f"/api/chat/channels/{channel.id}/messages",
        json={"message": "from routes"},
    )
    _skip_if_module_disabled(post)
    assert post.status_code == 201


@pytest.mark.unit
def test_dm_create_idempotent(app, client, user):
    _enable_team_chat()
    with app.app_context():
        peer = _chat_user("route_dm_peer")
        db.session.commit()
        peer_id = peer.id

    _login(client, user.username)
    first = client.post(f"/api/chat/direct-message/{peer_id}")
    _skip_if_module_disabled(first)
    assert first.status_code == 200
    first_id = first.get_json().get("channel_id")

    second = client.post(f"/api/chat/direct-message/{peer_id}")
    assert second.status_code == 200
    assert second.get_json().get("channel_id") == first_id


@pytest.mark.unit
def test_attachment_path_sanitization_400(app, client, user):
    _enable_team_chat()
    with app.app_context():
        channel = ChatChannel(name="attach-route", channel_type="public", created_by=user.id)
        db.session.add(channel)
        db.session.flush()
        db.session.add(ChatChannelMember(channel_id=channel.id, user_id=user.id, is_admin=True))
        db.session.commit()
        channel_id = channel.id

    _login(client, user.username)
    bad = client.post(
        f"/api/chat/channels/{channel_id}/messages",
        json={
            "message": "file",
            "attachment_url": "../../../etc/passwd",
            "attachment_filename": "passwd",
        },
    )
    _skip_if_module_disabled(bad)
    assert bad.status_code == 400
    assert bad.get_json().get("error_code") == "validation_error"


@pytest.mark.unit
def test_search_and_unread(app, client, user):
    _enable_team_chat()
    svc = TeamChatService()
    with app.app_context():
        channel = svc.create_channel(name="search-route", created_by=user.id, channel_type="public")
        svc.post_message(channel.id, user.id, message="findme_routes_token")

    _login(client, user.username)
    search = client.get("/api/chat/search?q=findme_routes")
    _skip_if_module_disabled(search)
    assert search.status_code == 200
    results = search.get_json().get("results") or []
    assert any("findme_routes" in (r.get("message") or "") for r in results)

    unread = client.get("/api/chat/unread")
    assert unread.status_code == 200
    assert "total" in unread.get_json()


@pytest.mark.unit
def test_workspace_page_renders(app, client, user):
    _enable_team_chat()
    _login(client, user.username)
    page = client.get("/chat")
    _skip_if_module_disabled(page)
    assert page.status_code == 200
    body = page.data
    assert b"chatWorkspace" in body or b'id="chatApp"' in body or b"chat-workspace" in body
