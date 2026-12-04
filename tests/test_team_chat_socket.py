"""Smoke tests for team chat Socket.IO handlers and emit helpers."""

import pytest

from app.services.team_chat_service import TeamChatService

pytestmark = [pytest.mark.unit]


@pytest.mark.unit
def test_chat_socket_module_importable():
    from app.routes import team_chat_socket

    assert hasattr(team_chat_socket, "handle_chat_join")
    assert hasattr(team_chat_socket, "register_chat_socket_hooks")


@pytest.mark.unit
def test_emit_helpers_do_not_raise(app):
    svc = TeamChatService()
    with app.app_context():
        svc._emit_to_channel(1, "chat:test", {"ok": True})
        svc._emit_to_user(1, "chat:unread", {"total": 0})
        svc._emit_unread_for_user(999999)
