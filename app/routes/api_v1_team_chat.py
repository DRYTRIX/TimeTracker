"""API v1 - Team chat channels and messages."""

from flask import Blueprint, g, jsonify, request

from app.models.team_chat import ChatMessage
from app.services.team_chat_service import TeamChatError, TeamChatService
from app.utils.api_auth import require_api_token
from app.utils.api_responses import error_response, not_found_response, validation_error_response
from app.utils.attachment_url import sanitize_attachment_url

api_v1_team_chat_bp = Blueprint("api_v1_team_chat", __name__, url_prefix="/api/v1")
_chat = TeamChatService()


def _err(exc: TeamChatError):
    return error_response(exc.message, error_code=exc.error_code, status_code=exc.status_code)


@api_v1_team_chat_bp.route("/team-chat/channels", methods=["GET"])
@require_api_token("read:projects")
def list_channels():
    channels = _chat.list_sidebar(g.api_user)
    return jsonify({"channels": channels})


@api_v1_team_chat_bp.route("/team-chat/channels", methods=["POST"])
@require_api_token("write:projects")
def create_channel():
    data = request.get_json() or {}
    name = (data.get("name") or "").strip()
    if not name:
        return validation_error_response({"name": ["Required"]})
    try:
        channel = _chat.create_channel(
            name=name,
            created_by=g.api_user.id,
            description=(data.get("description") or None),
            channel_type=data.get("channel_type") or "public",
            project_id=data.get("project_id"),
            member_ids=data.get("member_ids") or [],
            topic=data.get("topic"),
        )
        return jsonify({"channel": _chat.serialize_channel(channel)}), 201
    except TeamChatError as e:
        return _err(e)


@api_v1_team_chat_bp.route("/team-chat/channels/<int:channel_id>/messages", methods=["GET"])
@require_api_token("read:projects")
def list_messages(channel_id):
    channel = _chat.get_channel(channel_id)
    if not channel:
        return not_found_response("Channel not found")
    if not _chat.user_can_access_channel(channel_id, g.api_user.id, is_admin=g.api_user.is_admin):
        return error_response("Access denied", error_code="forbidden", status_code=403)

    before_id = request.args.get("before_id", type=int)
    after_id = request.args.get("after_id", type=int)
    thread_root_id = request.args.get("thread_root_id", type=int)
    limit = request.args.get("limit", 50, type=int)
    messages = _chat.list_messages(
        channel_id,
        before_id=before_id,
        after_id=after_id,
        thread_root_id=thread_root_id,
        limit=limit or 50,
    )
    _chat.mark_messages_read(messages, g.api_user.id)
    return jsonify({"messages": [_chat.serialize_message(m, viewer_id=g.api_user.id) for m in messages]})


@api_v1_team_chat_bp.route("/team-chat/channels/<int:channel_id>/messages", methods=["POST"])
@require_api_token("write:projects")
def post_message(channel_id):
    channel = _chat.get_channel(channel_id)
    if not channel:
        return not_found_response("Channel not found")
    if not _chat.user_can_access_channel(channel_id, g.api_user.id, is_admin=g.api_user.is_admin):
        return error_response("Access denied", error_code="forbidden", status_code=403)
    if not _chat.can_post(g.api_user, channel):
        return error_response("Cannot post to this channel", error_code="forbidden", status_code=403)

    data = request.get_json() or {}
    text = (data.get("message") or "").strip()
    raw_attachment = data.get("attachment_url")
    attachment_url = sanitize_attachment_url(raw_attachment) if raw_attachment else None
    if raw_attachment and attachment_url is None:
        return validation_error_response({"attachment_url": ["Invalid or unsafe attachment path"]})
    if not text and not attachment_url:
        return validation_error_response({"message": ["Message cannot be empty"]})

    try:
        message = _chat.post_message(
            channel_id,
            g.api_user.id,
            message=text,
            message_type=data.get("message_type") or ("file" if attachment_url else "text"),
            reply_to_id=data.get("reply_to_id"),
            thread_root_id=data.get("thread_root_id"),
            attachment_url=attachment_url,
            attachment_filename=data.get("attachment_filename"),
            attachment_size=data.get("attachment_size"),
            meta=data.get("meta"),
        )
        if isinstance(message, dict):
            return jsonify({"ephemeral": True, "message": message}), 200
        return jsonify({"message": _chat.serialize_message(message, viewer_id=g.api_user.id)}), 201
    except TeamChatError as e:
        return _err(e)


