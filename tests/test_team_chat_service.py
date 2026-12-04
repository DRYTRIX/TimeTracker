"""Unit tests for TeamChatService."""

import pytest

from app import db
from app.models import User
from app.models.team_chat import ChatChannel, ChatChannelMember, ChatMessage, direct_key_for
from app.services.team_chat_service import TeamChatError, TeamChatService

pytestmark = [pytest.mark.unit]


def _chat_user(username: str) -> User:
    user = User(username=username, email=f"{username}@example.com", role="user")
    user.is_active = True
    user.set_password("password123")
    db.session.add(user)
    db.session.flush()
    return user


@pytest.mark.unit
def test_direct_key_is_order_independent():
    assert direct_key_for(5, 12) == "5:12"
    assert direct_key_for(12, 5) == "5:12"


@pytest.mark.unit
def test_create_channel_and_sidebar(app, user):
    svc = TeamChatService()
    with app.app_context():
        channel = svc.create_channel(
            name="eng-team",
            created_by=user.id,
            description="Engineering",
            channel_type="public",
        )
        assert channel.id
        sidebar = svc.list_sidebar(user)
        names = [c["name"] for c in sidebar]
        assert "eng-team" in names
        row = next(c for c in sidebar if c["id"] == channel.id)
        assert row["unread_count"] == 0


@pytest.mark.unit
def test_dm_dedup_via_direct_key(app, user):
    svc = TeamChatService()
    with app.app_context():
        peer = _chat_user("dm_peer")
        db.session.commit()

        first = svc.get_or_create_dm(user, peer.id)
        second = svc.get_or_create_dm(peer, user.id)
        assert first.id == second.id
        assert first.direct_key == direct_key_for(user.id, peer.id)


@pytest.mark.unit
def test_admin_cannot_view_dm_without_membership(app, user, admin_user):
    svc = TeamChatService()
    with app.app_context():
        peer = _chat_user("dm_other")
        db.session.commit()
        dm = svc.get_or_create_dm(user, peer.id)
        assert svc.can_view(admin_user, dm) is False
        with pytest.raises(TeamChatError) as exc:
            svc._require_view(admin_user, dm)
        assert exc.value.code == "forbidden"


@pytest.mark.unit
def test_post_edit_delete_and_unread(app, user):
    svc = TeamChatService()
    with app.app_context():
        peer = _chat_user("unread_peer")
        db.session.commit()
        channel = svc.get_or_create_dm(user, peer.id)

        msg = svc.post_message(channel.id, user.id, message="hello team")
        assert isinstance(msg, ChatMessage)

        before_peer = svc.total_unread(peer)
        assert before_peer >= 1

        svc.mark_read(peer, channel, msg.id)
        assert svc.total_unread(peer) < before_peer

        edited = svc.edit_message(user, msg, "hello edited")
        assert edited.message == "hello edited"
        assert edited.is_edited

        deleted = svc.delete_message(user, msg)
        assert deleted.is_deleted


@pytest.mark.unit
def test_reaction_requires_membership(app, user):
    svc = TeamChatService()
    with app.app_context():
        owner = _chat_user("react_owner")
        outsider = _chat_user("react_outsider")
        db.session.commit()

        channel = svc.create_channel(name="react-room", created_by=owner.id, channel_type="public")

        message = svc.post_message(channel.id, owner.id, message="react here")
        with pytest.raises(TeamChatError) as exc:
            svc.toggle_reaction(outsider, message, "👍")
        assert exc.value.code == "forbidden"


@pytest.mark.unit
def test_thread_reply_increments_count(app, user):
    svc = TeamChatService()
    with app.app_context():
        peer = _chat_user("thread_peer")
        db.session.commit()
        channel = svc.get_or_create_dm(user, peer.id)

        root = svc.post_message(channel.id, user.id, message="thread root")
        svc.post_message(
            channel.id,
            peer.id,
            message="thread reply",
            thread_root_id=root.id,
        )
        db.session.refresh(root)
        assert getattr(root, "reply_count", 0) >= 1

        thread_msgs = svc.list_messages(channel.id, thread_root_id=root.id, limit=50)
        assert len(thread_msgs) >= 2


@pytest.mark.unit
def test_search_scoped_to_membership(app, user):
    svc = TeamChatService()
    with app.app_context():
        other = _chat_user("search_other")
        db.session.commit()

        secret_ch = svc.create_channel(name="secret-search", created_by=other.id, channel_type="private")
        public_ch = svc.create_channel(name="open-search", created_by=user.id, channel_type="public")
        db.session.commit()

        svc.post_message(secret_ch.id, other.id, message="zz_unique_secret_token_xyz")
        svc.post_message(public_ch.id, user.id, message="zz_unique_public_token_xyz")

        outsider_hits = svc.search(user, "zz_unique_secret_token_xyz")
        assert outsider_hits == []

        member_hits = svc.search(user, "zz_unique_public_token_xyz")
        assert len(member_hits) >= 1


@pytest.mark.unit
def test_join_public_channel(app, user):
    svc = TeamChatService()
    with app.app_context():
        creator = _chat_user("join_creator")
        db.session.commit()
        channel = svc.create_channel(name="lobby", created_by=creator.id, channel_type="public")

        membership = svc.join(user, channel)
        assert membership.user_id == user.id
        assert svc.can_post(user, channel)


@pytest.mark.unit
def test_cannot_post_to_archived(app, user):
    svc = TeamChatService()
    with app.app_context():
        channel = svc.create_channel(name="archived-room", created_by=user.id, channel_type="public")
        svc.archive(user, channel, archived=True)
        db.session.refresh(channel)
        assert channel.is_archived

        with pytest.raises(TeamChatError) as exc:
            svc.post_message(channel.id, user.id, message="nope")
        assert exc.value.code == "forbidden"
