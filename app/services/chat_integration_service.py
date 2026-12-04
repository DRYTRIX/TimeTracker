"""TimeTracker ↔ team chat integration: project channels and domain-event system messages."""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Set

from flask import current_app

from app import db
from app.constants import WebhookEvent
from app.models import Project, User
from app.models.team_chat import ChatChannel
from app.services.team_chat_service import TeamChatService
from app.utils.event_bus import get_event_bus
from app.utils.scope_filter import user_can_access_project

_HANDLERS_REGISTERED = False
_chat = TeamChatService()

_PROJECT_CHANNEL_FLAG = "project"


def _slug_channel_name(project: Project) -> str:
    base = (project.name or f"project-{project.id}").strip().lower()
    base = re.sub(r"[^\w\s-]", "", base)
    base = re.sub(r"[\s_]+", "-", base).strip("-")
    return base[:180] or f"project-{project.id}"


def find_project_channel(project_id: int) -> Optional[ChatChannel]:
    return ChatChannel.query.filter_by(project_id=project_id, is_archived=False).order_by(ChatChannel.id.asc()).first()


def ensure_project_channel(project_id: int, *, created_by: Optional[int] = None) -> Optional[ChatChannel]:
    """Create or return the auto-managed chat channel for a project."""
    project = Project.query.get(project_id)
    if not project:
        return None

    channel = find_project_channel(project_id)
    if channel:
        sync_project_channel_members(project_id)
        return channel

    creator_id = created_by or getattr(project, "created_by", None)
    if not creator_id:
        admin = User.query.filter_by(is_admin=True, is_active=True).order_by(User.id.asc()).first()
        creator_id = admin.id if admin else None
    if not creator_id:
        return None

    creator = User.query.get(creator_id)
    if not creator:
        return None

    kwargs: Dict[str, Any] = {
        "name": _slug_channel_name(project),
        "description": f"Discussion for {project.name}",
        "created_by": creator_id,
        "channel_type": "public",
        "project_id": project.id,
    }
    from app.models.team_chat import ChatChannel as ChatChannelModel
    from app.services.team_chat_service import _has_column

    if _has_column(ChatChannelModel, "auto_created_for"):
        kwargs["auto_created_for"] = _PROJECT_CHANNEL_FLAG

    channel = _chat.create_channel(**kwargs)
    sync_project_channel_members(project.id)
    return channel


def _users_with_project_access(project_id: int) -> List[int]:
    """Return active user IDs who may access the project."""
    ids: List[int] = []
    for user in User.query.filter_by(is_active=True).all():
        try:
            if user_can_access_project(user, project_id):
                ids.append(user.id)
        except Exception:
            continue
    return ids


def sync_project_channel_members(project_id: int) -> None:
    channel = find_project_channel(project_id)
    if not channel:
        return
    desired: Set[int] = set(_users_with_project_access(project_id))
    if not desired:
        return

    from app.models.team_chat import ChatChannelMember

    existing = {
        m.user_id: m for m in ChatChannelMember.query.filter_by(channel_id=channel.id).all()
    }
    actor = User.query.get(channel.created_by) or User.query.filter_by(is_admin=True).first()
    if not actor:
        return

    to_add = [uid for uid in desired if uid not in existing]
    if to_add:
        _chat.add_members(actor, channel, to_add)

    to_remove = [uid for uid in existing if uid not in desired]
    for uid in to_remove:
        if uid == channel.created_by:
            continue
        try:
            _chat.remove_member(actor, channel, uid)
        except Exception:
            current_app.logger.debug("Could not remove user %s from project channel", uid, exc_info=True)


def archive_project_channel(project_id: int, *, archived: bool = True) -> None:
    channel = find_project_channel(project_id)
    if not channel:
        return
    actor = User.query.get(channel.created_by) or User.query.filter_by(is_admin=True).first()
    if not actor:
        return
    _chat.archive(actor, channel, archived=archived)


def post_system_to_project(
    project_id: int,
    text: str,
    *,
    meta: Optional[Dict[str, Any]] = None,
    actor_user_id: Optional[int] = None,
) -> None:
    channel = ensure_project_channel(project_id)
    if not channel:
        return
    user_id = actor_user_id or channel.created_by
    user = User.query.get(user_id)
    if not user:
        return
    try:
        _chat.post_message(
            channel.id,
            user.id,
            message=text,
            message_type="system",
            meta=meta,
        )
    except Exception:
        current_app.logger.debug("Failed to post system chat message for project %s", project_id, exc_info=True)


def _on_project_created(_event_type: str, data: Dict[str, Any]) -> None:
    project_id = data.get("project_id")
    if not project_id:
        return
    ensure_project_channel(int(project_id), created_by=data.get("created_by"))


def _on_project_updated(_event_type: str, data: Dict[str, Any]) -> None:
    project_id = data.get("project_id")
    if project_id:
        sync_project_channel_members(int(project_id))


def _on_project_archived(_event_type: str, data: Dict[str, Any]) -> None:
    project_id = data.get("project_id")
    if not project_id:
        return
    archive_project_channel(int(project_id), archived=True)


def _on_task_event(event_type: str, data: Dict[str, Any]) -> None:
    project_id = data.get("project_id")
    task_id = data.get("task_id")
    if not project_id:
        return

    if event_type == WebhookEvent.TASK_CREATED.value:
        label = data.get("name") or data.get("task_name") or f"task #{task_id}"
        post_system_to_project(
            int(project_id),
            f"Task created: {label}",
            meta={"kind": "task", "id": task_id, "event": event_type},
        )
        return

    if event_type == WebhookEvent.TASK_UPDATED.value:
        status = (data.get("status") or "").lower()
        assignee = data.get("assignee_id") or data.get("assigned_to")
        if status in ("done", "completed", "complete"):
            post_system_to_project(
                int(project_id),
                f"Task completed: #{task_id}",
                meta={"kind": "task", "id": task_id, "event": event_type, "status": status},
            )
        elif assignee:
            post_system_to_project(
                int(project_id),
                f"Task #{task_id} assigned",
                meta={"kind": "task", "id": task_id, "event": event_type, "assignee_id": assignee},
            )
        return

    if event_type == WebhookEvent.TASK_DELETED.value:
        post_system_to_project(
            int(project_id),
            f"Task deleted: #{task_id}",
            meta={"kind": "task", "id": task_id, "event": event_type},
        )


def register_chat_integration_handlers() -> None:
    """Subscribe chat integration handlers once per process."""
    global _HANDLERS_REGISTERED
    if _HANDLERS_REGISTERED:
        return

    bus = get_event_bus()
    handlers = [
        (WebhookEvent.PROJECT_CREATED.value, _on_project_created),
        (WebhookEvent.PROJECT_UPDATED.value, _on_project_updated),
        (WebhookEvent.PROJECT_DELETED.value, _on_project_archived),
        (WebhookEvent.TASK_CREATED.value, _on_task_event),
        (WebhookEvent.TASK_UPDATED.value, _on_task_event),
        (WebhookEvent.TASK_DELETED.value, _on_task_event),
    ]
    for event_type, handler in handlers:
        existing = bus._handlers.get(event_type, [])
        if handler not in existing:
            bus.subscribe(event_type, handler)

    _HANDLERS_REGISTERED = True