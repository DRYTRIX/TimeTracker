"""
API v1 - Activity feed.
Routes under /api/v1/activities.
"""

from flask import Blueprint, g, jsonify, request

from app.models import Activity
from app.utils.api_auth import require_api_token

api_v1_activities_bp = Blueprint("api_v1_activities", __name__, url_prefix="/api/v1")


@api_v1_activities_bp.route("/activities", methods=["GET"])
@require_api_token("read:reports")
def list_activities():
    """List activities"""
    user_id = request.args.get("user_id", type=int)
    entity_type = request.args.get("entity_type")
    limit = request.args.get("limit", type=int) or 50
    # Non-admins may only read their own activity feed
    if not g.api_user.is_admin:
        user_id = g.api_user.id
    acts = Activity.get_recent(user_id=user_id, limit=limit, entity_type=entity_type)
    return jsonify({"activities": [a.to_dict() for a in acts]})
