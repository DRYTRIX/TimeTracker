"""Role checks for REST API v1.

Token scopes limit a credential. They do not grant a user rights their role lacks.
"""

from __future__ import annotations

from functools import wraps
from typing import Optional, Tuple

from flask import g, jsonify

INVENTORY_WRITE_PERMISSIONS = (
    "manage_stock_items",
    "manage_warehouses",
    "manage_stock_movements",
    "transfer_stock",
    "manage_suppliers",
    "manage_purchase_orders",
    "manage_stock_reservations",
)


def api_permission_denied(message: str = "Permission denied"):
    return (
        jsonify(
            {
                "error": "Permission denied",
                "message": message,
                "error_code": "forbidden",
            }
        ),
        403,
    )


def api_user_has_permission(user, *permissions: str) -> bool:
    if not user:
        return False
    if getattr(user, "is_admin", False):
        return True
    # Client portal accounts are customers. They never reach the staff pages these
    # permissions guard, whatever role they carry.
    if getattr(user, "portal_only", False):
        return False
    checker = getattr(user, "has_permission", None)
    if not callable(checker):
        return False
    return any(checker(name) for name in permissions)


def require_api_permission(*permissions: str):
    """Require the API user to be admin or hold any of the given role permissions."""

    def decorator(f):
        @wraps(f)
        def wrapped(*args, **kwargs):
            user = getattr(g, "api_user", None)
            if not api_user_has_permission(user, *permissions):
                return api_permission_denied()
            return f(*args, **kwargs)

        return wrapped

    return decorator


def require_inventory_api(*permissions: str):
    """Inventory module enabled, plus the same role permission the web UI uses."""

    def decorator(f):
        @wraps(f)
        def wrapped(*args, **kwargs):
            from app.routes.api_v1_common import _require_module_enabled_for_api

            blocked = _require_module_enabled_for_api("inventory")
            if blocked:
                return blocked
            user = getattr(g, "api_user", None)
            if not api_user_has_permission(user, *permissions):
                return api_permission_denied()
            return f(*args, **kwargs)

        return wrapped

    return decorator


def deny_unless_api_permission(*permissions: str) -> Optional[Tuple]:
    user = getattr(g, "api_user", None)
    if api_user_has_permission(user, *permissions):
        return None
    return api_permission_denied()
