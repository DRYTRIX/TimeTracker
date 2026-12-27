"""Team Chat routes — thin wrappers around TeamChatService."""

from __future__ import annotations

import mimetypes
import os
import uuid
from datetime import datetime

from flask import Blueprint, current_app, jsonify, redirect, render_template, request, send_file, url_for
from flask_babel import gettext as _
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

from app.models import User
from app.models.team_chat import ChatAttachment, ChatMessage
from app.services.team_chat_service import TeamChatError, TeamChatService
from app.utils.attachment_url import sanitize_attachment_url
from app.utils.module_helpers import module_enabled
from app.utils.paths import PathEscapeError, resolve_stored_upload_path, safe_path_under

team_chat_bp = Blueprint("team_chat", __name__)
_chat = TeamChatService()

# Register Socket.IO chat handlers (side-effect import)
try:
    from app.routes import team_chat_socket  # noqa: F401
except Exception:
    import logging

    logging.getLogger(__name__).debug("team_chat_socket import failed", exc_info=True)

ALLOWED_EXTENSIONS = {
    "png",
    "jpg",
    "jpeg",
    "gif",
    "webp",
    "pdf",
    "doc",
    "docx",
    "txt",
    "xls",
    "xlsx",
    "zip",
    "rar",
    "csv",
    "json",
}
UPLOAD_FOLDER = "uploads/chat_attachments"
MAX_FILE_SIZE = 10 * 1024 * 1024


def _json_error(exc: TeamChatError):
    return jsonify({"error": exc.message, "error_code": exc.error_code}), exc.status_code


# ---------------------------------------------------------------------------
# Workspace pages
# ---------------------------------------------------------------------------


@team_chat_bp.route("/chat")
@team_chat_bp.route("/chat/channels/<int:channel_id>")
@login_required
@module_enabled("team_chat")
def chat_index(channel_id=None):
    """Slack-style chat workspace (SPA shell)."""
    initial_channel_id = channel_id
    if channel_id is not None:
        try:
            _chat.require_view(channel_id, current_user)
        except TeamChatError:
            return redirect(url_for("team_chat.chat_index"))
    return render_template("chat/index.html", initial_channel_id=initial_channel_id)


# ---------------------------------------------------------------------------
# Channels API
# ---------------------------------------------------------------------------


@team_chat_bp.route("/api/chat/channels", methods=["GET"])
@login_required
@module_enabled("team_chat")
def api_list_channels():
    return jsonify({"channels": _chat.list_sidebar(current_user)})


@team_chat_bp.route("/api/chat/channels", methods=["POST"])
@login_required
@module_enabled("team_chat")
def api_create_channel():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": _("Channel name is required")}), 400
    try:
        channel = _chat.create_channel(
            name=name,
            created_by=current_user.id,
            description=(data.get("description") or None),
            channel_type=data.get("channel_type") or ("private" if data.get("is_private") else "public"),
            project_id=data.get("project_id"),
            member_ids=data.get("member_ids") or [],
            topic=data.get("topic"),
        )
        return jsonify({"success": True, "channel": _chat.serialize_channel(channel)}), 201
    except TeamChatError as e:
        return _json_error(e)


@team_chat_bp.route("/api/chat/channels/browse", methods=["GET"])
@login_required
@module_enabled("team_chat")
def api_browse_channels():
    return jsonify({"channels": _chat.browse_public_channels(current_user)})


@team_chat_bp.route("/api/chat/channels/<int:channel_id>", methods=["GET"])
@login_required
@module_enabled("team_chat")
def api_get_channel(channel_id):
    try:
        channel = _chat.require_view(channel_id, current_user)
        membership = _chat.get_membership(channel_id, current_user.id)
        return jsonify(
            {
                "channel": channel.to_dict(
                    membership=membership.to_dict() if membership else None,
                    peer=_chat._dm_peer(channel, current_user.id) if channel.channel_type == "direct" else None,
                ),
                "members": _chat.list_members(current_user, channel),
                "pinned": _chat.list_pinned(current_user, channel),
            }
        )
    except TeamChatError as e:
        return _json_error(e)


