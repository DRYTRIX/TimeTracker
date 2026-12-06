"""Unit tests for Dexxter export helpers (manifest + ZIP + metadata)."""

from __future__ import annotations

import zipfile
from datetime import date
from decimal import Decimal
from io import BytesIO
from types import SimpleNamespace

from app.utils.dexxter_export import (
    build_dexxter_zip,
    build_manifest_csv,
    invoice_base_filename,
    is_dexxter_exported,
    manifest_row_for_invoice,
    mark_dexxter_exported,
)


def _invoice(**overrides):
    base = dict(
        id=42,
        invoice_number="INV-2026-001",
        printed_number=None,
        issue_date=date(2026, 3, 1),
        client_name="Acme BV",
        currency_code="EUR",
        subtotal=Decimal("100.00"),
        tax_rate=Decimal("21.00"),
        tax_amount=Decimal("21.00"),
        total_amount=Decimal("121.00"),
        status="sent",
        client=SimpleNamespace(vat_id="BE0123456789"),
        buyer_snapshot=None,
        integration_metadata=None,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def test_manifest_row_includes_vat_and_amounts():
    row = manifest_row_for_invoice(_invoice())
    assert row["invoice_number"] == "INV-2026-001"
    assert row["issue_date"] == "2026-03-01"
    assert row["client_name"] == "Acme BV"
    assert row["client_vat"] == "BE0123456789"
    assert row["net"] == "100.00"
    assert row["tax_amount"] == "21.00"
    assert row["gross"] == "121.00"
    assert row["currency"] == "EUR"


def test_manifest_csv_has_header_and_rows():
    csv_text = build_manifest_csv([_invoice(), _invoice(invoice_number="INV-2", id=2)])
    lines = csv_text.strip().splitlines()
    assert lines[0].startswith("invoice_number;")
    assert "INV-2026-001" in lines[1]
    assert len(lines) == 3


def test_build_zip_contains_manifest_and_files():
    manifest = build_manifest_csv([_invoice()])
    raw = build_dexxter_zip(
        [("INV-2026-001.pdf", b"%PDF-fake"), ("INV-2026-001.xml", b"<Invoice/>")],
        manifest_csv=manifest,
    )
    with zipfile.ZipFile(BytesIO(raw)) as zf:
        names = set(zf.namelist())
        assert "manifest.csv" in names
        assert "INV-2026-001.pdf" in names
        assert "INV-2026-001.xml" in names
        assert zf.read("INV-2026-001.pdf") == b"%PDF-fake"


def test_mark_and_detect_exported():
    inv = _invoice()
    assert not is_dexxter_exported(inv)
    mark_dexxter_exported(inv, batch="dexxter_export_test", filename="INV-2026-001.pdf")
    assert is_dexxter_exported(inv)
    assert inv.integration_metadata["dexxter"]["batch"] == "dexxter_export_test"
    assert inv.integration_metadata["dexxter"]["filename"] == "INV-2026-001.pdf"


def test_invoice_base_filename_sanitizes():
    assert invoice_base_filename(_invoice(invoice_number="INV/2026 001")) == "INV_2026_001"
