"""Tests for Dexxter file-export connector sync + metadata."""

from __future__ import annotations

import os
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from app.integrations.dexxter import DexxterConnector
from app.utils.dexxter_export import is_dexxter_exported


@pytest.fixture
def dexxter_integration(tmp_path):
    integration = SimpleNamespace(
        id=1,
        provider="dexxter",
        config={
            "include_ubl": False,
            "include_previously_exported": False,
        },
        is_active=True,
    )
    return integration


def _fake_invoice(**overrides):
    data = dict(
        id=10,
        invoice_number="TT-100",
        printed_number=None,
        issue_date=date(2026, 1, 15),
        client_name="Client SA",
        client_email="c@example.com",
        client_address="Street 1",
        currency_code="EUR",
        subtotal=Decimal("50.00"),
        tax_rate=Decimal("21.00"),
        tax_amount=Decimal("10.50"),
        total_amount=Decimal("60.50"),
        status="sent",
        client=SimpleNamespace(vat_id="BE0999999999", name="Client SA", address="Street 1", email="c@example.com"),
        buyer_snapshot=None,
        integration_metadata=None,
        items=SimpleNamespace(all=lambda: []),
        extra_goods=SimpleNamespace(all=lambda: []),
        expenses=SimpleNamespace(all=lambda: []),
    )
    data.update(overrides)
    return SimpleNamespace(**data)


def test_sync_writes_zip_and_marks_metadata(app, dexxter_integration, tmp_path):
    inv = _fake_invoice()
    already = _fake_invoice(
        id=11,
        invoice_number="TT-OLD",
        integration_metadata={"dexxter": {"exported_at": "2026-01-01T00:00:00Z", "batch": "old", "filename": "x.pdf"}},
    )

    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()

    with app.app_context():
        app.config["UPLOAD_FOLDER"] = str(upload_dir)
        connector = DexxterConnector(dexxter_integration, credentials=None)

        with (
            patch("app.models.Invoice") as InvoiceMock,
            patch.object(connector, "_generate_pdf_bytes", return_value=b"%PDF-1.4"),
            patch("app.db.session") as session_mock,
        ):
            q = MagicMock()
            q.filter.return_value = q
            q.order_by.return_value = q
            q.limit.return_value = q
            q.all.return_value = [inv, already]
            InvoiceMock.query = q

            result = connector.sync_data()

        assert result["success"] is True
        assert result["synced"] == 1
        assert result["filename"].endswith(".zip")
        assert os.path.isfile(result["path"])
        assert is_dexxter_exported(inv)
        assert dexxter_integration.config["last_export_path"] == result["path"]
        assert dexxter_integration.config["last_export_count"] == 1
        session_mock.commit.assert_called()


def test_sync_respects_include_previously_exported(app, dexxter_integration, tmp_path):
    already = _fake_invoice(
        id=11,
        invoice_number="TT-OLD",
        integration_metadata={"dexxter": {"exported_at": "2026-01-01T00:00:00Z", "batch": "old", "filename": "x.pdf"}},
    )
    dexxter_integration.config["include_previously_exported"] = True
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir()

    with app.app_context():
        app.config["UPLOAD_FOLDER"] = str(upload_dir)
        connector = DexxterConnector(dexxter_integration, credentials=None)

        with (
            patch("app.models.Invoice") as InvoiceMock,
            patch.object(connector, "_generate_pdf_bytes", return_value=b"%PDF-1.4"),
            patch("app.db.session"),
        ):
            q = MagicMock()
            q.filter.return_value = q
            q.order_by.return_value = q
            q.limit.return_value = q
            q.all.return_value = [already]
            InvoiceMock.query = q

            result = connector.sync_data()

        assert result["success"] is True
        assert result["synced"] == 1


def test_connector_registered():
    from app.services.integration_service import IntegrationService

    # Ensure registry import side-effect ran
    import app.integrations.registry  # noqa: F401

    assert "dexxter" in IntegrationService._connector_registry
    cls = IntegrationService._connector_registry["dexxter"]
    assert cls.display_name == "Dexxter"