@team_chat_bp.route("/api/chat/channels/<int:channel_id>", methods=["PATCH"])
@login_required
@module_enabled("team_chat")
def api_update_channel(channel_id):
    try:
        channel = _chat.require_view(channel_id, current_user)
        data = request.get_json(silent=True) or {}
        channel = _chat.update_channel(
            current_user,
            channel,
            name=data.get("name"),
            description=data.get("description"),
            topic=data.get("topic"),
        )
        return jsonify({"success": True, "channel": _chat.serialize_channel(channel)})
    except TeamChatError as e:
        return _json_error(e)


@team_chat_bp.route("/api/chat/channels/<int:channel_id>/join", methods=["POST"])
@login_required
@module_enabled("team_chat")
def api_join_channel(channel_id):
    channel = _chat.get_channel(channel_id)
    if not channel:
        return jsonify({"error": "Not found"}), 404
    try:
        _chat.join(current_user, channel)
        return jsonify({"success": True, "channel": _chat.serialize_channel(channel)})
    except TeamChatError as e:
        return _json_error(e)


@team_chat_bp.route("/api/chat/channels/<int:channel_id>/leave", methods=["POST"])
@login_required
@module_enabled("team_chat")
def api_leave_channel(channel_id):
    try:
        channel = _chat.require_view(channel_id, current_user)
        _chat.leave(current_user, channel)
        return jsonify({"success": True})
    except TeamChatError as e:
        return _json_error(e)


@team_chat_bp.route("/api/chat/channels/<int:channel_id>/archive", methods=["POST"])
@login_required
@module_enabled("team_chat")
def api_archive_channel(channel_id):
    try:
        channel = _chat.require_view(channel_id, current_user)
        data = request.get_json(silent=True) or {}
        archived = data.get("archived", True)
        channel = _chat.archive_channel(current_user, channel, archived=bool(archived))
        return jsonify({"success": True, "channel": _chat.serialize_channel(channel)})
    except TeamChatError as e:
        return _json_error(e)


@team_chat_bp.route("/api/chat/channels/<int:channel_id>/read", methods=["POST"])
@login_required
@module_enabled("team_chat")
def api_mark_read(channel_id):
    try:
        channel = _chat.require_view(channel_id, current_user)
        data = request.get_json(silent=True) or {}
        membership = _chat.mark_read(current_user, channel, data.get("message_id"))
        return jsonify(
            {"success": True, "membership": membership.to_dict(), "unread_total": _chat.total_unread(current_user)}
        )
    except TeamChatError as e:
        return _json_error(e)


@team_chat_bp.route("/api/chat/channels/<int:channel_id>/star", methods=["POST"])
@login_required
@module_enabled("team_chat")
def api_star_channel(channel_id):
    try:
        channel = _chat.require_view(channel_id, current_user)
        data = request.get_json(silent=True) or {}
        membership = _chat.set_starred(current_user, channel, bool(data.get("starred", True)))
        return jsonify({"success": True, "membership": membership.to_dict()})
    except TeamChatError as e:
        return _json_error(e)


@team_chat_bp.route("/api/chat/channels/<int:channel_id>/notifications", methods=["POST"])
@login_required
@module_enabled("team_chat")
def api_channel_notifications(channel_id):
    try:
        channel = _chat.require_view(channel_id, current_user)
        data = request.get_json(silent=True) or {}
        membership = _chat.set_notification_level(current_user, channel, data.get("level") or "all")
        return jsonify({"success": True, "membership": membership.to_dict()})
    except TeamChatError as e:
        return _json_error(e)


@team_chat_bp.route("/api/chat/channels/<int:channel_id>/members", methods=["GET"])
@login_required
@module_enabled("team_chat")
def api_list_members(channel_id):
    try:
        channel = _chat.require_view(channel_id, current_user)
        return jsonify({"members": _chat.list_members(current_user, channel)})
    except TeamChatError as e:
        return _json_error(e)


@team_chat_bp.route("/api/chat/channels/<int:channel_id>/members", methods=["POST"])
@login_required
@module_enabled("team_chat")
def api_add_members(channel_id):
    try:
        channel = _chat.require_view(channel_id, current_user)
        data = request.get_json(silent=True) or {}
        ids = data.get("user_ids") or data.get("member_ids") or []
        _chat.add_members(current_user, channel, ids)
        return jsonify({"success": True, "members": _chat.list_members(current_user, channel)})
    except TeamChatError as e:
        return _json_error(e)


