"""Dexxter sales-invoice export helpers (manifest CSV + ZIP pack).

Dexxter has no public API; users upload sales invoice PDFs under
Inkomsten → Verkoopfacturen → Factuur uploaden. This module builds a
ZIP of PDFs (optional UBL) plus a manifest CSV to speed bookkeeping entry.
"""

from __future__ import annotations

import csv
import io
import zipfile
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from app.utils.spreadsheet_safe import csv_dict_writer


def _money(value: Any) -> str:
    try:
        d = Decimal(str(value or 0)).quantize(Decimal("0.01"))
    except Exception:
        d = Decimal("0.00")
    return f"{d:.2f}"


def _safe_filename(text: Optional[str], fallback: str = "invoice") -> str:
    raw = (text or fallback).strip() or fallback
    cleaned = "".join(c if c.isalnum() or c in "-_." else "_" for c in raw)
    return cleaned[:80] or fallback


def client_vat_for_invoice(invoice: Any) -> str:
    """Best-effort VAT / tax id from client, buyer snapshot, or custom fields."""
    buyer = getattr(invoice, "buyer_snapshot", None) or {}
    if isinstance(buyer, dict):
        for key in ("vat_id", "vat_number", "tax_id", "enterprise_number"):
            val = (buyer.get(key) or "").strip() if isinstance(buyer.get(key), str) else buyer.get(key)
            if val:
                return str(val).strip()

    client = getattr(invoice, "client", None)
    if client is not None:
        vat = getattr(client, "vat_id", None)
        if vat:
            return str(vat).strip()
        get_cf = getattr(client, "get_custom_field", None)
        if callable(get_cf):
            for key in ("vat_id", "tax_id", "vat_number"):
                val = (get_cf(key, "") or "").strip()
                if val:
                    return val
    return ""


def manifest_row_for_invoice(invoice: Any) -> Dict[str, str]:
    """One CSV row summarizing an invoice for Dexxter re-entry."""
    issue = getattr(invoice, "issue_date", None)
    if isinstance(issue, datetime):
        issue_s = issue.date().isoformat()
    elif isinstance(issue, date):
        issue_s = issue.isoformat()
    else:
        issue_s = ""

    number = (
        getattr(invoice, "printed_number", None)
        or getattr(invoice, "invoice_number", None)
        or str(getattr(invoice, "id", ""))
    )
    return {
        "invoice_number": str(number),
        "issue_date": issue_s,
        "client_name": str(getattr(invoice, "client_name", "") or ""),
        "client_vat": client_vat_for_invoice(invoice),
        "currency": str(getattr(invoice, "currency_code", None) or "EUR"),
        "net": _money(getattr(invoice, "subtotal", 0)),
        "tax_rate": _money(getattr(invoice, "tax_rate", 0)),
        "tax_amount": _money(getattr(invoice, "tax_amount", 0)),
        "gross": _money(getattr(invoice, "total_amount", 0)),
        "status": str(getattr(invoice, "status", "") or ""),
    }


def build_manifest_csv(invoices: Iterable[Any]) -> str:
    """Build UTF-8 CSV (with BOM-friendly header) for Dexxter field entry."""
    fieldnames = [
        "invoice_number",
        "issue_date",
        "client_name",
        "client_vat",
        "currency",
        "net",
        "tax_rate",
        "tax_amount",
        "gross",
        "status",
    ]
    buf = io.StringIO()
    writer = csv_dict_writer(buf, fieldnames=fieldnames, delimiter=";")
    writer.writeheader()
    for inv in invoices:
        writer.writerow(manifest_row_for_invoice(inv))
    return buf.getvalue()


def build_dexxter_zip(
    entries: Sequence[Tuple[str, bytes]],
    *,
    manifest_csv: str,
) -> bytes:
    """
    Pack invoice files + manifest into a ZIP.

    Args:
        entries: sequence of (filename_inside_zip, file_bytes)
        manifest_csv: CSV text for manifest.csv
    """
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("manifest.csv", manifest_csv.encode("utf-8"))
        for name, content in entries:
            if not name or content is None:
                continue
            zf.writestr(name, content)
    return buf.getvalue()


def invoice_base_filename(invoice: Any) -> str:
    number = (
        getattr(invoice, "printed_number", None)
        or getattr(invoice, "invoice_number", None)
        or str(getattr(invoice, "id", "invoice"))
    )
    return _safe_filename(str(number))


def is_dexxter_exported(invoice: Any) -> bool:
    meta = getattr(invoice, "integration_metadata", None) or {}
    if not isinstance(meta, dict):
        return False
    dexxter = meta.get("dexxter") or {}
    return bool(isinstance(dexxter, dict) and dexxter.get("exported_at"))


def mark_dexxter_exported(
    invoice: Any,
    *,
    batch: str,
    filename: str,
    exported_at: Optional[str] = None,
) -> Dict[str, Any]:
    """Update invoice.integration_metadata with Dexxter export markers; return new meta."""
    meta = dict(getattr(invoice, "integration_metadata", None) or {})
    stamp = exported_at or datetime.utcnow().isoformat() + "Z"
    meta["dexxter"] = {
        "exported_at": stamp,
        "batch": batch,
        "filename": filename,
    }
    invoice.integration_metadata = meta
    return meta
