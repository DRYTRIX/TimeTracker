"""Shared sync configuration helpers for accounting connectors."""

from datetime import datetime, timedelta
from typing import Any, Dict, Optional

# Invoices that accounting exports include. A sent invoice past its due date
# becomes "overdue" and is still a receivable.
EXPORTED_INVOICE_STATUSES = ("sent", "overdue", "paid")


def export_enabled(config: Optional[Dict[str, Any]], provider: str) -> bool:
    """True when this connector should push data to the external system."""
    cfg = config or {}
    default = f"timetracker_to_{provider}"
    direction = cfg.get("sync_direction", default)
    return direction in (default, "bidirectional")


def should_sync_invoices(config: Optional[Dict[str, Any]], sync_type: str) -> bool:
    cfg = config or {}
    if cfg.get("sync_invoices") is False:
        return False
    items = cfg.get("sync_items") or []
    if items and "invoices" not in items:
        return False
    return sync_type in ("full", "invoices", "incremental")


def should_sync_expenses(config: Optional[Dict[str, Any]], sync_type: str, approved_only: bool = False) -> bool:
    cfg = config or {}
    if cfg.get("sync_expenses") is False:
        return False
    items = cfg.get("sync_items") or []
    if items and "expenses" not in items:
        return False
    return sync_type in ("full", "expenses", "incremental")


def should_sync_time_entries(config: Optional[Dict[str, Any]], sync_type: str) -> bool:
    cfg = config or {}
    if not cfg.get("sync_time_entries"):
        return False
    items = cfg.get("sync_items") or []
    if items and "time_entries" not in items and "time" not in items:
        # Allow when sync_time_entries flag is on even without sync_items list
        if items:
            return False
    return sync_type in ("full", "time_entries", "time", "incremental")


def sync_window_start(config: Optional[Dict[str, Any]], days: int = 90) -> datetime:
    """Return UTC datetime for incremental/full scan window."""
    cfg = config or {}
    window_days = int(cfg.get("sync_window_days") or days)
    return datetime.utcnow() - timedelta(days=window_days)