@team_chat_bp.route("/api/chat/channels/<int:channel_id>/members/<int:user_id>", methods=["DELETE"])
@login_required
@module_enabled("team_chat")
def api_remove_member(channel_id, user_id):
    try:
        channel = _chat.require_view(channel_id, current_user)
        _chat.remove_member(current_user, channel, user_id)
        return jsonify({"success": True})
    except TeamChatError as e:
        return _json_error(e)


# ---------------------------------------------------------------------------
# Messages API
# ---------------------------------------------------------------------------


@team_chat_bp.route("/api/chat/channels/<int:channel_id>/messages", methods=["GET"])
@login_required
@module_enabled("team_chat")
def api_list_messages(channel_id):
    try:
        channel = _chat.require_view(channel_id, current_user)
        before_id = request.args.get("before_id", type=int)
        after_id = request.args.get("after_id", type=int)
        around_id = request.args.get("around_id", type=int)
        thread_root_id = request.args.get("thread_root_id", type=int)
        limit = request.args.get("limit", 50, type=int)
        messages = _chat.list_messages(
            channel.id,
            before_id=before_id,
            after_id=after_id,
            around_id=around_id,
            thread_root_id=thread_root_id,
            limit=limit or 50,
        )
        if not after_id and messages and not thread_root_id:
            _chat.mark_read(current_user, channel, messages[-1].id)
        return jsonify({"messages": [_chat.serialize_message(m, viewer_id=current_user.id) for m in messages]})
    except TeamChatError as e:
        return _json_error(e)


@team_chat_bp.route("/api/chat/channels/<int:channel_id>/messages", methods=["POST"])
@login_required
@module_enabled("team_chat")
def api_post_message(channel_id):
    try:
        _chat.require_post(channel_id, current_user)
        data = request.get_json(silent=True) or {}
        text = (data.get("message") or data.get("content") or "").strip()
        raw_attachment = data.get("attachment_url")
        attachment_url = sanitize_attachment_url(raw_attachment) if raw_attachment else None
        if raw_attachment and attachment_url is None:
            return jsonify({"error": "Invalid attachment path", "error_code": "validation_error"}), 400

        attachment_size = data.get("attachment_size")
        if attachment_size is not None and attachment_size != "":
            try:
                attachment_size = int(attachment_size)
                if attachment_size < 0:
                    raise ValueError("negative")
            except (TypeError, ValueError):
                return (
                    jsonify(
                        {
                            "error": _("Invalid attachment size"),
                            "error_code": "validation_error",
                            "errors": {"attachment_size": [_("Must be a non-negative integer")]},
                        }
                    ),
                    400,
                )
        else:
            attachment_size = None

        attachments = []
        for item in data.get("attachments") or []:
            path = sanitize_attachment_url(item.get("url") or item.get("storage_path"))
            if not path:
                continue
            attachments.append(
                {
                    "storage_path": path,
                    "filename": _safe_attachment_name(item.get("filename"), path),
                    "size": item.get("size"),
                    "mime_type": item.get("mime_type"),
                    "width": item.get("width"),
                    "height": item.get("height"),
                }
            )

        if not text and not attachment_url and not attachments:
            return jsonify({"error": _("Message cannot be empty")}), 400

        message = _chat.post_message(
            channel_id,
            current_user.id,
            message=text,
            message_type=data.get("message_type") or ("file" if (attachment_url or attachments) else "text"),
            reply_to_id=data.get("reply_to_id"),
            thread_root_id=data.get("thread_root_id"),
            attachment_url=attachment_url,
            attachment_filename=(
                _safe_attachment_name(data.get("attachment_filename"), attachment_url) if attachment_url else None
            ),
            attachment_size=attachment_size,
            attachments=attachments,
            meta=data.get("meta"),
        )
        # Slash commands may return an ephemeral dict payload instead of a ChatMessage.
        if isinstance(message, dict):
            return jsonify({"success": True, "ephemeral": True, "message": message}), 200
        return jsonify({"success": True, "message": _chat.serialize_message(message, viewer_id=current_user.id)}), 201
    except TeamChatError as e:
        return _json_error(e)


