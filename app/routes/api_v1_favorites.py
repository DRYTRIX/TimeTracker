"""
API v1 - User project favorites.
Routes under /api/v1/users/me/favorites/projects.
"""

from flask import Blueprint, g, jsonify, request

from app import db
from app.models import UserFavoriteProject
from app.utils.api_auth import require_api_token

api_v1_favorites_bp = Blueprint("api_v1_favorites", __name__, url_prefix="/api/v1")


@api_v1_favorites_bp.route("/users/me/favorites/projects", methods=["GET"])
@require_api_token("read:projects")
def list_favorite_projects():
    favs = UserFavoriteProject.query.filter_by(user_id=g.api_user.id).all()
    return jsonify({"favorites": [f.to_dict() for f in favs]})


@api_v1_favorites_bp.route("/users/me/favorites/projects", methods=["POST"])
@require_api_token("write:projects")
def add_favorite_project():
    data = request.get_json() or {}
    project_id = data.get("project_id")
    if not project_id:
        return jsonify({"error": "project_id is required"}), 400
    existing = UserFavoriteProject.query.filter_by(user_id=g.api_user.id, project_id=project_id).first()
    if existing:
        return jsonify({"message": "Already favorited", "favorite": existing.to_dict()}), 200
    fav = UserFavoriteProject(user_id=g.api_user.id, project_id=project_id)
    db.session.add(fav)
    db.session.commit()
    return jsonify({"message": "Project favorited successfully", "favorite": fav.to_dict()}), 201


@api_v1_favorites_bp.route("/users/me/favorites/projects/<int:project_id>", methods=["DELETE"])
@require_api_token("write:projects")
def remove_favorite_project(project_id):
    fav = UserFavoriteProject.query.filter_by(user_id=g.api_user.id, project_id=project_id).first_or_404()
    db.session.delete(fav)
    db.session.commit()
    return jsonify({"message": "Favorite removed successfully"})