@api_v1_team_chat_bp.route("/team-chat/messages/<int:message_id>", methods=["PATCH"])
@require_api_token("write:projects")
def edit_message(message_id):
    message = ChatMessage.query.get(message_id)
    if not message:
        return not_found_response("Message not found")
    if not _chat.user_can_access_channel(message.channel_id, g.api_user.id, is_admin=g.api_user.is_admin):
        return error_response("Access denied", error_code="forbidden", status_code=403)
    data = request.get_json() or {}
    try:
        message = _chat.edit_message(g.api_user, message, data.get("message") or "")
        return jsonify({"message": _chat.serialize_message(message, viewer_id=g.api_user.id)})
    except TeamChatError as e:
        return _err(e)


@api_v1_team_chat_bp.route("/team-chat/messages/<int:message_id>", methods=["DELETE"])
@require_api_token("write:projects")
def delete_message(message_id):
    message = ChatMessage.query.get(message_id)
    if not message:
        return not_found_response("Message not found")
    if not _chat.user_can_access_channel(message.channel_id, g.api_user.id, is_admin=g.api_user.is_admin):
        return error_response("Access denied", error_code="forbidden", status_code=403)
    try:
        _chat.delete_message(g.api_user, message)
        return jsonify({"success": True})
    except TeamChatError as e:
        return _err(e)


@api_v1_team_chat_bp.route("/team-chat/messages/<int:message_id>/react", methods=["POST"])
@require_api_token("write:projects")
def react_message(message_id):
    message = ChatMessage.query.get(message_id)
    if not message:
        return not_found_response("Message not found")
    if not _chat.user_can_access_channel(message.channel_id, g.api_user.id, is_admin=g.api_user.is_admin):
        return error_response("Access denied", error_code="forbidden", status_code=403)
    data = request.get_json() or {}
    try:
        reactions = _chat.toggle_reaction(g.api_user, message, data.get("emoji"))
        return jsonify({"success": True, "reactions": reactions})
    except TeamChatError as e:
        return _err(e)


@api_v1_team_chat_bp.route("/team-chat/channels/<int:channel_id>/read", methods=["POST"])
@require_api_token("write:projects")
def mark_read(channel_id):
    channel = _chat.get_channel(channel_id)
    if not channel:
        return not_found_response("Channel not found")
    if not _chat.user_can_access_channel(channel_id, g.api_user.id, is_admin=g.api_user.is_admin):
        return error_response("Access denied", error_code="forbidden", status_code=403)
    data = request.get_json() or {}
    try:
        membership = _chat.mark_read(g.api_user, channel, data.get("message_id"))
        return jsonify({"success": True, "membership": membership.to_dict()})
    except TeamChatError as e:
        return _err(e)


@api_v1_team_chat_bp.route("/team-chat/channels/<int:channel_id>/members", methods=["GET"])
@require_api_token("read:projects")
def list_members(channel_id):
    channel = _chat.get_channel(channel_id)
    if not channel:
        return not_found_response("Channel not found")
    if not _chat.user_can_access_channel(channel_id, g.api_user.id, is_admin=g.api_user.is_admin):
        return error_response("Access denied", error_code="forbidden", status_code=403)
    return jsonify({"members": _chat.list_members(channel)})


@api_v1_team_chat_bp.route("/team-chat/search", methods=["GET"])
@require_api_token("read:projects")
def search():
    results = _chat.search(
        g.api_user,
        request.args.get("q") or "",
        channel_id=request.args.get("channel_id", type=int),
        from_user=request.args.get("from_user", type=int),
        has_file=request.args.get("has_file") in ("1", "true", "yes"),
        limit=request.args.get("limit", 50, type=int) or 50,
    )
    return jsonify({"results": results})