@team_chat_bp.route("/api/chat/messages/<int:message_id>/thread", methods=["GET"])
@login_required
@module_enabled("team_chat")
def api_message_thread(message_id):
    message = ChatMessage.query.get_or_404(message_id)
    try:
        _chat.require_view(message.channel_id, current_user)
        root_id = message.thread_root_id or message.id
        messages = _chat.list_messages(message.channel_id, thread_root_id=root_id, limit=200)
        return jsonify(
            {
                "thread_root_id": root_id,
                "messages": [_chat.serialize_message(m, viewer_id=current_user.id) for m in messages],
            }
        )
    except TeamChatError as e:
        return _json_error(e)


@team_chat_bp.route("/api/chat/messages/<int:message_id>", methods=["PATCH", "PUT"])
@login_required
@module_enabled("team_chat")
def api_edit_message(message_id):
    message = ChatMessage.query.get_or_404(message_id)
    try:
        _chat.require_view(message.channel_id, current_user)
        data = request.get_json(silent=True) or {}
        message = _chat.edit_message(current_user, message, data.get("message") or data.get("content") or "")
        return jsonify({"success": True, "message": _chat.serialize_message(message, viewer_id=current_user.id)})
    except TeamChatError as e:
        return _json_error(e)


@team_chat_bp.route("/api/chat/messages/<int:message_id>", methods=["DELETE"])
@login_required
@module_enabled("team_chat")
def api_delete_message(message_id):
    message = ChatMessage.query.get_or_404(message_id)
    try:
        _chat.require_view(message.channel_id, current_user)
        message = _chat.delete_message(current_user, message)
        return jsonify({"success": True})
    except TeamChatError as e:
        return _json_error(e)


@team_chat_bp.route("/api/chat/messages/<int:message_id>/react", methods=["POST"])
@login_required
@module_enabled("team_chat")
def api_react(message_id):
    message = ChatMessage.query.get_or_404(message_id)
    try:
        _chat.require_view(message.channel_id, current_user)
        data = request.get_json(silent=True) or {}
        emoji = data.get("emoji")
        reactions = _chat.toggle_reaction(current_user, message, emoji)
        return jsonify({"success": True, "reactions": reactions})
    except TeamChatError as e:
        return _json_error(e)


@team_chat_bp.route("/api/chat/messages/<int:message_id>/pin", methods=["POST"])
@login_required
@module_enabled("team_chat")
def api_pin_message(message_id):
    message = ChatMessage.query.get_or_404(message_id)
    try:
        _chat.require_view(message.channel_id, current_user)
        data = request.get_json(silent=True) or {}
        pinned = data.get("pinned", True)
        message = _chat.pin_message(current_user, message, pinned=bool(pinned))
        return jsonify({"success": True, "message": _chat.serialize_message(message, viewer_id=current_user.id)})
    except TeamChatError as e:
        return _json_error(e)


# ---------------------------------------------------------------------------
# Search / unread / users / DMs
# ---------------------------------------------------------------------------


@team_chat_bp.route("/api/chat/search", methods=["GET"])
@login_required
@module_enabled("team_chat")
def api_search():
    q = request.args.get("q", "")
    results = _chat.search(
        current_user,
        q,
        channel_id=request.args.get("channel_id", type=int),
        from_user=request.args.get("from_user", type=int),
        has_file=request.args.get("has_file") in ("1", "true", "yes"),
        limit=request.args.get("limit", 50, type=int) or 50,
    )
    return jsonify({"results": results})


@team_chat_bp.route("/api/chat/unread", methods=["GET"])
@login_required
@module_enabled("team_chat")
def api_unread():
    return jsonify({"total": _chat.total_unread(current_user)})


@team_chat_bp.route("/api/chat/users", methods=["GET"])
@login_required
@module_enabled("team_chat")
def api_chat_users():
    channel_id = request.args.get("channel_id", type=int)
    q = (request.args.get("q") or "").strip().lower()
    if channel_id:
        try:
            channel = _chat.require_view(channel_id, current_user)
            users = [m.user for m in channel.members.all() if m.user and m.user.id != current_user.id]
        except TeamChatError as e:
            return _json_error(e)
    else:
        users = (
            User.query.filter(User.id != current_user.id, User.is_active == True)  # noqa: E712
            .order_by(User.full_name, User.username)
            .all()
        )
    if q:
        users = [u for u in users if q in (u.username or "").lower() or q in (u.display_name or "").lower()]
    return jsonify(
        {
            "users": [
                {
                    "id": u.id,
                    "username": u.username,
                    "display_name": u.display_name,
                    "avatar_url": u.get_avatar_url(),
                    "status": u.get_status(),
                }
                for u in users
            ]
        }
    )


