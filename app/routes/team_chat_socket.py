"""Socket.IO handlers for team chat realtime."""

from __future__ import annotations

from datetime import datetime

from flask import current_app
from flask_login import current_user
from flask_socketio import join_room, leave_room

from app import db, socketio
from app.services.team_chat_service import TeamChatService

_chat = TeamChatService()
_typing_last: dict = {}


def _authenticated_user():
    if current_user and getattr(current_user, "is_authenticated", False):
        return current_user
    return None


@socketio.on("chat_join")
def handle_chat_join(data):
    user = _authenticated_user()
    if not user:
        return
    channel_id = (data or {}).get("channel_id") if isinstance(data, dict) else None
    if not channel_id:
        return
    try:
        channel_id = int(channel_id)
    except (TypeError, ValueError):
        return
    channel = _chat.get_channel(channel_id)
    if not channel or not _chat.can_view(channel, user):
        return
    join_room(f"chat_channel_{channel_id}")
    join_room(f"user_{user.id}")
    _touch_presence(user)
    _broadcast_presence(user)


@socketio.on("chat_leave")
def handle_chat_leave(data):
    user = _authenticated_user()
    if not user:
        return
    channel_id = (data or {}).get("channel_id") if isinstance(data, dict) else None
    if not channel_id:
        return
    try:
        channel_id = int(channel_id)
    except (TypeError, ValueError):
        return
    leave_room(f"chat_channel_{channel_id}")


@socketio.on("chat_typing")
def handle_chat_typing(data):
    user = _authenticated_user()
    if not user or not isinstance(data, dict):
        return
    channel_id = data.get("channel_id")
    if not channel_id:
        return
    try:
        channel_id = int(channel_id)
    except (TypeError, ValueError):
        return
    channel = _chat.get_channel(channel_id)
    if not channel or not _chat.can_view(channel, user):
        return

    key = (user.id, channel_id)
    now = datetime.utcnow().timestamp()
    last = _typing_last.get(key, 0)
    if now - last < 1.5:
        return
    _typing_last[key] = now

    socketio.emit(
        "chat:typing",
        {
            "channel_id": channel_id,
            "user_id": user.id,
            "display_name": user.display_name,
            "thread_root_id": data.get("thread_root_id"),
        },
        room=f"chat_channel_{channel_id}",
        include_self=False,
    )


@socketio.on("chat_heartbeat")
def handle_chat_heartbeat(_data=None):
    user = _authenticated_user()
    if not user:
        return
    _touch_presence(user)


def _touch_presence(user) -> None:
    try:
        user.last_seen_at = datetime.utcnow()
        db.session.commit()
    except Exception:
        db.session.rollback()


def _broadcast_presence(user) -> None:
    payload = {
        "user_id": user.id,
        "status": user.get_status(),
        "display_name": user.display_name,
    }
    from app.models.team_chat import ChatChannelMember

    channel_ids = [m.channel_id for m in ChatChannelMember.query.filter_by(user_id=user.id).all()]
    if not channel_ids:
        return
    peer_ids = {
        m.user_id
        for m in ChatChannelMember.query.filter(
            ChatChannelMember.channel_id.in_(channel_ids),
            ChatChannelMember.user_id != user.id,
        ).all()
    }
    for peer_id in peer_ids:
        try:
            socketio.emit("presence:update", payload, room=f"user_{peer_id}")
        except Exception:
            current_app.logger.debug("presence emit failed for user %s", peer_id, exc_info=True)


def register_chat_socket_hooks():
    """No-op import side-effect helper; handlers register via decorators on import."""
    return True
