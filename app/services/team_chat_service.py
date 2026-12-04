"""Team chat business logic: access, channels, messages, search, and realtime emits."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple, Union

from flask import current_app
from sqlalchemy import and_, func, inspect as sa_inspect, or_
from sqlalchemy.orm.attributes import flag_modified

from app import db
from app.models import User
from app.models.team_chat import ChatChannel, ChatChannelMember, ChatMessage, ChatReadReceipt
import app.models.team_chat as _team_chat_models

ChatMessageReaction = getattr(_team_chat_models, "ChatMessageReaction", None)
ChatAttachment = getattr(_team_chat_models, "ChatAttachment", None)

_DM_TYPES = frozenset({"direct", "group_dm"})
_MENTION_HANDLE_RE = re.compile(r"(?<![\w.@-])@([A-Za-z0-9][A-Za-z0-9._-]*)")
_TASK_REF_RE = re.compile(r"#task-(\d+)", re.IGNORECASE)


class TeamChatError(Exception):
    """Raised when a chat operation is not allowed or invalid."""

    def __init__(self, message: str, *, code: str = "chat_error", status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.status_code = status_code

    @property
    def error_code(self) -> str:
        return self.code


def _has_column(model, name: str) -> bool:
    try:
        return name in sa_inspect(model).columns
    except Exception:
        return False


def _dm_direct_key(user_ids: Sequence[int]) -> Optional[str]:
    ids = sorted({int(i) for i in user_ids if i is not None})
    if len(ids) == 2:
        return f"{ids[0]}:{ids[1]}"
    return None


def _channel_last_activity(channel: ChatChannel) -> datetime:
    if _has_column(ChatChannel, "last_message_at"):
        ts = getattr(channel, "last_message_at", None)
        if ts:
            return ts
    return channel.updated_at or channel.created_at or datetime.utcnow()


class TeamChatService:
    """Channel and message operations for web, API, and socket layers."""

    MAX_MESSAGE_BATCH = 200
    SEARCH_LIMIT = 50

    # ------------------------------------------------------------------
    # Access
    # ------------------------------------------------------------------

    def _get_membership(self, channel_id: int, user_id: int) -> Optional[ChatChannelMember]:
        return ChatChannelMember.query.filter_by(channel_id=channel_id, user_id=user_id).first()

    def _is_dm(self, channel: ChatChannel) -> bool:
        return (channel.channel_type or "") in _DM_TYPES

    def can_view(self, user: User, channel: ChatChannel) -> bool:
        if not user or not channel:
            return False
        if self._get_membership(channel.id, user.id):
            return True
        if getattr(user, "is_admin", False) and channel.channel_type in ("public", "private"):
            return True
        return False

    def can_post(self, user: User, channel: ChatChannel) -> bool:
        if not user or not channel or channel.is_archived:
            return False
        if not self._get_membership(channel.id, user.id):
            return False
        return True

    def can_manage(self, user: User, channel: ChatChannel) -> bool:
        if not user or not channel or self._is_dm(channel):
            return False
        if getattr(user, "is_admin", False):
            return True
        membership = self._get_membership(channel.id, user.id)
        return bool(membership and membership.is_admin)

    def _require_view(self, user: User, channel: ChatChannel) -> None:
        if not self.can_view(user, channel):
            raise TeamChatError("Access denied", code="forbidden", status_code=403)

    def _require_post(self, user: User, channel: ChatChannel) -> None:
        if not self.can_post(user, channel):
            raise TeamChatError("Cannot post in this channel", code="forbidden", status_code=403)

    def _require_manage(self, user: User, channel: ChatChannel) -> None:
        if not self.can_manage(user, channel):
            raise TeamChatError("Insufficient permissions", code="forbidden", status_code=403)

    def require_view(self, channel_id: int, user: User) -> ChatChannel:
        """Route/API helper: load channel and enforce view access."""
        channel = self.get_channel(channel_id)
        if not channel:
            raise TeamChatError("Channel not found", code="not_found", status_code=404)
        self._require_view(user, channel)
        return channel

    def require_post(self, channel_id: int, user: User) -> ChatChannel:
        """Route/API helper: load channel and enforce post access."""
        channel = self.get_channel(channel_id)
        if not channel:
            raise TeamChatError("Channel not found", code="not_found", status_code=404)
        self._require_post(user, channel)
        return channel

    def get_membership(self, channel_id: int, user_id: int) -> Optional[ChatChannelMember]:
        return self._get_membership(channel_id, user_id)

    def user_can_access_channel(self, channel_id: int, user_id: int, *, is_admin: bool = False) -> bool:
        """Backward-compatible access check used by API v1."""
        channel = self.get_channel(channel_id)
        user = User.query.get(user_id)
        if not channel or not user:
            return False
        if self._get_membership(channel_id, user_id):
            return True
        if (is_admin or getattr(user, "is_admin", False)) and channel.channel_type in ("public", "private"):
            return True
        return False

    # ------------------------------------------------------------------
    # Channels / sidebar
    # ------------------------------------------------------------------

    def get_channel(self, channel_id: int) -> Optional[ChatChannel]:
        return ChatChannel.query.get(channel_id)

    def list_channels_for_user(self, user_id: int, *, include_archived: bool = False) -> List[ChatChannel]:
        query = ChatChannel.query.join(ChatChannelMember).filter(ChatChannelMember.user_id == user_id)
        if not include_archived:
            query = query.filter(ChatChannel.is_archived == False)  # noqa: E712
        return query.order_by(ChatChannel.updated_at.desc()).all()

    def list_sidebar(self, user: User, *, include_archived: bool = False) -> List[Dict[str, Any]]:
        membership_query = ChatChannelMember.query.filter_by(user_id=user.id).join(ChatChannel)
        if not include_archived:
            membership_query = membership_query.filter(ChatChannel.is_archived == False)  # noqa: E712
        memberships = membership_query.all()

        channel_ids = [m.channel_id for m in memberships if m.channel]
        if not channel_ids:
            return []

        last_by_channel: Dict[int, ChatMessage] = {}
        if channel_ids:
            subq = (
                db.session.query(
                    ChatMessage.channel_id.label("cid"),
                    func.max(ChatMessage.id).label("max_id"),
                )
                .filter(ChatMessage.channel_id.in_(channel_ids), ChatMessage.is_deleted == False)  # noqa: E712
                .group_by(ChatMessage.channel_id)
                .subquery()
            )
            rows = (
                db.session.query(ChatMessage)
                .join(subq, and_(ChatMessage.channel_id == subq.c.cid, ChatMessage.id == subq.c.max_id))
                .all()
            )
            last_by_channel = {m.channel_id: m for m in rows}

        items: List[Dict[str, Any]] = []
        for membership in memberships:
            channel = membership.channel
            if not channel:
                continue
            unread, mentions = self._unread_for_membership(user, channel, membership)
            payload = self.serialize_channel(channel, viewer=user)
            payload["unread_count"] = unread
            payload["mention_count"] = mentions
            payload["is_starred"] = self._member_starred(membership)
            payload["notification_level"] = self._member_notification_level(membership)
            last_msg = last_by_channel.get(channel.id)
            payload["last_message"] = self._preview_message(last_msg) if last_msg else None
            if channel.channel_type == "direct":
                payload["peer"] = self._dm_peer(channel, user.id)
            payload["_sort_ts"] = _channel_last_activity(channel).timestamp()
            items.append(payload)

        items.sort(key=lambda row: (0 if row.get("is_starred") else 1, -(row.get("_sort_ts") or 0)))
        for row in items:
            row.pop("_sort_ts", None)
        return items

    def browse_public_channels(self, user: User, *, query: Optional[str] = None) -> List[Dict[str, Any]]:
        q = ChatChannel.query.filter(
            ChatChannel.channel_type == "public",
            ChatChannel.is_archived == False,  # noqa: E712
        )
        if query:
            like = f"%{query.strip()}%"
            q = q.filter(or_(ChatChannel.name.ilike(like), ChatChannel.description.ilike(like)))
        member_ids = {
            m.channel_id
            for m in ChatChannelMember.query.filter_by(user_id=user.id).with_entities(ChatChannelMember.channel_id).all()
        }
        results = []
        for channel in q.order_by(ChatChannel.name.asc()).limit(100).all():
            data = self.serialize_channel(channel, viewer=user)
            data["is_member"] = channel.id in member_ids
            results.append(data)
        return results

    def create_channel(
        self,
        *,
        name: str,
        created_by: int,
        description: Optional[str] = None,
        channel_type: str = "public",
        project_id: Optional[int] = None,
        member_ids: Optional[List[int]] = None,
        topic: Optional[str] = None,
        is_default: bool = False,
        auto_created_for: Optional[str] = None,
    ) -> ChatChannel:
        user = User.query.get(created_by)
        if not user:
            raise TeamChatError("Creator not found", code="not_found", status_code=404)

        channel = ChatChannel(
            name=(name or "").strip(),
            description=description,
            channel_type=channel_type or "public",
            created_by=created_by,
            project_id=project_id,
        )
        if _has_column(ChatChannel, "topic") and topic is not None:
            channel.topic = topic
        if _has_column(ChatChannel, "is_default"):
            channel.is_default = bool(is_default)
        if _has_column(ChatChannel, "auto_created_for") and auto_created_for:
            channel.auto_created_for = auto_created_for

        db.session.add(channel)
        db.session.flush()
        db.session.add(ChatChannelMember(channel_id=channel.id, user_id=created_by, is_admin=True))
        for uid in member_ids or []:
            if uid != created_by:
                db.session.add(ChatChannelMember(channel_id=channel.id, user_id=uid))
        db.session.commit()
        self._emit_channel_updated(channel)
        return channel

    def update_channel(
        self,
        user: User,
        channel: ChatChannel,
        *,
        name: Optional[str] = None,
        description: Optional[str] = None,
        topic: Optional[str] = None,
    ) -> ChatChannel:
        self._require_manage(user, channel)
        if name is not None:
            channel.name = name.strip()
        if description is not None:
            channel.description = description
        if topic is not None and _has_column(ChatChannel, "topic"):
            channel.topic = topic
        channel.updated_at = datetime.utcnow()
        db.session.commit()
        self._emit_channel_updated(channel)
        return channel

    def archive_channel(self, user: User, channel: ChatChannel, *, archived: bool = True) -> ChatChannel:
        return self.archive(user, channel, archived=archived)

    def archive(self, user: User, channel: ChatChannel, *, archived: bool = True) -> ChatChannel:
        self._require_manage(user, channel)
        channel.is_archived = bool(archived)
        channel.updated_at = datetime.utcnow()
        db.session.commit()
        self._emit_channel_updated(channel)
        return channel

    def join(self, user: User, channel: ChatChannel) -> ChatChannelMember:
        if channel.channel_type != "public":
            raise TeamChatError("Only public channels can be joined", code="forbidden", status_code=403)
        if channel.is_archived:
            raise TeamChatError("Channel is archived", code="forbidden", status_code=403)
        existing = self._get_membership(channel.id, user.id)
        if existing:
            return existing
        membership = ChatChannelMember(channel_id=channel.id, user_id=user.id)
        db.session.add(membership)
        db.session.commit()
        self._emit_member_changed(channel, action="joined", user_id=user.id)
        self._emit_unread_for_user(user.id)
        return membership

    def leave(self, user: User, channel: ChatChannel) -> None:
        membership = self._get_membership(channel.id, user.id)
        if not membership:
            raise TeamChatError("Not a member", code="forbidden", status_code=403)
        if self._is_dm(channel):
            raise TeamChatError("Cannot leave a direct message", code="forbidden", status_code=403)
        admin_count = ChatChannelMember.query.filter_by(channel_id=channel.id, is_admin=True).count()
        if membership.is_admin and admin_count <= 1:
            raise TeamChatError("Cannot leave as the only admin", code="conflict", status_code=409)
        db.session.delete(membership)
        db.session.commit()
        self._emit_member_changed(channel, action="left", user_id=user.id)
        self._emit_unread_for_user(user.id)

    def add_members(self, actor: User, channel: ChatChannel, user_ids: Sequence[int]) -> List[int]:
        self._require_manage(actor, channel)
        added: List[int] = []
        for uid in user_ids:
            if self._get_membership(channel.id, uid):
                continue
            db.session.add(ChatChannelMember(channel_id=channel.id, user_id=uid))
            added.append(uid)
        if added:
            db.session.commit()
            for uid in added:
                self._emit_member_changed(channel, action="added", user_id=uid)
                self._emit_unread_for_user(uid)
        return added

    def remove_member(self, actor: User, channel: ChatChannel, user_id: int) -> None:
        self._require_manage(actor, channel)
        membership = self._get_membership(channel.id, user_id)
        if not membership:
            raise TeamChatError("User is not a member", code="not_found", status_code=404)
        if membership.is_admin:
            admin_count = ChatChannelMember.query.filter_by(channel_id=channel.id, is_admin=True).count()
            if admin_count <= 1:
                raise TeamChatError("Cannot remove the only admin", code="conflict", status_code=409)
        db.session.delete(membership)
        db.session.commit()
        self._emit_member_changed(channel, action="removed", user_id=user_id)
        self._emit_unread_for_user(user_id)

    def set_member_admin(self, actor: User, channel: ChatChannel, user_id: int, *, is_admin: bool) -> None:
        self._require_manage(actor, channel)
        membership = self._get_membership(channel.id, user_id)
        if not membership:
            raise TeamChatError("User is not a member", code="not_found", status_code=404)
        membership.is_admin = bool(is_admin)
        db.session.commit()
        self._emit_member_changed(channel, action="admin_changed", user_id=user_id)

    def set_notification_level(self, user: User, channel: ChatChannel, level: str) -> ChatChannelMember:
        membership = self._get_membership(channel.id, user.id)
        if not membership:
            raise TeamChatError("Not a member", code="forbidden", status_code=403)
        level = (level or "all").lower()
        if level not in ("all", "mentions", "none"):
            raise TeamChatError("Invalid notification level", code="validation_error", status_code=400)
        if _has_column(ChatChannelMember, "notification_level"):
            membership.notification_level = level
        else:
            membership.notifications_enabled = level != "none"
        db.session.commit()
        return membership

    def set_starred(self, user: User, channel: ChatChannel, starred: bool) -> ChatChannelMember:
        membership = self._get_membership(channel.id, user.id)
        if not membership:
            raise TeamChatError("Not a member", code="forbidden", status_code=403)
        if _has_column(ChatChannelMember, "is_starred"):
            membership.is_starred = bool(starred)
            db.session.commit()
        return membership

    def get_or_create_dm(self, user: User, peer_user_id: int) -> ChatChannel:
        if peer_user_id == user.id:
            raise TeamChatError("Cannot DM yourself", code="validation_error", status_code=400)
        peer = User.query.get(peer_user_id)
        if not peer or not peer.is_active:
            raise TeamChatError("User not found", code="not_found", status_code=404)

        direct_key = _dm_direct_key([user.id, peer_user_id])
        if direct_key and _has_column(ChatChannel, "direct_key"):
            existing = ChatChannel.query.filter_by(direct_key=direct_key, channel_type="direct").first()
            if existing:
                if not self._get_membership(existing.id, user.id):
                    db.session.add(ChatChannelMember(channel_id=existing.id, user_id=user.id))
                    db.session.commit()
                return existing

        # Fallback: scan direct channels with both members
        direct_ids = (
            db.session.query(ChatChannelMember.channel_id)
            .filter(ChatChannelMember.user_id.in_([user.id, peer_user_id]))
            .group_by(ChatChannelMember.channel_id)
            .having(func.count(ChatChannelMember.id) == 2)
            .subquery()
        )
        candidate = (
            ChatChannel.query.filter(
                ChatChannel.channel_type == "direct",
                ChatChannel.id.in_(db.session.query(direct_ids.c.channel_id)),
            )
            .first()
        )
        if candidate:
            member_count = ChatChannelMember.query.filter_by(channel_id=candidate.id).count()
            if member_count == 2:
                if direct_key and _has_column(ChatChannel, "direct_key") and not getattr(candidate, "direct_key", None):
                    candidate.direct_key = direct_key
                    db.session.commit()
                return candidate

        display = peer.display_name or peer.username or "User"
        channel = ChatChannel(
            name=f"DM: {display}",
            channel_type="direct",
            created_by=user.id,
        )
        if direct_key and _has_column(ChatChannel, "direct_key"):
            channel.direct_key = direct_key
        db.session.add(channel)
        db.session.flush()
        for uid in (user.id, peer_user_id):
            db.session.add(ChatChannelMember(channel_id=channel.id, user_id=uid))
        db.session.commit()
        self._emit_channel_updated(channel)
        return channel

    def create_group_dm(self, user: User, user_ids: Sequence[int], *, title: Optional[str] = None) -> ChatChannel:
        ids = sorted({int(uid) for uid in user_ids if uid} | {user.id})
        if len(ids) < 3:
            raise TeamChatError("Group DM requires at least 3 participants", code="validation_error", status_code=400)
        active_count = User.query.filter(User.id.in_(ids), User.is_active.is_(True)).count()
        if active_count != len(ids):
            raise TeamChatError("One or more users are invalid", code="validation_error", status_code=400)

        name = (title or "").strip() or "Group conversation"
        channel = ChatChannel(name=name, channel_type="group_dm", created_by=user.id)
        db.session.add(channel)
        db.session.flush()
        for uid in ids:
            db.session.add(
                ChatChannelMember(
                    channel_id=channel.id,
                    user_id=uid,
                    is_admin=(uid == user.id),
                )
            )
        db.session.commit()
        self._emit_channel_updated(channel)
        return channel

    # ------------------------------------------------------------------
    # Messages
    # ------------------------------------------------------------------

    def list_messages(
        self,
        channel_id: int,
        *,
        before_id: Optional[int] = None,
        after_id: Optional[int] = None,
        around_id: Optional[int] = None,
        thread_root_id: Optional[int] = None,
        limit: int = 50,
        viewer: Optional[User] = None,
    ) -> List[ChatMessage]:
        limit = max(1, min(limit or 50, self.MAX_MESSAGE_BATCH))
        query = ChatMessage.query.filter_by(channel_id=channel_id)
        if thread_root_id is not None and _has_column(ChatMessage, "thread_root_id"):
            query = query.filter(
                or_(
                    ChatMessage.thread_root_id == thread_root_id,
                    ChatMessage.id == thread_root_id,
                )
            )
        else:
            query = query.filter(ChatMessage.is_deleted == False)  # noqa: E712

        if around_id:
            half = limit // 2
            older = (
                ChatMessage.query.filter_by(channel_id=channel_id, is_deleted=False)
                .filter(ChatMessage.id <= around_id)
                .order_by(ChatMessage.id.desc())
                .limit(half + 1)
                .all()
            )
            newer = (
                ChatMessage.query.filter_by(channel_id=channel_id, is_deleted=False)
                .filter(ChatMessage.id > around_id)
                .order_by(ChatMessage.id.asc())
                .limit(half)
                .all()
            )
            older.reverse()
            return older + newer

        if after_id:
            msgs = (
                query.filter(ChatMessage.id > after_id)
                .order_by(ChatMessage.id.asc())
                .limit(limit)
                .all()
            )
            return msgs

        if before_id:
            query = query.filter(ChatMessage.id < before_id)

        msgs = query.order_by(ChatMessage.created_at.desc()).limit(limit).all()
        msgs.reverse()
        return msgs

    def mark_read(self, user: User, channel: ChatChannel, message_id: Optional[int] = None) -> ChatChannelMember:
        self._require_view(user, channel)
        membership = self._get_membership(channel.id, user.id)
        if not membership:
            raise TeamChatError("Access denied", code="forbidden", status_code=403)
        if message_id is None:
            latest = (
                ChatMessage.query.filter_by(channel_id=channel.id)
                .filter(ChatMessage.thread_root_id.is_(None))
                .order_by(ChatMessage.id.desc())
                .first()
            )
            message_id = latest.id if latest else None
        if message_id is None:
            return membership
        message = ChatMessage.query.filter_by(id=message_id, channel_id=channel.id).first()
        if not message:
            raise TeamChatError("Message not found", code="not_found", status_code=404)

        if _has_column(ChatChannelMember, "last_read_message_id"):
            current = getattr(membership, "last_read_message_id", None) or 0
            if message_id > current:
                membership.last_read_message_id = message_id
        membership.last_read_at = datetime.utcnow()
        db.session.commit()
        self._emit_to_user(user.id, "chat:read", {"channel_id": channel.id, "message_id": message_id})
        self._emit_unread_for_user(user.id)
        return membership

    def mark_messages_read(self, messages: List[ChatMessage], user_id: int) -> None:
        if not messages:
            return
        channel_ids = {m.channel_id for m in messages}
        for channel_id in channel_ids:
            channel = self.get_channel(channel_id)
            user = User.query.get(user_id)
            if channel and user:
                max_id = max(m.id for m in messages if m.channel_id == channel_id)
                try:
                    self.mark_read(user, channel, max_id)
                except TeamChatError:
                    pass
        # Legacy read receipts for backward compatibility
        message_ids = [m.id for m in messages]
        existing = {
            r.message_id
            for r in ChatReadReceipt.query.filter(
                ChatReadReceipt.message_id.in_(message_ids),
                ChatReadReceipt.user_id == user_id,
            ).all()
        }
        for message in messages:
            if message.id not in existing:
                db.session.add(ChatReadReceipt(message_id=message.id, user_id=user_id))
        db.session.commit()

    def post_message(
        self,
        channel_id: int,
        user_id: int,
        *,
        message: str,
        message_type: str = "text",
        reply_to_id: Optional[int] = None,
        thread_root_id: Optional[int] = None,
        attachment_url: Optional[str] = None,
        attachment_filename: Optional[str] = None,
        attachment_size: Optional[int] = None,
        attachments: Optional[List[Dict[str, Any]]] = None,
        meta: Optional[Dict[str, Any]] = None,
        skip_access_check: bool = False,
        emit: bool = True,
    ) -> Union[ChatMessage, Dict[str, Any]]:
        user = User.query.get(user_id)
        channel = ChatChannel.query.get(channel_id)
        if not user or not channel:
            raise TeamChatError("Channel not found", code="not_found", status_code=404)
        if not skip_access_check:
            self._require_post(user, channel)

        text = (message or "").strip()
        if text.startswith("/") and not skip_access_check:
            handled = self._handle_slash_command(user, channel, text)
            if handled is not None:
                return handled

        attachments = attachments or []
        if not text and not attachment_url and not attachments:
            raise TeamChatError("Message cannot be empty", code="validation_error", status_code=400)

        if attachments and not attachment_url:
            first = attachments[0]
            attachment_url = first.get("storage_path") or first.get("url")
            attachment_filename = attachment_filename or first.get("filename")
            attachment_size = attachment_size if attachment_size is not None else first.get("size")
            if message_type == "text":
                message_type = "file"

        chat_message = ChatMessage(
            channel_id=channel_id,
            user_id=user_id,
            message=text or attachment_filename or "",
            message_type=message_type or "text",
            reply_to_id=reply_to_id,
            attachment_url=attachment_url,
            attachment_filename=attachment_filename,
            attachment_size=attachment_size,
        )
        if _has_column(ChatMessage, "thread_root_id") and thread_root_id:
            chat_message.thread_root_id = thread_root_id
        if _has_column(ChatMessage, "meta") and meta:
            chat_message.meta = meta

        mentions = self._resolve_mentions(user, channel, text)
        chat_message.mentions = mentions or None

        db.session.add(chat_message)
        db.session.flush()

        if ChatAttachment is not None:
            for att in attachments:
                path = att.get("storage_path") or att.get("url")
                if not path:
                    continue
                db.session.add(
                    ChatAttachment(
                        message_id=chat_message.id,
                        storage_path=path,
                        filename=att.get("filename") or "file",
                        size=att.get("size"),
                        mime_type=att.get("mime_type"),
                        width=att.get("width"),
                        height=att.get("height"),
                    )
                )

        channel.updated_at = datetime.utcnow()
        if _has_column(ChatChannel, "last_message_at"):
            channel.last_message_at = datetime.utcnow()
        if thread_root_id and _has_column(ChatMessage, "reply_count"):
            root = ChatMessage.query.get(thread_root_id)
            if root:
                root.reply_count = (getattr(root, "reply_count", 0) or 0) + 1
                if _has_column(ChatMessage, "last_reply_at"):
                    root.last_reply_at = datetime.utcnow()
        db.session.commit()

        if emit:
            serialized = self.serialize_message(chat_message, viewer=user)
            self._emit_to_channel(channel_id, "chat:message:new", {"message": serialized})
            self._notify_channel_unread(channel, chat_message, sender_id=user_id)
        if mentions:
            self.notify_mentions(channel, user.display_name or user.username, mentions, sender_id=user.id)
        return chat_message

    def edit_message(self, user: User, message: ChatMessage, new_text: str) -> ChatMessage:
        channel = message.channel or self.get_channel(message.channel_id)
        if not channel:
            raise TeamChatError("Channel not found", code="not_found", status_code=404)
        self._require_view(user, channel)
        if message.is_deleted:
            raise TeamChatError("Message was deleted", code="gone", status_code=410)
        if message.user_id != user.id and not getattr(user, "is_admin", False):
            raise TeamChatError("Access denied", code="forbidden", status_code=403)

        message.message = (new_text or "").strip()
        message.is_edited = True
        message.edited_at = datetime.utcnow()
        message.mentions = self._resolve_mentions(user, channel, message.message) or None
        db.session.commit()

        payload = self.serialize_message(message, viewer=user)
        self._emit_to_channel(message.channel_id, "chat:message:updated", {"message": payload})
        return message

    def delete_message(self, user: User, message: ChatMessage) -> ChatMessage:
        channel = message.channel or self.get_channel(message.channel_id)
        if not channel:
            raise TeamChatError("Channel not found", code="not_found", status_code=404)
        if message.user_id != user.id and not getattr(user, "is_admin", False):
            raise TeamChatError("Access denied", code="forbidden", status_code=403)

        message.is_deleted = True
        if _has_column(ChatMessage, "deleted_at"):
            message.deleted_at = datetime.utcnow()
        db.session.commit()
        self._emit_to_channel(
            message.channel_id,
            "chat:message:deleted",
            {"message_id": message.id, "channel_id": message.channel_id},
        )
        return message

    def toggle_reaction(self, user: User, message: ChatMessage, emoji: str) -> Dict[str, Any]:
        if not emoji:
            raise TeamChatError("Emoji required", code="validation_error", status_code=400)
        channel = message.channel or self.get_channel(message.channel_id)
        if not channel or not self._get_membership(channel.id, user.id):
            raise TeamChatError("Access denied", code="forbidden", status_code=403)

        toggled_on = False
        if ChatMessageReaction is not None:
            existing = ChatMessageReaction.query.filter_by(
                message_id=message.id, user_id=user.id, emoji=emoji
            ).first()
            if existing:
                db.session.delete(existing)
            else:
                db.session.add(ChatMessageReaction(message_id=message.id, user_id=user.id, emoji=emoji))
                toggled_on = True
            db.session.flush()
            summary = self._reaction_summary(message.id, viewer_id=user.id)
            message.reactions = {k: v["user_ids"] for k, v in summary.items()}
            flag_modified(message, "reactions")
        else:
            reactions = dict(message.reactions or {})
            bucket = list(reactions.get(emoji) or [])
            if user.id in bucket:
                bucket.remove(user.id)
            else:
                bucket.append(user.id)
                toggled_on = True
            if bucket:
                reactions[emoji] = bucket
            else:
                reactions.pop(emoji, None)
            message.reactions = reactions or None
            flag_modified(message, "reactions")
            summary = self._reaction_summary_from_json(message.reactions or {}, user.id)

        db.session.commit()
        payload = {"message_id": message.id, "emoji": emoji, "reactions": summary, "added": toggled_on}
        self._emit_to_channel(message.channel_id, "chat:reaction", payload)
        return summary

    def pin_message(self, user: User, message: ChatMessage, *, pinned: bool = True) -> ChatMessage:
        channel = message.channel or self.get_channel(message.channel_id)
        if not channel:
            raise TeamChatError("Channel not found", code="not_found", status_code=404)
        self._require_manage(user, channel)
        if not _has_column(ChatMessage, "is_pinned"):
            raise TeamChatError("Pinning not available", code="not_implemented", status_code=501)
        message.is_pinned = bool(pinned)
        if pinned:
            if _has_column(ChatMessage, "pinned_by"):
                message.pinned_by = user.id
            if _has_column(ChatMessage, "pinned_at"):
                message.pinned_at = datetime.utcnow()
        else:
            if _has_column(ChatMessage, "pinned_by"):
                message.pinned_by = None
            if _has_column(ChatMessage, "pinned_at"):
                message.pinned_at = None
        db.session.commit()
        self._emit_to_channel(
            message.channel_id,
            "chat:pin",
            {"message": self.serialize_message(message, viewer=user), "pinned": bool(pinned)},
        )
        return message

    def list_pinned(self, user: User, channel: ChatChannel) -> List[Dict[str, Any]]:
        self._require_view(user, channel)
        if not _has_column(ChatMessage, "is_pinned"):
            return []
        rows = (
            ChatMessage.query.filter_by(channel_id=channel.id, is_pinned=True, is_deleted=False)
            .order_by(ChatMessage.id.desc())
            .limit(50)
            .all()
        )
        return [self.serialize_message(m, viewer=user) for m in rows]

    def list_members(self, user: User, channel: ChatChannel) -> List[Dict[str, Any]]:
        self._require_view(user, channel)
        members = ChatChannelMember.query.filter_by(channel_id=channel.id).all()
        result = []
        for membership in members:
            u = membership.user
            if not u:
                continue
            result.append(
                {
                    "user_id": u.id,
                    "username": u.username,
                    "display_name": u.display_name,
                    "avatar_url": u.get_avatar_url(),
                    "is_admin": membership.is_admin,
                    "joined_at": membership.joined_at.isoformat() if membership.joined_at else None,
                    "notification_level": self._member_notification_level(membership),
                    "is_starred": self._member_starred(membership),
                    "status": u.get_status(),
                }
            )
        return result

    def search(
        self,
        user: User,
        q: str,
        *,
        channel_id: Optional[int] = None,
        from_user: Optional[int] = None,
        has_file: bool = False,
        date_from: Optional[datetime] = None,
        date_to: Optional[datetime] = None,
        limit: int = 50,
    ) -> List[Dict[str, Any]]:
        q = (q or "").strip()
        if len(q) < 2:
            return []
        limit = max(1, min(limit, self.SEARCH_LIMIT))

        allowed_ids = [
            m.channel_id
            for m in ChatChannelMember.query.filter_by(user_id=user.id).with_entities(ChatChannelMember.channel_id).all()
        ]
        if channel_id:
            if channel_id not in allowed_ids and not (
                getattr(user, "is_admin", False)
                and self.get_channel(channel_id)
                and self.get_channel(channel_id).channel_type in ("public", "private")
            ):
                return []
            allowed_ids = [channel_id]

        if not allowed_ids:
            return []

        query = ChatMessage.query.filter(
            ChatMessage.channel_id.in_(allowed_ids),
            ChatMessage.is_deleted == False,  # noqa: E712
            ChatMessage.message.ilike(f"%{q}%"),
        )
        if from_user:
            query = query.filter(ChatMessage.user_id == from_user)
        if has_file:
            query = query.filter(
                or_(
                    ChatMessage.attachment_url.isnot(None),
                    ChatMessage.message_type == "file",
                )
            )
        if date_from:
            query = query.filter(ChatMessage.created_at >= date_from)
        if date_to:
            query = query.filter(ChatMessage.created_at <= date_to)

        rows = query.order_by(ChatMessage.id.desc()).limit(limit).all()
        return [self.serialize_message(m, viewer=user) for m in rows]

    def total_unread(self, user: User) -> int:
        total = 0
        for membership in ChatChannelMember.query.filter_by(user_id=user.id).all():
            channel = membership.channel
            if not channel or channel.is_archived:
                continue
            unread, _ = self._unread_for_membership(user, channel, membership)
            total += unread
        return total

    # ------------------------------------------------------------------
    # Mentions / rendering
    # ------------------------------------------------------------------

    def notify_mentions(
        self,
        channel: ChatChannel,
        sender_display_name: str,
        mentions: List[int],
        *,
        sender_id: Optional[int] = None,
    ) -> None:
        if not mentions:
            return
        member_map = {
            m.user_id: m
            for m in ChatChannelMember.query.filter(
                ChatChannelMember.channel_id == channel.id,
                ChatChannelMember.user_id.in_(mentions),
            ).all()
        }
        title = "You were mentioned"
        body = f"{sender_display_name} mentioned you in {channel.name}"
        for user_id in mentions:
            membership = member_map.get(user_id)
            if not membership or not self._should_notify_member(membership, mentioned=True):
                continue
            self._try_send_notification(user_id, title, body)
            self._emit_to_user(
                user_id,
                "chat:mention",
                {
                    "channel_id": channel.id,
                    "channel_name": channel.name,
                    "sender_id": sender_id,
                    "title": title,
                    "message": body,
                },
            )

    def render_message_html(self, text: str, *, channel: Optional[ChatChannel] = None) -> str:
        if not text:
            return ""
        try:
            md_filter = current_app.jinja_env.filters.get("markdown")
            html = md_filter(text) if md_filter else text
        except Exception:
            html = text

        def _mention_chip(match: re.Match) -> str:
            handle = match.group(1)
            return f'<span class="chat-mention">@{handle}</span>'

        html = _MENTION_HANDLE_RE.sub(_mention_chip, html)

        def _task_link(match: re.Match) -> str:
            tid = match.group(1)
            return f'<a href="/tasks/{tid}" class="chat-ref">#task-{tid}</a>'

        html = _TASK_REF_RE.sub(_task_link, html)
        return html

    def serialize_channel(self, channel: ChatChannel, viewer: Optional[User] = None) -> Dict[str, Any]:
        data = channel.to_dict()
        if _has_column(ChatChannel, "topic"):
            data["topic"] = getattr(channel, "topic", None)
        if _has_column(ChatChannel, "last_message_at"):
            lm = getattr(channel, "last_message_at", None)
            data["last_message_at"] = lm.isoformat() if lm else None
        if viewer is not None:
            membership = self._get_membership(channel.id, viewer.id)
            data["is_member"] = membership is not None
            data["is_admin"] = bool(membership and membership.is_admin)
        return data

    def serialize_message(
        self,
        message: ChatMessage,
        viewer: Optional[User] = None,
        *,
        viewer_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        if viewer is None and viewer_id is not None:
            viewer = User.query.get(viewer_id)
        data = message.to_dict()
        viewer_id = viewer.id if viewer else None
        data["message_html"] = self.render_message_html(
            "" if message.is_deleted else (message.message or ""),
            channel=message.channel,
        )
        data["reactions"] = self._reaction_summary(message.id, viewer_id=viewer_id)
        if _has_column(ChatMessage, "thread_root_id"):
            data["thread_root_id"] = getattr(message, "thread_root_id", None)
        if _has_column(ChatMessage, "reply_count"):
            data["reply_count"] = getattr(message, "reply_count", 0) or 0
        if _has_column(ChatMessage, "is_pinned"):
            data["is_pinned"] = bool(getattr(message, "is_pinned", False))
        if _has_column(ChatMessage, "meta"):
            data["meta"] = getattr(message, "meta", None)
        return data

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    def _preview_message(self, message: ChatMessage) -> Dict[str, Any]:
        text = message.message or ""
        if message.is_deleted:
            text = "[deleted]"
        elif message.message_type == "system":
            text = text or "[system]"
        elif message.attachment_filename:
            text = text or f"📎 {message.attachment_filename}"
        if len(text) > 120:
            text = text[:117] + "…"
        return {
            "id": message.id,
            "message": text,
            "user_id": message.user_id,
            "created_at": message.created_at.isoformat() if message.created_at else None,
        }

    def _dm_peer(self, channel: ChatChannel, viewer_id: int) -> Optional[Dict[str, Any]]:
        other_member = (
            ChatChannelMember.query.filter(
                ChatChannelMember.channel_id == channel.id,
                ChatChannelMember.user_id != viewer_id,
            )
            .first()
        )
        if not other_member or not other_member.user:
            return None
        u = other_member.user
        return {
            "id": u.id,
            "username": u.username,
            "display_name": u.display_name,
            "avatar_url": u.get_avatar_url(),
            "status": u.get_status(),
        }

    def _member_notification_level(self, membership: ChatChannelMember) -> str:
        if _has_column(ChatChannelMember, "notification_level"):
            return getattr(membership, "notification_level", None) or "all"
        return "all" if membership.notifications_enabled else "none"

    def _member_starred(self, membership: ChatChannelMember) -> bool:
        if _has_column(ChatChannelMember, "is_starred"):
            return bool(getattr(membership, "is_starred", False))
        return False

    def _last_read_id(self, membership: ChatChannelMember) -> int:
        if _has_column(ChatChannelMember, "last_read_message_id"):
            return int(getattr(membership, "last_read_message_id", None) or 0)
        return 0

    def _unread_for_membership(
        self, user: User, channel: ChatChannel, membership: ChatChannelMember
    ) -> Tuple[int, int]:
        last_read = self._last_read_id(membership)
        if not last_read and membership.last_read_at:
            anchor = (
                ChatMessage.query.filter(
                    ChatMessage.channel_id == channel.id,
                    ChatMessage.created_at <= membership.last_read_at,
                )
                .order_by(ChatMessage.id.desc())
                .first()
            )
            last_read = anchor.id if anchor else 0

        base = ChatMessage.query.filter(
            ChatMessage.channel_id == channel.id,
            ChatMessage.is_deleted == False,  # noqa: E712
            ChatMessage.user_id != user.id,
            ChatMessage.id > last_read,
        )
        unread = base.count()
        mention_count = 0
        if _has_column(ChatMessage, "mentions"):
            from sqlalchemy import String, cast

            mention_count = base.filter(
                ChatMessage.mentions.isnot(None),
                cast(ChatMessage.mentions, String).like(f"%{user.id}%"),
            ).count()
        return unread, mention_count

    def _should_notify_member(self, membership: ChatChannelMember, *, mentioned: bool) -> bool:
        if membership.muted_until and membership.muted_until > datetime.utcnow():
            return False
        level = self._member_notification_level(membership)
        if level == "none":
            return False
        if level == "mentions":
            return mentioned
        return True

    def _resolve_mentions(self, sender: User, channel: ChatChannel, text: str) -> List[int]:
        if not text:
            return []
        lowered = text.lower()
        member_ids = [
            row[0]
            for row in ChatChannelMember.query.filter_by(channel_id=channel.id)
            .with_entities(ChatChannelMember.user_id)
            .all()
        ]
        member_set = set(member_ids)

        if "@channel" in lowered or "@here" in lowered:
            return [uid for uid in member_ids if uid != sender.id]

        from app.services.mention_service import extract_mention_usernames

        handles = extract_mention_usernames(text)
        if not handles:
            return []

        users = User.query.filter(db.func.lower(User.username).in_(handles), User.is_active.is_(True)).all()
        resolved = [u.id for u in users if u.id in member_set and u.id != sender.id]
        return sorted(set(resolved))

    def _handle_slash_command(self, user: User, channel: ChatChannel, text: str) -> Optional[Dict[str, Any]]:
        parts = text.split(None, 1)
        cmd = (parts[0] or "").lower()
        arg = parts[1] if len(parts) > 1 else ""

        if cmd == "/tt":
            from app.services.chat_command_service import handle_timer_command

            reply = handle_timer_command(user, arg)
            note = {"ephemeral": True, "text": reply.get("text", ""), "channel_id": channel.id}
            self._emit_to_user(user.id, "chat:message:command", note)
            return note

        if cmd == "/topic":
            self._require_manage(user, channel)
            self.update_channel(user, channel, topic=arg)
            return self._system_note(user, channel, f"Topic set to: {arg or '(cleared)'}")

        if cmd == "/mute":
            membership = self._get_membership(channel.id, user.id)
            if not membership:
                raise TeamChatError("Not a member", code="forbidden", status_code=403)
            hours = 24
            if arg.strip().isdigit():
                hours = int(arg.strip())
            membership.muted_until = datetime.utcnow() + timedelta(hours=hours)
            db.session.commit()
            return self._system_note(user, channel, f"Muted for {hours}h")

        if cmd == "/invite":
            self._require_manage(user, channel)
            from app.services.mention_service import extract_mention_usernames

            handles = extract_mention_usernames(arg) or extract_mention_usernames("@" + arg.replace("@", ""))
            if not handles:
                raise TeamChatError("Specify a user to invite", code="validation_error", status_code=400)
            users = User.query.filter(db.func.lower(User.username).in_(handles), User.is_active.is_(True)).all()
            added = self.add_members(user, channel, [u.id for u in users])
            return self._system_note(user, channel, f"Invited {len(added)} user(s)")

        if cmd == "/task":
            sub = arg.split(None, 1)
            if sub and sub[0].lower() == "new" and len(sub) > 1 and channel.project_id:
                from app.services.task_service import TaskService

                result = TaskService().create_task(
                    name=sub[1].strip(),
                    project_id=channel.project_id,
                    created_by=user.id,
                )
                if result.get("success"):
                    task = result.get("task")
                    return self._system_note(user, channel, f"Task created: {getattr(task, 'name', sub[1])}")
                raise TeamChatError(result.get("message") or "Could not create task", code="chat_error", status_code=400)
        return None

    def _system_note(self, user: User, channel: ChatChannel, text: str) -> Dict[str, Any]:
        msg = self.post_message(
            channel.id,
            user.id,
            message=text,
            message_type="system",
        )
        if isinstance(msg, dict):
            return msg
        return {"message": self.serialize_message(msg, viewer=user)}

    def _reaction_summary(self, message_id: int, viewer_id: Optional[int] = None) -> Dict[str, Any]:
        if ChatMessageReaction is None:
            message = ChatMessage.query.get(message_id)
            return self._reaction_summary_from_json((message.reactions if message else None) or {}, viewer_id or 0)
        rows = ChatMessageReaction.query.filter_by(message_id=message_id).all()
        summary: Dict[str, Any] = {}
        for row in rows:
            bucket = summary.setdefault(row.emoji, {"count": 0, "user_ids": [], "me": False})
            bucket["count"] += 1
            bucket["user_ids"].append(row.user_id)
            if viewer_id and row.user_id == viewer_id:
                bucket["me"] = True
        return summary

    @staticmethod
    def _reaction_summary_from_json(data: Dict[str, Any], viewer_id: int) -> Dict[str, Any]:
        summary: Dict[str, Any] = {}
        for emoji, user_ids in (data or {}).items():
            ids = list(user_ids or [])
            summary[emoji] = {
                "count": len(ids),
                "user_ids": ids,
                "me": viewer_id in ids,
            }
        return summary

    def _try_send_notification(self, user_id: int, title: str, message: str) -> None:
        for module_path in ("app.utils.notification_service", "app.services.notification_service"):
            try:
                mod = __import__(module_path, fromlist=["NotificationService"])
                service = mod.NotificationService()
                if hasattr(service, "send_notification"):
                    service.send_notification(
                        user_id=user_id,
                        title=title,
                        message=message,
                        type="info",
                        priority="high",
                    )
                    return
            except Exception:
                try:
                    current_app.logger.debug("notification backend unavailable: %s", module_path, exc_info=True)
                except Exception:
                    pass

    def _notify_channel_unread(self, channel: ChatChannel, message: ChatMessage, *, sender_id: int) -> None:
        members = ChatChannelMember.query.filter(
            ChatChannelMember.channel_id == channel.id,
            ChatChannelMember.user_id != sender_id,
        ).all()
        for membership in members:
            self._emit_unread_for_user(membership.user_id)

    # ------------------------------------------------------------------
    # Socket emits
    # ------------------------------------------------------------------

    def _emit_to_channel(self, channel_id: int, event: str, data: Dict[str, Any]) -> None:
        try:
            from app import socketio

            socketio.emit(event, data, room=f"chat_channel_{channel_id}")
        except Exception:
            try:
                current_app.logger.debug("chat emit to channel failed", exc_info=True)
            except Exception:
                pass

    def _emit_to_user(self, user_id: int, event: str, data: Dict[str, Any]) -> None:
        try:
            from app import socketio

            socketio.emit(event, data, room=f"user_{user_id}")
        except Exception:
            try:
                current_app.logger.debug("chat emit to user failed", exc_info=True)
            except Exception:
                pass

    def _emit_channel_updated(self, channel: ChatChannel) -> None:
        payload = self.serialize_channel(channel)
        self._emit_to_channel(channel.id, "chat:channel:updated", {"channel": payload})

    def _emit_member_changed(self, channel: ChatChannel, *, action: str, user_id: int) -> None:
        self._emit_to_channel(
            channel.id,
            "chat:member:changed",
            {"channel_id": channel.id, "action": action, "user_id": user_id},
        )

    def _emit_unread_for_user(self, user_id: int) -> None:
        user = User.query.get(user_id)
        if not user:
            return
        total = self.total_unread(user)
        self._emit_to_user(user_id, "chat:unread", {"total": total})