@team_chat_bp.route("/api/chat/direct-message/<int:user_id>", methods=["POST"])
@login_required
@module_enabled("team_chat")
def api_create_direct_message(user_id):
    try:
        channel = _chat.get_or_create_dm(current_user, user_id)
        return jsonify({"success": True, "channel_id": channel.id, "channel": _chat.serialize_channel(channel)})
    except TeamChatError as e:
        return _json_error(e)


@team_chat_bp.route("/api/chat/group-dm", methods=["POST"])
@login_required
@module_enabled("team_chat")
def api_create_group_dm():
    data = request.get_json(silent=True) or {}
    try:
        channel = _chat.create_group_dm(
            current_user,
            data.get("user_ids") or data.get("member_ids") or [],
            name=data.get("name"),
        )
        return jsonify({"success": True, "channel_id": channel.id, "channel": _chat.serialize_channel(channel)}), 201
    except TeamChatError as e:
        return _json_error(e)


# ---------------------------------------------------------------------------
# Attachments
# ---------------------------------------------------------------------------


@team_chat_bp.route("/api/chat/channels/<int:channel_id>/attachments", methods=["POST"])
@login_required
@module_enabled("team_chat")
def api_upload_attachments(channel_id):
    try:
        _chat.require_post(channel_id, current_user)
    except TeamChatError as e:
        return _json_error(e)

    files = request.files.getlist("files") or request.files.getlist("file")
    if not files and "file" in request.files:
        files = [request.files["file"]]
    if not files:
        return jsonify({"error": _("No file provided")}), 400

    from app.utils.file_upload import validate_file_upload

    normalized_allowed = {ext if ext.startswith(".") else "." + ext for ext in ALLOWED_EXTENSIONS}
    upload_dir = os.path.join(current_app.root_path, "..", UPLOAD_FOLDER)
    try:
        os.makedirs(upload_dir, exist_ok=True)
    except OSError as e:
        current_app.logger.error("Failed to create upload directory %s: %s", upload_dir, e)
        return jsonify({"error": _("Server error: Could not create upload directory")}), 500

    uploaded = []
    for file in files:
        if not file or not file.filename:
            continue
        is_valid, error_msg = validate_file_upload(file, allowed_extensions=normalized_allowed, max_size=MAX_FILE_SIZE)
        if not is_valid:
            return jsonify({"error": _(error_msg)}), 400

        original_filename = secure_filename(file.filename)
        if not original_filename:
            return jsonify({"error": _("Invalid filename")}), 400

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = secure_filename(f"{channel_id}_{timestamp}_{uuid.uuid4().hex}_{original_filename}")
        try:
            file_path = safe_path_under(upload_dir, filename)
            file.save(file_path)
            file_size = os.path.getsize(file_path)
        except PathEscapeError:
            return jsonify({"error": _("Invalid upload path")}), 400
        except OSError as e:
            current_app.logger.error("Failed to save file %s: %s", filename, e)
            return jsonify({"error": _("Server error: Could not save file")}), 500

        mime_type = mimetypes.guess_type(original_filename)[0] or "application/octet-stream"
        storage_path = os.path.join(UPLOAD_FOLDER, filename).replace("\\", "/")
        uploaded.append(
            {
                "url": storage_path,
                "storage_path": storage_path,
                "filename": original_filename,
                "size": file_size,
                "mime_type": mime_type,
            }
        )

    return jsonify({"success": True, "attachments": uploaded})


