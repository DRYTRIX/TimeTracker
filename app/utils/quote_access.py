"""Quote visibility helpers — align list/detail scope with edit capability."""

from __future__ import annotations

from typing import Any, Optional


def quote_list_scope_user_id(user: Any) -> Optional[int]:
    """Return user id to scope Quote queries, or None if the user may see all quotes.

    Non-admins normally see only quotes they created. Users with ``edit_quotes`` may
    edit any draft quote via URL; they must also see those quotes on list/detail views.
    """
    if getattr(user, "is_admin", False):
        return None
    hp = getattr(user, "has_permission", None)
    if callable(hp) and hp("edit_quotes"):
        return None
    return getattr(user, "id", None)


def user_can_access_quote_comments(user, quote) -> bool:
    """Authorize quote comments.

    Accepted quotes keep the project-scope boundary. Draft/sent quotes with no
    project fall back to quote ownership / edit-all-quotes scope. Missing
    project association is never treated as public access.
    """
    if not user or quote is None:
        return False
    if getattr(user, "is_admin", False):
        return True
    project_id = getattr(quote, "project_id", None)
    if project_id is not None:
        from app.utils.scope_filter import user_can_access_project

        return bool(user_can_access_project(user, project_id))
    scope_user = quote_list_scope_user_id(user)
    return scope_user is None or getattr(quote, "created_by", None) == scope_user
