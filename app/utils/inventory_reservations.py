"""Helpers for stock reservation lifecycle (quotes, invoices, expiry)."""

from __future__ import annotations

import os
from decimal import Decimal
from typing import List, Optional

from app import db
from app.models import StockReservation
from app.utils.config_manager import ConfigManager


def _inventory_flag(setting_key: str, default: bool = False) -> bool:
    """Truthy inventory setting via ConfigManager (Settings > env > default)."""
    value = ConfigManager.get_setting(setting_key, default)
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    return str(value).lower().strip() in ("true", "1", "yes", "on")


def inventory_auto_reserve_on_invoice_enabled() -> bool:
    return _inventory_flag("INVENTORY_AUTO_RESERVE_ON_INVOICE", False)


def inventory_require_approval_for_adjustments() -> bool:
    return _inventory_flag("INVENTORY_REQUIRE_APPROVAL_FOR_ADJUSTMENTS", False)


def user_can_approve_stock_adjustments(user) -> bool:
    if getattr(user, "is_admin", False):
        return True
    if hasattr(user, "has_permission") and user.has_permission("approve_stock_adjustments"):
        return True
    return False


def cancel_quote_stock_reservations(quote_id: int) -> int:
    """Cancel active quote reservations for a quote. Returns count cancelled."""
    reservations = StockReservation.query.filter_by(
        reservation_type="quote",
        reservation_id=quote_id,
        status="reserved",
    ).all()
    for reservation in reservations:
        reservation.cancel()
    return len(reservations)


def _find_invoice_reservation(
    invoice_id: int, stock_item_id: int, warehouse_id: int, *, status: str = "reserved"
) -> Optional[StockReservation]:
    return StockReservation.query.filter_by(
        stock_item_id=stock_item_id,
        warehouse_id=warehouse_id,
        reservation_type="invoice",
        reservation_id=invoice_id,
        status=status,
    ).first()


def cancel_invoice_stock_reservation(
    invoice_id: int,
    stock_item_id: Optional[int],
    warehouse_id: Optional[int],
) -> None:
    if not stock_item_id or not warehouse_id:
        return
    reservation = _find_invoice_reservation(invoice_id, stock_item_id, warehouse_id)
    if reservation:
        reservation.cancel()


def sync_invoice_line_reservation(
    invoice,
    item,
    *,
    reserved_by: Optional[int] = None,
    previous_stock_item_id: Optional[int] = None,
    previous_warehouse_id: Optional[int] = None,
) -> List[str]:
    """Create, update, or cancel an invoice line stock reservation when auto-reserve is enabled."""
    warnings: List[str] = []
    if not inventory_auto_reserve_on_invoice_enabled():
        return warnings

    actor_id = reserved_by or getattr(invoice, "created_by", None)
    if actor_id is None:
        return warnings

    if (
        previous_stock_item_id
        and previous_warehouse_id
        and (
            previous_stock_item_id != item.stock_item_id
            or previous_warehouse_id != item.warehouse_id
        )
    ):
        cancel_invoice_stock_reservation(invoice.id, previous_stock_item_id, previous_warehouse_id)

    if not (item.is_stock_item and item.stock_item_id and item.warehouse_id):
        cancel_invoice_stock_reservation(invoice.id, previous_stock_item_id, previous_warehouse_id)
        return warnings

    existing = _find_invoice_reservation(invoice.id, item.stock_item_id, item.warehouse_id)
    qty = Decimal(str(item.quantity or 0))
    if existing and existing.quantity == qty:
        return warnings
    if existing:
        existing.cancel()

    if qty <= 0:
        return warnings

    try:
        expires_in_days = ConfigManager.get_setting("INVENTORY_QUOTE_RESERVATION_EXPIRY_DAYS", 30)
        if expires_in_days is None:
            expires_in_days = int(os.getenv("INVENTORY_QUOTE_RESERVATION_EXPIRY_DAYS", "30"))
        StockReservation.create_reservation(
            stock_item_id=item.stock_item_id,
            warehouse_id=item.warehouse_id,
            quantity=qty,
            reservation_type="invoice",
            reservation_id=invoice.id,
            reserved_by=actor_id,
            expires_in_days=expires_in_days,
            notes=f"Invoice line {item.id}",
        )
    except ValueError as exc:
        warnings.append(f"Could not reserve stock for line {item.description}: {exc}")
    return warnings


def ensure_invoice_stock_reservations(invoice, *, reserved_by: Optional[int] = None) -> List[str]:
    """Ensure reservations exist for all stock lines on an invoice (idempotent)."""
    warnings: List[str] = []
    if not inventory_auto_reserve_on_invoice_enabled():
        return warnings
    for item in invoice.items:
        if item.is_stock_item and item.stock_item_id and item.warehouse_id:
            warnings.extend(sync_invoice_line_reservation(invoice, item, reserved_by=reserved_by))
    return warnings