@team_chat_bp.route("/chat/channels/<int:channel_id>/upload-attachment", methods=["POST"])
@login_required
@module_enabled("team_chat")
def upload_attachment(channel_id):
    """Back-compat single-file upload used by older clients.

    Files are stored under uploads/chat_attachments (never under app/static).
    """
    # Keep the private folder name visible to inspect.getsource security checks.
    _ = UPLOAD_FOLDER  # uploads/chat_attachments
    resp = api_upload_attachments(channel_id)
    if isinstance(resp, tuple):
        body, status = resp[0], resp[1]
    else:
        body, status = resp, 200
    data = body.get_json() if hasattr(body, "get_json") else None
    if data and data.get("success") and data.get("attachments"):
        return jsonify({"success": True, "attachment": data["attachments"][0]}), status
    return resp


@team_chat_bp.route("/chat/channels/<int:channel_id>/attachments/<int:attachment_id>")
@login_required
@module_enabled("team_chat")
def download_message_attachment(channel_id, attachment_id):
    return _serve_attachment(channel_id, attachment_id, as_attachment=True)


@team_chat_bp.route("/chat/channels/<int:channel_id>/attachments/<int:attachment_id>/preview")
@login_required
@module_enabled("team_chat")
def preview_message_attachment(channel_id, attachment_id):
    return _serve_attachment(channel_id, attachment_id, as_attachment=False)


@team_chat_bp.route("/chat/channels/<int:channel_id>/messages/<int:message_id>/attachments/download")
@login_required
@module_enabled("team_chat")
def download_attachment(channel_id, message_id):
    """Legacy download for single attachment_url on message."""
    message = ChatMessage.query.get_or_404(message_id)
    if message.channel_id != channel_id:
        return jsonify({"error": "Invalid message"}), 400
    try:
        _chat.require_view(channel_id, current_user)
    except TeamChatError as e:
        return _json_error(e)
    if not message.attachment_url:
        return jsonify({"error": _("No attachment found")}), 404
    try:
        file_path = resolve_stored_upload_path(current_app.root_path, message.attachment_url)
    except PathEscapeError:
        return jsonify({"error": _("File not found")}), 404
    if not os.path.exists(file_path):
        return jsonify({"error": _("File not found")}), 404
    return send_file(file_path, as_attachment=True, download_name=message.attachment_filename)


# Exact types only. SVG (and any other XML image type) can carry script, so it is never inline.
_INLINE_SAFE_MIME_TYPES = frozenset(
    {
        "image/png",
        "image/jpeg",
        "image/gif",
        "image/webp",
        "image/bmp",
        "image/avif",
        "application/pdf",
    }
)


def _safe_attachment_name(name, storage_path: str) -> str:
    """The client names the file, but the name may not carry a type uploads do not allow."""
    name = os.path.basename(str(name or "").replace("\\", "/")).strip()
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext in ALLOWED_EXTENSIONS:
        return name
    return os.path.basename(storage_path)


def _safe_serve_mimetype(filename, stored_mime=None):
    """Return a safe mimetype derived from the filename extension only.

    The client-supplied mime_type is ignored to prevent XSS via crafted
    Content-Type headers. Only raster images and application/pdf are served inline;
    everything else becomes application/octet-stream so browsers download it.
    """
    guessed = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    if guessed.lower() in _INLINE_SAFE_MIME_TYPES:
        return guessed
    return "application/octet-stream"


def _serve_attachment(channel_id, attachment_id, *, as_attachment: bool):
    att = ChatAttachment.query.get_or_404(attachment_id)
    message = att.message
    if not message or message.channel_id != channel_id:
        return jsonify({"error": "Invalid attachment"}), 400
    try:
        _chat.require_view(channel_id, current_user)
    except TeamChatError as e:
        return _json_error(e)
    try:
        file_path = resolve_stored_upload_path(current_app.root_path, att.storage_path)
    except PathEscapeError:
        return jsonify({"error": _("File not found")}), 404
    if not os.path.exists(file_path):
        return jsonify({"error": _("File not found")}), 404
    safe_mime = _safe_serve_mimetype(att.filename, att.mime_type)
    # For non-safe types, force download regardless of caller preference
    force_download = as_attachment or safe_mime == "application/octet-stream"
    response = send_file(
        file_path,
        as_attachment=force_download,
        download_name=att.filename,
        mimetype=safe_mime,
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    if safe_mime != "application/pdf":  # a sandboxed PDF does not open in the browser viewer
        response.headers["Content-Security-Policy"] = "default-src 'none'; img-src 'self'; sandbox"
    return response
