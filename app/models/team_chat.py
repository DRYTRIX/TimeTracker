"""
Team Chat models for real-time messaging
"""

from datetime import datetime

from sqlalchemy import Index

from app import db


def direct_key_for(user_a: int, user_b: int) -> str:
    """Sorted pair key so DM lookup is O(1)."""
    lo, hi = sorted((int(user_a), int(user_b)))
    return f"{lo}:{hi}"


class ChatChannel(db.Model):
    """Chat channel/room for team communication"""

    __tablename__ = "chat_channels"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text, nullable=True)
    topic = db.Column(db.String(500), nullable=True)
    channel_type = db.Column(db.String(20), default="public", nullable=False)  # public, private, direct, group_dm

    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    project_id = db.Column(db.Integer, db.ForeignKey("projects.id"), nullable=True, index=True)

    is_archived = db.Column(db.Boolean, default=False, nullable=False)
    is_default = db.Column(db.Boolean, default=False, nullable=False)
    auto_created_for = db.Column(db.String(20), nullable=True)  # 'project' or null
    direct_key = db.Column(db.String(64), nullable=True, unique=True, index=True)
    last_message_at = db.Column(db.DateTime, nullable=True, index=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    creator = db.relationship("User", foreign_keys=[created_by])
    project = db.relationship("Project", backref=db.backref("chat_channels", lazy="dynamic"))
    messages = db.relationship("ChatMessage", backref="channel", lazy="dynamic", cascade="all, delete-orphan")
    members = db.relationship("ChatChannelMember", backref="channel", lazy="dynamic", cascade="all, delete-orphan")

    __table_args__ = (Index("ix_chat_channels_type", "channel_type"),)

    def __repr__(self):
        return f"<ChatChannel {self.name} ({self.channel_type})>"

    def to_dict(self, *, unread_count=None, mention_count=None, last_message=None, peer=None, membership=None):
        data = {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "topic": self.topic,
            "channel_type": self.channel_type,
            "created_by": self.created_by,
            "project_id": self.project_id,
            "is_archived": self.is_archived,
            "is_default": bool(self.is_default),
            "auto_created_for": self.auto_created_for,
            "direct_key": self.direct_key,
            "last_message_at": self.last_message_at.isoformat() if self.last_message_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
            "message_count": self.messages.filter_by(is_deleted=False, thread_root_id=None).count(),
            "member_count": self.members.count(),
        }
        if unread_count is not None:
            data["unread_count"] = unread_count
        if mention_count is not None:
            data["mention_count"] = mention_count
        if last_message is not None:
            data["last_message"] = last_message
        if peer is not None:
            data["peer"] = peer
        if membership is not None:
            data["membership"] = membership
        return data


class ChatChannelMember(db.Model):
    """Channel membership for users"""

    __tablename__ = "chat_channel_members"

    id = db.Column(db.Integer, primary_key=True)
    channel_id = db.Column(db.Integer, db.ForeignKey("chat_channels.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)

    is_admin = db.Column(db.Boolean, default=False, nullable=False)
    notifications_enabled = db.Column(db.Boolean, default=True, nullable=False)
    notification_level = db.Column(db.String(20), default="all", nullable=False)  # all, mentions, none
    muted_until = db.Column(db.DateTime, nullable=True)
    is_starred = db.Column(db.Boolean, default=False, nullable=False)

    joined_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    last_read_at = db.Column(db.DateTime, nullable=True)
    last_read_message_id = db.Column(db.Integer, nullable=True)  # no FK: avoids circular create with chat_messages

    user = db.relationship("User", backref=db.backref("chat_channel_memberships", lazy="dynamic"))

    __table_args__ = (
        db.UniqueConstraint("channel_id", "user_id", name="uq_channel_member"),
        Index("ix_chat_channel_members_channel_user", "channel_id", "user_id"),
    )

    def __repr__(self):
        return f"<ChatChannelMember channel={self.channel_id} user={self.user_id}>"

    def to_dict(self):
        return {
            "id": self.id,
            "channel_id": self.channel_id,
            "user_id": self.user_id,
            "is_admin": self.is_admin,
            "notifications_enabled": self.notifications_enabled,
            "notification_level": self.notification_level or "all",
            "muted_until": self.muted_until.isoformat() if self.muted_until else None,
            "is_starred": bool(self.is_starred),
            "joined_at": self.joined_at.isoformat() if self.joined_at else None,
            "last_read_at": self.last_read_at.isoformat() if self.last_read_at else None,
            "last_read_message_id": self.last_read_message_id,
            "username": self.user.username if self.user else None,
            "display_name": self.user.display_name if self.user else None,
            "avatar_url": self.user.get_avatar_url() if self.user else None,
            "status": self.user.get_status() if self.user else "offline",
        }


class ChatMessage(db.Model):
    """Individual chat message"""

    __tablename__ = "chat_messages"

    id = db.Column(db.Integer, primary_key=True)
    channel_id = db.Column(db.Integer, db.ForeignKey("chat_channels.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)

    message = db.Column(db.Text, nullable=False)
    message_type = db.Column(db.String(20), default="text", nullable=False)  # text, file, system, card, ephemeral

    # Legacy single-attachment fields (kept for API v1 / back-compat; prefer ChatAttachment)
    attachment_url = db.Column(db.String(500), nullable=True)
    attachment_filename = db.Column(db.String(255), nullable=True)
    attachment_size = db.Column(db.Integer, nullable=True)

    reply_to_id = db.Column(db.Integer, db.ForeignKey("chat_messages.id"), nullable=True)
    thread_root_id = db.Column(db.Integer, db.ForeignKey("chat_messages.id"), nullable=True, index=True)
    reply_count = db.Column(db.Integer, default=0, nullable=False)
    last_reply_at = db.Column(db.DateTime, nullable=True)

    mentions = db.Column(db.JSON, nullable=True)
    reactions = db.Column(db.JSON, nullable=True)  # legacy; prefer ChatMessageReaction
    meta = db.Column(db.JSON, nullable=True)

    is_edited = db.Column(db.Boolean, default=False, nullable=False)
    is_deleted = db.Column(db.Boolean, default=False, nullable=False)
    deleted_at = db.Column(db.DateTime, nullable=True)
    edited_at = db.Column(db.DateTime, nullable=True)

    is_pinned = db.Column(db.Boolean, default=False, nullable=False)
    pinned_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    pinned_at = db.Column(db.DateTime, nullable=True)

    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False, index=True)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)

    user = db.relationship("User", foreign_keys=[user_id], backref=db.backref("chat_messages", lazy="dynamic"))
    reply_to = db.relationship(
        "ChatMessage",
        remote_side=[id],
        foreign_keys=[reply_to_id],
        backref=db.backref("quote_replies", lazy="dynamic"),
    )
    thread_root = db.relationship(
        "ChatMessage",
        remote_side=[id],
        foreign_keys=[thread_root_id],
        backref=db.backref("thread_replies", lazy="dynamic"),
    )
    attachment_rows = db.relationship(
        "ChatAttachment",
        backref="message",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )
    reaction_rows = db.relationship(
        "ChatMessageReaction",
        backref="message",
        lazy="dynamic",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_chat_messages_channel_created", "channel_id", "created_at"),
        Index("ix_chat_messages_channel_thread_id", "channel_id", "thread_root_id", "id"),
    )

    def __repr__(self):
        return f"<ChatMessage {self.id} in channel {self.channel_id}>"

    def reaction_summary(self, viewer_id=None):
        """Build {emoji: {count, user_ids, me}} from reaction rows, falling back to legacy JSON."""
        rows = list(self.reaction_rows.all()) if self.reaction_rows else []
        summary = {}
        if rows:
            for row in rows:
                bucket = summary.setdefault(row.emoji, {"count": 0, "user_ids": [], "me": False})
                bucket["count"] += 1
                bucket["user_ids"].append(row.user_id)
                if viewer_id is not None and row.user_id == viewer_id:
                    bucket["me"] = True
            return summary
        legacy = self.reactions or {}
        for emoji, user_ids in legacy.items():
            ids = list(user_ids or [])
            summary[emoji] = {
                "count": len(ids),
                "user_ids": ids,
                "me": viewer_id in ids if viewer_id is not None else False,
            }
        return summary

    def to_dict(self, *, viewer_id=None, include_html=True):
        attachment_url = None
        if self.attachment_url:
            from flask import url_for

            try:
                attachment_url = url_for(
                    "team_chat.download_attachment",
                    channel_id=self.channel_id,
                    message_id=self.id,
                )
            except RuntimeError:
                attachment_url = f"/chat/channels/{self.channel_id}/messages/{self.id}/attachments/download"

        attachments = []
        for att in self.attachment_rows.order_by(ChatAttachment.id.asc()).all():
            attachments.append(att.to_dict())
        if not attachments and self.attachment_url:
            attachments.append(
                {
                    "id": None,
                    "filename": self.attachment_filename,
                    "size": self.attachment_size,
                    "mime_type": None,
                    "url": attachment_url,
                    "preview_url": None,
                }
            )

        message_text = "" if self.is_deleted else self.message
        data = {
            "id": self.id,
            "channel_id": self.channel_id,
            "user_id": self.user_id,
            "username": self.user.username if self.user else None,
            "display_name": self.user.display_name if self.user else None,
            "avatar_url": self.user.get_avatar_url() if self.user else None,
            "message": message_text,
            "message_type": self.message_type,
            "attachment_url": attachment_url if not self.is_deleted else None,
            "attachment_filename": self.attachment_filename if not self.is_deleted else None,
            "attachment_size": self.attachment_size if not self.is_deleted else None,
            "attachments": attachments if not self.is_deleted else [],
            "reply_to_id": self.reply_to_id,
            "thread_root_id": self.thread_root_id,
            "reply_count": self.reply_count or 0,
            "last_reply_at": self.last_reply_at.isoformat() if self.last_reply_at else None,
            "mentions": self.mentions or [],
            "reactions": self.reaction_summary(viewer_id),
            "meta": self.meta if not self.is_deleted else None,
            "is_edited": self.is_edited,
            "is_deleted": self.is_deleted,
            "is_pinned": bool(self.is_pinned),
            "pinned_by": self.pinned_by,
            "pinned_at": self.pinned_at.isoformat() if self.pinned_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "edited_at": self.edited_at.isoformat() if self.edited_at else None,
            "deleted_at": self.deleted_at.isoformat() if self.deleted_at else None,
        }
        if include_html:
            if self.is_deleted:
                data["message_html"] = '<span class="chat-msg-deleted">Message deleted</span>'
            else:
                from app.services.team_chat_render import render_message_html

                data["message_html"] = render_message_html(self.message, mentions=self.mentions)
        return data

    def parse_mentions(self, member_user_ids=None):
        """Parse @mentions; optionally restrict to channel members (+ @channel/@here)."""
        import re

        from app.models import User

        mentions = []
        special = []
        pattern = r"@([\w.-]+)"
        matches = re.findall(pattern, self.message or "")
        member_set = set(member_user_ids) if member_user_ids is not None else None

        for username in matches:
            lowered = username.lower()
            if lowered in ("channel", "here", "everyone"):
                special.append(lowered)
                continue
            user = User.query.filter(User.username.ilike(username)).first()
            if not user:
                continue
            if member_set is not None and user.id not in member_set:
                continue
            if user.id not in mentions:
                mentions.append(user.id)

        if special and member_set is not None:
            for uid in member_set:
                if uid not in mentions:
                    mentions.append(uid)

        self.mentions = mentions if mentions else None
        return mentions


class ChatAttachment(db.Model):
    """File attachment belonging to a chat message."""

    __tablename__ = "chat_attachments"

    id = db.Column(db.Integer, primary_key=True)
    message_id = db.Column(db.Integer, db.ForeignKey("chat_messages.id"), nullable=False, index=True)
    storage_path = db.Column(db.String(500), nullable=False)
    filename = db.Column(db.String(255), nullable=False)
    size = db.Column(db.Integer, nullable=True)
    mime_type = db.Column(db.String(120), nullable=True)
    width = db.Column(db.Integer, nullable=True)
    height = db.Column(db.Integer, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    def to_dict(self):
        from flask import url_for

        channel_id = self.message.channel_id if self.message else None
        try:
            url = url_for(
                "team_chat.download_message_attachment",
                channel_id=channel_id,
                attachment_id=self.id,
            )
            preview = url_for(
                "team_chat.preview_message_attachment",
                channel_id=channel_id,
                attachment_id=self.id,
            )
        except RuntimeError:
            url = f"/chat/channels/{channel_id}/attachments/{self.id}"
            preview = f"/chat/channels/{channel_id}/attachments/{self.id}/preview"
        return {
            "id": self.id,
            "filename": self.filename,
            "size": self.size,
            "mime_type": self.mime_type,
            "width": self.width,
            "height": self.height,
            "url": url,
            "preview_url": preview if (self.mime_type or "").startswith("image/") else None,
        }


class ChatMessageReaction(db.Model):
    """Normalized emoji reaction on a message."""

    __tablename__ = "chat_message_reactions"

    id = db.Column(db.Integer, primary_key=True)
    message_id = db.Column(db.Integer, db.ForeignKey("chat_messages.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    emoji = db.Column(db.String(64), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    user = db.relationship("User")

    __table_args__ = (db.UniqueConstraint("message_id", "user_id", "emoji", name="uq_chat_reaction"),)


class ChatReadReceipt(db.Model):
    """Legacy per-message read receipts (kept for historical data; app uses last_read_message_id)."""

    __tablename__ = "chat_read_receipts"

    id = db.Column(db.Integer, primary_key=True)
    message_id = db.Column(db.Integer, db.ForeignKey("chat_messages.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    read_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    message = db.relationship("ChatMessage", backref=db.backref("read_receipts", lazy="dynamic"))
    user = db.relationship("User", backref=db.backref("chat_read_receipts", lazy="dynamic"))

    __table_args__ = (db.UniqueConstraint("message_id", "user_id", name="uq_read_receipt"),)

    def __repr__(self):
        return f"<ChatReadReceipt message={self.message_id} user={self.user_id}>"
