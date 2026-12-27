"""Project/client assignment checks for time entries."""

from __future__ import annotations

from typing import Any, Dict, Optional


def deny_if_cannot_assign_time_entry(
    user_id: int,
    *,
    project_id: Optional[int] = None,
    client_id: Optional[int] = None,
    is_admin: bool = False,
) -> Optional[Dict[str, Any]]:
    """Return an error dict if *user_id* may not book time against the target.

    Admins skip the check. Missing project/client ids are left to the caller.
    """
    from app.models import User
    from app.utils.scope_filter import user_can_access_client, user_can_access_project

    if is_admin:
        return None
    user = User.query.get(user_id)
    if not user:
        return {"success": False, "message": "Access denied", "error": "access_denied"}
    if getattr(user, "is_admin", False):
        return None
    if project_id and not user_can_access_project(user, project_id):
        return {"success": False, "message": "Access denied", "error": "access_denied"}
    if client_id and not user_can_access_client(user, client_id):
        return {"success": False, "message": "Access denied", "error": "access_denied"}
    return None


def filter_time_entries_for_invoicing(user, entries):
    """Keep only time entries the invoice caller is allowed to bill."""
    from app.utils.scope_filter import user_can_access_client, user_can_access_project

    if not user:
        return []
    can_view_all = bool(
        getattr(user, "is_admin", False)
        or (callable(getattr(user, "has_permission", None)) and user.has_permission("view_all_time_entries"))
    )
    visible = []
    for entry in entries:
        if entry.project_id and not user_can_access_project(user, entry.project_id):
            continue
        client_id = getattr(entry, "client_id", None)
        if not entry.project_id and client_id and not user_can_access_client(user, client_id):
            continue
        if not can_view_all and entry.user_id != user.id:
            continue
        visible.append(entry)
    return visible
