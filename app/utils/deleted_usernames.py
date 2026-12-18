from datetime import datetime

from flask import current_app, has_app_context

from app import db
from app.models.deleted_username import DeletedUsername


def _normalize_username(username):
    return (username or "").strip().lower()


def get_configured_admin_usernames(config=None):
    """Return lowercased ADMIN_USERNAMES from config (or current app)."""
    if config is None:
        if not has_app_context():
            return ["admin"]
        config = current_app.config
    return [u.strip().lower() for u in (config.get("ADMIN_USERNAMES") or ["admin"]) if u and str(u).strip()]


def is_configured_admin_username(username, config=None):
    """Return True if username matches a configured ADMIN_USERNAMES entry."""
    normalized = _normalize_username(username)
    if not normalized:
        return False
    return normalized in get_configured_admin_usernames(config)


def claims_admin_username(new_username, current_username=None, config=None):
    """
    Return True if new_username would claim a reserved admin username.

    Same-name no-ops (already that username) are allowed so existing admins
    can be edited without changing the username field.
    """
    if not is_configured_admin_username(new_username, config=config):
        return False
    if current_username is not None and _normalize_username(current_username) == _normalize_username(new_username):
        return False
    return True


def is_username_reserved(username):
    """Return True if username was reserved when a user account was deleted."""
    normalized = _normalize_username(username)
    if not normalized:
        return False
    return DeletedUsername.query.filter_by(username=normalized).first() is not None


def reserve_deleted_username(username, deleted_by_user_id=None):
    """Record a username as reserved after admin deletion."""
    normalized = _normalize_username(username)
    if not normalized:
        return

    existing = DeletedUsername.query.filter_by(username=normalized).first()
    if existing:
        existing.deleted_at = datetime.utcnow()
        if deleted_by_user_id is not None:
            existing.deleted_by_user_id = deleted_by_user_id
        return

    db.session.add(
        DeletedUsername(
            username=normalized,
            deleted_at=datetime.utcnow(),
            deleted_by_user_id=deleted_by_user_id,
        )
    )
