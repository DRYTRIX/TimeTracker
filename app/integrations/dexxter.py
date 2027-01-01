"""Dexxter accounting connector (file-based PDF/UBL ZIP export).

Dexxter (https://dexxter.be) has no public API. This connector builds a ZIP of
sales invoice PDFs (+ optional UBL) for manual upload under
Inkomsten → Verkoopfacturen → Factuur uploaden.
"""

from __future__ import annotations

import logging
import os
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from app.integrations.base import BaseConnector
from app.integrations.sync_config import EXPORTED_INVOICE_STATUSES
from app.utils.dexxter_export import (
    build_dexxter_zip,
    build_manifest_csv,
    invoice_base_filename,
    is_dexxter_exported,
    mark_dexxter_exported,
)

logger = logging.getLogger(__name__)

_FILE_TOKEN = "dexxter-file-export"


class DexxterConnector(BaseConnector):
    """File-based Dexxter export — ZIP of invoices for manual upload."""

    display_name = "Dexxter"
    description = "Export sales invoices as PDF (+ optional UBL) for upload into Dexxter"
    icon = "dexxter"

    @property
    def provider_name(self) -> str:
        return "dexxter"

    def get_authorization_url(self, redirect_uri: str, state: str = None) -> str:
        return redirect_uri or "/"

    def exchange_code_for_tokens(self, code: str, redirect_uri: str) -> Dict[str, Any]:
        return {
            "access_token": _FILE_TOKEN,
            "refresh_token": None,
            "expires_at": None,
            "token_type": "none",
        }

    def refresh_access_token(self) -> Dict[str, Any]:
        return {"access_token": _FILE_TOKEN, "expires_at": None}

    def test_connection(self) -> Dict[str, Any]:
        config = (self.integration.config if self.integration else {}) or {}
        include_ubl = config.get("include_ubl", True)
        return {
            "success": True,
            "message": (
                "Dexxter file export ready"
                + (" (PDF + UBL)" if include_ubl else " (PDF only)")
                + ". Use Sync Now to generate a ZIP, then upload PDFs in Dexxter."
            ),
        }

    def get_config_schema(self) -> Dict[str, Any]:
        return {
            "fields": [
                {
                    "name": "include_ubl",
                    "type": "boolean",
                    "label": "Include UBL XML",
                    "default": True,
                    "description": "Add Peppol BIS UBL XML alongside each PDF when possible",
                },
                {
                    "name": "include_previously_exported",
                    "type": "boolean",
                    "label": "Include previously exported",
                    "default": False,
                    "description": "Re-export invoices already marked as exported to Dexxter",
                },
            ],
            "required": [],
            "sections": [
                {
                    "title": "Export options",
                    "description": "Configure what Sync Now packs into the Dexxter ZIP",
                    "fields": ["include_ubl", "include_previously_exported"],
                }
            ],
            "sync_settings": {
                "enabled": True,
                "auto_sync": False,
                "sync_interval": "manual",
                "sync_direction": "timetracker_to_provider",
                "sync_items": ["invoices"],
            },
        }

    def sync_data(self, sync_type: str = "full") -> Dict[str, Any]:
        """Build a ZIP of sent, overdue and paid invoices and store it for download."""
        from sqlalchemy.orm.attributes import flag_modified

        from app import db
        from app.models import Invoice

        config = dict((self.integration.config if self.integration else {}) or {})
        include_ubl = config.get("include_ubl", True)
        if isinstance(include_ubl, str):
            include_ubl = include_ubl.lower() in ("1", "true", "yes", "on")
        include_prev = config.get("include_previously_exported", False)
        if isinstance(include_prev, str):
            include_prev = include_prev.lower() in ("1", "true", "yes", "on")

        invoices: List = (
            Invoice.query.filter(Invoice.status.in_(EXPORTED_INVOICE_STATUSES))
            .order_by(Invoice.issue_date.asc(), Invoice.id.asc())
            .limit(500)
            .all()
        )
        if not include_prev:
            invoices = [inv for inv in invoices if not is_dexxter_exported(inv)]

        if not invoices:
            return {
                "success": True,
                "synced": 0,
                "message": "No new sent, overdue or paid invoices to export for Dexxter",
            }

        batch = f"dexxter_export_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}"
        zip_entries: List[Tuple[str, bytes]] = []
        exported: List[Any] = []
        errors: List[str] = []

        for inv in invoices:
            base = invoice_base_filename(inv)
            pdf_name = f"{base}.pdf"
            try:
                pdf_bytes = self._generate_pdf_bytes(inv)
            except Exception as exc:
                logger.warning("Dexxter PDF failed for invoice %s: %s", getattr(inv, "id", "?"), exc)
                errors.append(f"{base}: PDF failed")
                continue

            zip_entries.append((pdf_name, pdf_bytes))

            if include_ubl:
                try:
                    ubl_xml = self._generate_ubl_xml(inv)
                    if ubl_xml:
                        zip_entries.append((f"{base}.xml", ubl_xml.encode("utf-8")))
                except Exception as exc:
                    logger.info(
                        "Dexxter UBL skipped for invoice %s: %s",
                        getattr(inv, "id", "?"),
                        type(exc).__name__,
                    )

            mark_dexxter_exported(inv, batch=batch, filename=pdf_name)
            if hasattr(inv, "_sa_instance_state"):
                flag_modified(inv, "integration_metadata")
            exported.append(inv)

        if not exported:
            return {
                "success": False,
                "synced": 0,
                "message": "Could not generate any invoice PDFs for Dexxter export"
                + (f" ({'; '.join(errors[:3])})" if errors else ""),
            }

        manifest = build_manifest_csv(exported)
        zip_bytes = build_dexxter_zip(zip_entries, manifest_csv=manifest)
        filename = f"{batch}.zip"
        export_path = self._write_export_file(filename, zip_bytes)

        if self.integration:
            cfg = dict(self.integration.config or {})
            cfg["last_export_filename"] = filename
            cfg["last_export_at"] = datetime.utcnow().isoformat() + "Z"
            cfg["last_export_path"] = export_path
            cfg["last_export_count"] = len(exported)
            cfg["last_export_batch"] = batch
            # Keep a short preview only (not the ZIP) for the UI
            cfg["last_export_preview"] = manifest[:2000]
            self.integration.config = cfg
            if hasattr(self.integration, "_sa_instance_state"):
                flag_modified(self.integration, "config")
            db.session.commit()

        msg = f"Generated Dexxter export with {len(exported)} invoice(s)"
        if errors:
            msg += f"; {len(errors)} skipped"
        return {
            "success": True,
            "synced": len(exported),
            "filename": filename,
            "path": export_path,
            "message": msg,
        }

    def _export_dir(self) -> str:
        from flask import current_app

        upload = current_app.config.get("UPLOAD_FOLDER") or "/data/uploads"
        path = os.path.join(upload, "integration_exports", "dexxter")
        os.makedirs(path, exist_ok=True)
        return path

    def _write_export_file(self, filename: str, content: bytes) -> str:
        path = os.path.join(self._export_dir(), filename)
        with open(path, "wb") as fh:
            fh.write(content)
        return path

    def _generate_pdf_bytes(self, invoice: Any) -> bytes:
        from app.models import Settings
        from app.utils.invoice_pdf_postprocess import postprocess_invoice_pdf_bytes
        from app.utils.invoice_receipts import attach_invoice_files
        from app.utils.pdf_generator import InvoicePDFGenerator

        # Eager-load relationships used by the PDF generator
        _ = invoice.items.all() if hasattr(invoice, "items") else []
        if hasattr(invoice, "extra_goods"):
            _ = invoice.extra_goods.all()
        if hasattr(invoice, "expenses") and hasattr(invoice.expenses, "all"):
            _ = invoice.expenses.all()

        settings = Settings.get_settings()
        try:
            pdf_generator = InvoicePDFGenerator(invoice, settings=settings, page_size="A4")
            pdf_bytes = pdf_generator.generate_pdf()
            pdf_bytes, _attached = attach_invoice_files(pdf_bytes, invoice, "dexxter")
            pdf_bytes, embed_err, pdfa_err = postprocess_invoice_pdf_bytes(pdf_bytes, invoice, settings)
            if embed_err or pdfa_err:
                raise RuntimeError(embed_err or pdfa_err)
            return pdf_bytes
        except Exception:
            from app.utils.pdf_generator_fallback import InvoicePDFGeneratorFallback

            fallback = InvoicePDFGeneratorFallback(invoice, page_size="A4")
            pdf_bytes = fallback.generate_pdf()
            pdf_bytes, _attached = attach_invoice_files(pdf_bytes, invoice, "dexxter")
            return pdf_bytes

    def _generate_ubl_xml(self, invoice: Any) -> Optional[str]:
        from app.integrations.peppol import PeppolParty, build_peppol_ubl_invoice_xml

        supplier = self._supplier_party()
        customer = self._customer_party(invoice)
        xml_str, _sha = build_peppol_ubl_invoice_xml(invoice=invoice, supplier=supplier, customer=customer)
        return xml_str

    def _supplier_party(self):
        from app.integrations.peppol import PeppolParty
        from app.models import Settings

        try:
            from app.services.peppol_service import PeppolService

            return PeppolService()._get_sender_party()
        except Exception:
            settings = Settings.get_settings()
            tax = (getattr(settings, "company_tax_id", None) or "").strip() or "UNKNOWN"
            return PeppolParty(
                endpoint_id=tax,
                endpoint_scheme_id="9925",
                name=(getattr(settings, "company_name", None) or "Company").strip(),
                tax_id=tax if tax != "UNKNOWN" else None,
                address_line=(getattr(settings, "company_address", None) or "").strip() or None,
                country_code=(getattr(settings, "company_country", None) or "BE").strip() or "BE",
                email=(getattr(settings, "company_email", None) or "").strip() or None,
            )

    def _customer_party(self, invoice: Any):
        from app.integrations.peppol import PeppolParty
        from app.utils.dexxter_export import client_vat_for_invoice

        try:
            from app.services.peppol_service import PeppolService

            party, _eid, _sid = PeppolService()._get_recipient_party(invoice)
            return party
        except Exception:
            vat = client_vat_for_invoice(invoice) or "UNKNOWN"
            client = getattr(invoice, "client", None)
            return PeppolParty(
                endpoint_id=vat,
                endpoint_scheme_id="0208",
                name=(getattr(invoice, "client_name", None) or getattr(client, "name", None) or "Customer").strip(),
                tax_id=vat if vat != "UNKNOWN" else None,
                address_line=(
                    getattr(invoice, "client_address", None) or getattr(client, "address", None) or ""
                ).strip()
                or None,
                country_code="BE",
                email=(getattr(invoice, "client_email", None) or getattr(client, "email", None) or "").strip() or None,
            )
