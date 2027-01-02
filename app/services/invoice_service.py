"""
Service for invoice business logic.
"""

import logging
import os
import time
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Optional

from app import db
from app.constants import InvoiceStatus, PaymentStatus, WebhookEvent
from app.models import Invoice, InvoiceItem, TimeEntry
from app.repositories import InvoiceRepository, ProjectRepository
from app.utils.db import safe_commit
from app.utils.event_bus import emit_event
from app.utils.transactions import transactional

# Why a status change to Cancelled is refused for an invoice with payments
CURRENCY_HAS_PAYMENTS_MESSAGE = (
    "This invoice has a payment in %(currency)s, so its currency cannot change. Remove the payment first."
)
HAS_PAYMENTS_MESSAGE = "This invoice has payments. Use Correct → Credit note, or remove the payments first."


class InvoiceService:
    """Service for invoice operations"""

    def __init__(self):
        self.invoice_repo = InvoiceRepository()
        self.project_repo = ProjectRepository()

    @staticmethod
    def _resolve_currency_for_project(project) -> str:
        """Resolve invoice currency: client custom field → system settings → EUR."""
        from app.models import Settings

        client = getattr(project, "client_obj", None)
        if client and getattr(client, "custom_fields", None):
            currency = (client.custom_fields or {}).get("currency")
            if currency:
                return str(currency).upper()[:3]
        settings = Settings.get_settings()
        if settings and getattr(settings, "currency", None):
            return settings.currency
        return "EUR"

    @staticmethod
    def _resolve_tax_rate_for_project(project, issue_date: Optional[date] = None) -> Decimal:
        """Resolve tax rate: TaxRule (project → client) → project custom field → client custom field → 0."""
        from app.models import Settings
        from app.models.tax_rule import TaxRule

        today = issue_date or date.today()
        query = TaxRule.query.filter(TaxRule.active == True)
        query = query.filter(
            (TaxRule.start_date.is_(None) | (TaxRule.start_date <= today)),
            (TaxRule.end_date.is_(None) | (TaxRule.end_date >= today)),
        )
        candidates = []
        if project and getattr(project, "id", None):
            candidates = query.filter(TaxRule.project_id == project.id).all()
        if not candidates and project and getattr(project, "client_id", None):
            candidates = query.filter(TaxRule.client_id == project.client_id).all()
        if candidates:
            candidates.sort(key=lambda r: float(r.rate_percent), reverse=True)
            return Decimal(str(candidates[0].rate_percent))

        if project and getattr(project, "custom_fields", None):
            project_tax = (project.custom_fields or {}).get("tax_rate")
            if project_tax is not None and str(project_tax).strip() != "":
                return Decimal(str(project_tax))

        client = getattr(project, "client_obj", None) if project else None
        if client and getattr(client, "custom_fields", None):
            client_tax = (client.custom_fields or {}).get("default_tax_rate") or (client.custom_fields or {}).get(
                "tax_rate"
            )
            if client_tax is not None and str(client_tax).strip() != "":
                return Decimal(str(client_tax))

        settings = Settings.get_settings()
        if settings and getattr(settings, "company_tax_id", None):
            # No default tax rate on settings model; fall through to zero.
            pass
        return Decimal("0.00")

    def create_invoice_from_time_entries(
        self,
        project_id: int,
        time_entry_ids: List[int],
        created_by: int,
        issue_date: Optional[date] = None,
        due_date: Optional[date] = None,
        include_expenses: bool = False,
        hours_layout: Optional[str] = None,
        line_template: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Create an invoice from time entries.

        ``hours_layout`` and ``line_template`` say how the hours become lines; by default the
        project's last ones, else the global grouping setting.

        Returns:
            dict with 'success', 'message', and 'invoice' keys
        """
        t0 = time.monotonic()
        # Validate project
        project = self.project_repo.get_by_id(project_id)
        if not project:
            return {"success": False, "message": "Invalid project", "error": "invalid_project"}

        from app.models import User
        from app.utils.scope_filter import user_can_access_project
        from app.utils.time_entry_access import filter_time_entries_for_invoicing

        caller = User.query.get(created_by)
        if not caller or not user_can_access_project(caller, project_id):
            return {"success": False, "message": "Permission denied", "error": "forbidden"}

        # Get time entries
        entries = TimeEntry.query.filter(
            TimeEntry.id.in_(time_entry_ids), TimeEntry.project_id == project_id, TimeEntry.billable == True
        ).all()
        entries = filter_time_entries_for_invoicing(caller, entries)

        if not entries:
            return {"success": False, "message": "No billable time entries found", "error": "no_entries"}

        from app.services.invoice_time_service import InvoiceTimeService

        time_links = InvoiceTimeService()
        conflict = self._already_invoiced_result(time_links.find_conflicts(entries))
        if conflict:
            return conflict

        # Same set the picker offers: running entries and entries marked paid outside an invoice are left out
        eligible = time_links.eligible_entry_ids(
            None, [e.id for e in entries], project_id=project_id, client_id=project.client_id
        )
        entries = [e for e in entries if e.id in eligible]
        if not entries:
            return {"success": False, "message": "No billable time entries found", "error": "no_entries"}

        # Generate invoice number
        invoice_number = self.invoice_repo.generate_invoice_number()

        # Totals are recomputed from the line items below (rate per entry)
        subtotal = Decimal("0.00")

        # Resolve tax rate and currency from project/client/settings
        resolved_issue_date = issue_date or date.today()
        tax_rate = self._resolve_tax_rate_for_project(project, resolved_issue_date)
        currency_code = self._resolve_currency_for_project(project)
        tax_amount = subtotal * (tax_rate / 100)
        total_amount = subtotal + tax_amount

        # Create invoice
        invoice = self.invoice_repo.create(
            invoice_number=invoice_number,
            project_id=project_id,
            client_id=project.client_id,
            # Project.client is a string property; relationship is Project.client_obj
            client_name=(project.client_obj.name if getattr(project, "client_obj", None) else project.client) or "",
            issue_date=resolved_issue_date,
            due_date=due_date or date.today(),
            status=InvoiceStatus.DRAFT.value,
            subtotal=subtotal,
            tax_rate=tax_rate,
            tax_amount=tax_amount,
            total_amount=total_amount,
            currency_code=currency_code,
            created_by=created_by,
        )

        # Flush so the invoice receives its primary key before we build the
        # invoice items below — InvoiceItem.invoice_id is NOT NULL, and the
        # repository's create() only adds to the session without flushing.
        db.session.flush()

        # Create invoice items from time entries
        lines = time_links.add_entries(
            invoice, entries, hours_layout, line_template, created_by=created_by, project=project
        )

        grouped_entries = lines.items  # for telemetry line_item_count

        if include_expenses:
            from app.models import Expense
            from app.utils.invoice_currency import same_currency

            uninvoiced_expenses = Expense.get_uninvoiced_expenses(project_id=project_id)
            for expense in uninvoiced_expenses:
                # An expense in another currency stays unbilled: amounts are never converted
                if same_currency(expense.currency_code, invoice.currency_code):
                    expense.mark_as_invoiced(invoice.id)

        # Derive subtotal/tax/total from the persisted line items. Invoice.__init__
        # ignores subtotal/tax_amount/total_amount kwargs, so the values passed to
        # invoice_repo.create() above never stick; recompute from the items (whose
        # total_amount auto-computes from quantity * unit_price) as the source of
        # truth. Flush first so invoice.items reflects the rows just added.
        db.session.flush()
        invoice.calculate_totals()

        if not safe_commit("create_invoice", {"project_id": project_id, "created_by": created_by}):
            return {
                "success": False,
                "message": "Could not create invoice due to a database error",
                "error": "database_error",
            }

        # Emit domain event
        emit_event(
            WebhookEvent.INVOICE_CREATED.value,
            {"invoice_id": invoice.id, "project_id": project_id, "client_id": project.client_id},
        )

        from app.telemetry.otel_setup import business_span, record_invoice_created, record_invoice_duration_seconds

        line_item_count = len(grouped_entries)
        with business_span(
            "invoice.create",
            user_id=created_by,
            source="from_entries",
            line_item_count=line_item_count,
            time_entry_count=len(entries),
        ):
            pass
        record_invoice_created()
        record_invoice_duration_seconds(time.monotonic() - t0, "create")

        return {
            "success": True,
            "message": "Invoice created successfully",
            "invoice": invoice,
            "warnings": lines.warnings,
        }

    def create_invoice(
        self,
        project_id: int,
        client_id: int,
        client_name: str,
        due_date: date,
        created_by: int,
        invoice_number: Optional[str] = None,
        client_email: Optional[str] = None,
        client_address: Optional[str] = None,
        notes: Optional[str] = None,
        terms: Optional[str] = None,
        tax_rate: Optional[float] = None,
        currency_code: Optional[str] = None,
        issue_date: Optional[date] = None,
    ) -> Dict[str, Any]:
        """
        Create a new invoice.

        Returns:
            dict with 'success', 'message', and 'invoice' keys
        """
        t0 = time.monotonic()
        # Validate project
        project = self.project_repo.get_by_id(project_id)
        if not project:
            return {"success": False, "message": "Invalid project", "error": "invalid_project"}

        try:
            invoice = self._create_invoice_row(
                project_id=project_id,
                client_id=client_id,
                client_name=client_name,
                due_date=due_date,
                created_by=created_by,
                invoice_number=invoice_number,
                client_email=client_email,
                client_address=client_address,
                notes=notes,
                terms=terms,
                tax_rate=tax_rate,
                currency_code=currency_code,
                issue_date=issue_date,
            )
        except Exception:
            import logging

            from app.utils.error_handling import sanitize_log_value

            logging.getLogger(__name__).warning(
                "Invoice create failed for project_id=%s created_by=%s",
                sanitize_log_value(project_id),
                sanitize_log_value(created_by),
                exc_info=True,
            )
            # @transactional on _create_invoice_row should roll back; belt-and-suspenders:
            try:
                db.session.rollback()
            except Exception:
                logging.getLogger(__name__).debug("Rollback after invoice create failure also failed", exc_info=True)
            return {
                "success": False,
                "message": "Could not create invoice due to a database error",
                "error": "database_error",
            }

        # Emit domain event
        emit_event(
            WebhookEvent.INVOICE_CREATED.value,
            {"invoice_id": invoice.id, "project_id": project_id, "client_id": client_id},
        )

        # Notify client about new invoice
        if client_id:
            try:
                from app.services.client_notification_service import ClientNotificationService

                notification_service = ClientNotificationService()
                notification_service.notify_invoice_created(invoice.id, client_id)
            except Exception as e:
                import logging

                logger = logging.getLogger(__name__)
                logger.error(f"Failed to send client notification for invoice {invoice.id}: {e}", exc_info=True)

        from app.telemetry.otel_setup import business_span, record_invoice_created, record_invoice_duration_seconds

        with business_span(
            "invoice.create",
            user_id=created_by,
            source="api",
            has_tax=float(tax_rate or 0) > 0,
            has_notes=bool(notes),
        ):
            pass
        record_invoice_created()
        record_invoice_duration_seconds(time.monotonic() - t0, "create")

        return {"success": True, "message": "Invoice created successfully", "invoice": invoice}

    @transactional
    def _create_invoice_row(
        self,
        project_id: int,
        client_id: int,
        client_name: str,
        due_date: date,
        created_by: int,
        invoice_number: Optional[str] = None,
        client_email: Optional[str] = None,
        client_address: Optional[str] = None,
        notes: Optional[str] = None,
        terms: Optional[str] = None,
        tax_rate: Optional[float] = None,
        currency_code: Optional[str] = None,
        issue_date: Optional[date] = None,
    ):
        """Persist a new invoice row inside a single transaction (number allocate + insert)."""
        if not invoice_number:
            invoice_number = self.invoice_repo.generate_invoice_number()

        invoice = self.invoice_repo.create(
            invoice_number=invoice_number,
            project_id=project_id,
            client_id=client_id,
            client_name=client_name,
            due_date=due_date,
            created_by=created_by,
            client_email=client_email,
            client_address=client_address,
            notes=notes,
            terms=terms,
            tax_rate=Decimal(str(tax_rate)) if tax_rate else Decimal("0.00"),
            currency_code=currency_code or "EUR",
            issue_date=issue_date or date.today(),
            status=InvoiceStatus.DRAFT.value,
            subtotal=Decimal("0.00"),
            tax_amount=Decimal("0.00"),
            total_amount=Decimal("0.00"),
        )
        db.session.flush()
        return invoice

    def transition_status(
        self,
        invoice: Invoice,
        new_status: str,
        *,
        actor_id: Optional[int] = None,
        payment_reference: Optional[str] = None,
        force: bool = False,
        confirm_duplicate_printed: Optional[str] = None,
        rollback_on_number_error: bool = True,
    ) -> Dict[str, Any]:
        """
        Apply an allowed invoice status change and its side effects.

        Does not commit — callers own the transaction boundary.
        Leaving draft gives the invoice its number when its legal entity numbers by series (the
        ``before_flush`` hook in ``app.utils.billing_entities``). The session is flushed right after the
        status changes so a numbering error comes back here: ``success`` False, ``error``
        ``duplicate_printed_number`` (or another numbering code), ``number_error`` the exception; the session
        is rolled back (``rollback_on_number_error=False``: the caller rolls back its savepoint).
        ``confirm_duplicate_printed``: the printed number the person agreed to issue although the client
        already has it.
        A draft with an expense or a project cost in another currency stays a draft (also with *force*):
        ``error`` ``currency_mismatch``, ``message`` names them. It can still be cancelled.
        When *force* is True (e.g. full credit note cancel), skip the transition
        map but still apply side effects. Reverting a finalized invoice to
        draft/issued is never allowed, even with force.

        Returns:
            dict with success, previous_status, status, and optionally error,
            marked_count, warnings.
        """
        import os

        from app.services.invoice_time_service import (
            ISSUED_STATUSES,
            InvoiceTimeError,
            InvoiceTimeService,
            status_change_allowed,
        )

        if new_status == "void":
            new_status = "cancelled"

        previous_status = invoice.status
        prev = previous_status or "draft"

        if new_status == prev:
            return {
                "success": True,
                "previous_status": previous_status,
                "status": new_status,
                "marked_count": 0,
                "warnings": [],
            }

        # Once sent/paid/cancelled, the invoice should be treated as immutable (no reverting).
        if prev in {"sent", "paid", "overdue", "cancelled"} and new_status in {"draft", "issued"}:
            return {
                "success": False,
                "error": "cannot_revert",
                "message": "Cannot revert finalized invoice",
                "previous_status": previous_status,
                "status": previous_status,
            }

        if not force and not status_change_allowed(prev, new_status):
            return {
                "success": False,
                "error": "invalid_transition",
                "message": "Invalid status transition",
                "previous_status": previous_status,
                "status": previous_status,
            }

        # Money was received: cancelling would leave the payments with no invoice. A full credit note
        # (force) cancels it on purpose; anything else goes through Correct or removes the payments first.
        if not force and new_status == "cancelled":
            from app.services.invoice_correction_service import InvoiceCorrectionService

            if InvoiceCorrectionService.has_payments(invoice):
                return {
                    "success": False,
                    "error": "has_payments",
                    "message": HAS_PAYMENTS_MESSAGE,
                    "previous_status": previous_status,
                    "status": previous_status,
                }

        from app.utils import billing_entities as billing

        issuing = prev == "draft" and new_status not in ("draft", "cancelled")
        if issuing:
            refusal = self._currency_refusal(invoice)
            if refusal:
                return {**refusal, "previous_status": previous_status, "status": previous_status}
            if confirm_duplicate_printed:
                billing.set_confirmed_repeat(invoice, confirm_duplicate_printed)
            # A DRAFT-… draft no series numbers any more (the module was switched off): Settings number now
            billing.give_settings_number(invoice, new_status)

        # Freeze buyer contact details from the live client when leaving draft (PDF/email/e-invoice).
        if prev == "draft" and new_status != "draft":
            invoice.sync_client_snapshot_from_client()

        invoice.status = new_status

        if issuing and invoice.billing_entity_id and billing.numbering_on():
            number_error = billing.flush_status_change(rollback=rollback_on_number_error)
            if number_error is not None:
                if not rollback_on_number_error:
                    invoice.status = previous_status
                return {
                    "success": False,
                    "error": number_error.code,
                    "message": number_error.text(),
                    "number_error": number_error,
                    "previous_status": previous_status,
                    "status": previous_status,
                }
            self._log_repeated_printed_number(invoice, actor_id)

        try:
            InvoiceTimeService().on_status_change(invoice, previous_status)
        except InvoiceTimeError as exc:
            # Roll back the in-memory status so the session stays consistent for the caller.
            invoice.status = previous_status
            # The answer carries a code and a fixed text; the exception's own text goes to the log
            from app.utils.error_handling import sanitize_log_value

            logging.getLogger(__name__).warning(
                "Invoice %s: time entries refused the status change to %s",
                sanitize_log_value(invoice.id),
                sanitize_log_value(new_status),
                exc_info=True,
            )
            return {
                **self._invoice_time_error_payload(exc),
                "previous_status": previous_status,
                "status": previous_status,
            }

        # Leaving draft bills the time entries: issued, sent, overdue, or paid (also by a payment that
        # covers a draft). Idempotent, so a later step (issued -> sent -> paid) changes nothing more.
        marked_count = 0
        if new_status in ISSUED_STATUSES:
            marked_count = self.mark_time_entries_as_paid(invoice)

        # Marking paid by hand settles the balance; a payment that got here already set it (maybe overpaid)
        if new_status == "paid" and invoice.payment_status not in ("fully_paid", "overpaid"):
            invoice.amount_paid = invoice.total_amount
            invoice.payment_status = "fully_paid"
            if not invoice.payment_date:
                invoice.payment_date = datetime.utcnow().date()
            if payment_reference:
                invoice.payment_reference = payment_reference

        warnings: List[str] = []
        reduce_on_sent = os.getenv("INVENTORY_REDUCE_ON_INVOICE_SENT", "true").lower() == "true"
        reduce_on_paid = os.getenv("INVENTORY_REDUCE_ON_INVOICE_PAID", "false").lower() == "true"
        should_reduce_stock = (new_status == "sent" and reduce_on_sent and previous_status != "sent") or (
            new_status == "paid" and reduce_on_paid and previous_status != "paid"
        )
        if should_reduce_stock:
            from app.utils.inventory_reservations import ensure_invoice_stock_reservations

            warnings.extend(ensure_invoice_stock_reservations(invoice, reserved_by=actor_id))
            warnings.extend(self._reduce_stock_for_invoice(invoice, actor_id=actor_id))

        return {
            "success": True,
            "previous_status": previous_status,
            "status": new_status,
            "marked_count": marked_count,
            "warnings": warnings,
            "invoice": invoice,
        }

    @staticmethod
    def _currency_refusal(invoice: Invoice) -> Optional[Dict[str, Any]]:
        """The failure to return when the draft has expenses or costs in another currency, else None."""
        from app.services.invoice_costs_service import CURRENCY_MISMATCH, InvoiceCostsService

        message = InvoiceCostsService().currency_refusal(invoice)
        return {"success": False, "error": CURRENCY_MISMATCH, "message": message} if message else None

    def issue_before_sending(
        self, invoice: Invoice, actor_id: Optional[int] = None, confirm_duplicate_printed: Optional[str] = None
    ) -> Optional[Dict[str, Any]]:
        """Issue a draft that is about to be sent and commit its number, before the PDF or e-invoice is built.

        Only for a draft its legal entity's series numbers (or one with a DRAFT- number): the email,
        Peppol and SDI then carry the real number, and a failed send leaves it issued with that number.
        Any draft with an expense or a project cost in another currency is refused (``currency_mismatch``).
        Returns None when there is nothing to do or it worked, else the failed ``transition_status`` result.
        """
        from app.utils import billing_entities as billing

        refusal = self._currency_refusal(invoice)
        if refusal:
            return refusal
        if not billing.number_before_sending(invoice):
            return None
        result = self.transition_status(
            invoice, "issued", actor_id=actor_id, confirm_duplicate_printed=confirm_duplicate_printed
        )
        if not result.get("success"):
            return result
        if not safe_commit("issue_invoice_before_sending", {"invoice_id": invoice.id}):
            return {
                "success": False,
                "error": "database_error",
                "message": "Could not issue the invoice due to a database error",
            }
        return None

    @staticmethod
    def _log_repeated_printed_number(invoice: Invoice, actor_id: Optional[int]) -> None:
        """Issued although the client already has this printed number: the person confirmed it; say who."""
        result = getattr(invoice, "_numbering_result", None) or {}
        repeated = result.get("repeated")
        if not repeated:
            return
        from app.models import User
        from app.models.audit_log import AuditLog

        user = db.session.get(User, actor_id) if actor_id else None
        who = (getattr(user, "display_name", None) or getattr(user, "username", None) or "") if user else ""
        AuditLog.log_change(
            user_id=actor_id,
            action="updated",
            entity_type="Invoice",
            entity_id=invoice.id,
            field_name="printed_number",
            new_value=result.get("printed"),
            entity_name=invoice.invoice_number,
            change_description=f"Printed number repeated, confirmed by {who or 'unknown user'}",
            entity_metadata={"repeats_invoice_id": repeated.get("id"), "repeats_invoice": repeated.get("number")},
        )

    def _reduce_stock_for_invoice(self, invoice: Invoice, *, actor_id: Optional[int] = None) -> List[str]:
        """Reduce inventory for stock line items and extra goods. Returns warning messages."""
        from app.models import StockMovement, StockReservation, Warehouse, WarehouseStock

        warnings: List[str] = []
        for item in invoice.items:
            if item.is_stock_item and item.stock_item_id and item.warehouse_id:
                try:
                    reservation = StockReservation.query.filter_by(
                        stock_item_id=item.stock_item_id,
                        warehouse_id=item.warehouse_id,
                        reservation_type="invoice",
                        reservation_id=invoice.id,
                        status="reserved",
                    ).first()
                    if reservation:
                        reservation.fulfill()
                    StockMovement.record_movement(
                        movement_type="sale",
                        stock_item_id=item.stock_item_id,
                        warehouse_id=item.warehouse_id,
                        quantity=-item.quantity,
                        moved_by=actor_id,
                        reference_type="invoice",
                        reference_id=invoice.id,
                        unit_cost=item.stock_item.default_cost if item.stock_item else None,
                        reason=f"Invoice {invoice.invoice_number}",
                        update_stock=True,
                    )
                except Exception as e:
                    warnings.append(f"Could not reduce stock for item {item.description}: {e}")

        for good in invoice.extra_goods:
            if not getattr(good, "stock_item_id", None):
                continue
            try:
                warehouse_id = None
                stock_row = (
                    WarehouseStock.query.filter_by(stock_item_id=good.stock_item_id)
                    .join(Warehouse)
                    .filter(Warehouse.is_active == True)  # noqa: E712
                    .order_by(WarehouseStock.quantity_on_hand.desc())
                    .first()
                )
                if stock_row:
                    warehouse_id = stock_row.warehouse_id
                else:
                    first_wh = Warehouse.query.filter_by(is_active=True).first()
                    warehouse_id = first_wh.id if first_wh else None
                if not warehouse_id:
                    continue
                StockMovement.record_movement(
                    movement_type="sale",
                    stock_item_id=good.stock_item_id,
                    warehouse_id=warehouse_id,
                    quantity=-Decimal(str(good.quantity or 0)),
                    moved_by=actor_id,
                    reference_type="invoice_extra_good",
                    reference_id=invoice.id,
                    unit_cost=good.stock_item.default_cost if good.stock_item else None,
                    reason=f"Invoice {invoice.invoice_number} extra good: {good.name}",
                    update_stock=True,
                )
            except Exception as e:
                warnings.append(f"Could not reduce stock for extra good {good.name}: {e}")

        return warnings

    def mark_as_sent(self, invoice_id: int) -> Dict[str, Any]:
        """Mark an invoice as sent and mark associated time entries as paid"""
        from app.models import Invoice

        invoice_before = self.invoice_repo.get_by_id(invoice_id)
        if not invoice_before:
            return {"success": False, "message": "Invoice not found", "error": "not_found"}

        sent_statuses = ("sent", "paid", "overdue", "issued")
        was_first_send = bool(
            invoice_before.status == "draft"
            and Invoice.query.filter(
                Invoice.created_by == invoice_before.created_by,
                Invoice.status.in_(sent_statuses),
            ).count()
            == 0
        )

        result = self.transition_status(invoice_before, "sent")
        if not result.get("success"):
            return {
                "success": False,
                "message": result.get("message") or "Could not mark invoice as sent",
                "error": result.get("error") or "invalid_transition",
            }

        invoice = result["invoice"]
        marked_count = result.get("marked_count") or 0

        if not safe_commit("mark_invoice_sent", {"invoice_id": invoice_id}):
            return {
                "success": False,
                "message": "Could not update invoice due to a database error",
                "error": "database_error",
            }

        message = "Invoice marked as sent"
        if marked_count > 0:
            message += f" ({marked_count} time entr{'y' if marked_count == 1 else 'ies'} marked as paid)"

        try:
            from app.utils.support_invoice_sent import queue_first_invoice_support_prompt

            queue_first_invoice_support_prompt(invoice.created_by, first_send=was_first_send)
        except Exception as exc:
            from flask import current_app

            current_app.logger.warning(
                "Invoice marked sent but support prompt queue failed for invoice %s: %s",
                invoice.id,
                exc,
                exc_info=True,
            )

        return {"success": True, "message": message, "invoice": invoice}

    def mark_as_paid(
        self,
        invoice_id: int,
        payment_date: Optional[date] = None,
        payment_method: Optional[str] = None,
        payment_reference: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Mark an invoice as paid"""
        current = self.invoice_repo.get_by_id(invoice_id)
        refusal = self._currency_refusal(current) if current else None
        if refusal:
            return refusal
        invoice = self.invoice_repo.mark_as_paid(
            invoice_id=invoice_id,
            payment_date=payment_date,
            payment_method=payment_method,
            payment_reference=payment_reference,
        )

        if not invoice:
            return {"success": False, "message": "Invoice not found", "error": "not_found"}
        from app.utils import billing_entities as billing

        number_error = billing.flush_status_change()
        if number_error is not None:
            return {"success": False, "message": billing.issue_error_text(number_error), "error": number_error.code}

        if not safe_commit("mark_invoice_paid", {"invoice_id": invoice_id}):
            return {
                "success": False,
                "message": "Could not update invoice due to a database error",
                "error": "database_error",
            }

        return {"success": True, "message": "Invoice marked as paid", "invoice": invoice}

    def mark_time_entries_as_paid(self, invoice: Invoice) -> int:
        """
        Mark all time entries associated with an invoice as paid.

        Args:
            invoice: The Invoice object

        Returns:
            Number of time entries marked as paid
        """
        from app.services.invoice_time_service import InvoiceTimeService

        # Entries on the invoice's lines (entries fully covered by prepaid hours have no line)
        time_entry_ids = set(InvoiceTimeService.invoice_entry_ids(invoice, with_line_only=True))

        if not time_entry_ids:
            return 0

        # Mark all time entries as paid
        entries = TimeEntry.query.filter(TimeEntry.id.in_(time_entry_ids)).all()
        marked_count = 0

        for entry in entries:
            if not entry.paid:
                entry.paid = True
                entry.invoice_number = invoice.invoice_number
                marked_count += 1

        return marked_count

    def update_invoice(self, invoice_id: int, user_id: int, **kwargs) -> Dict[str, Any]:
        """
        Update an invoice.

        Returns:
            dict with 'success', 'message', and 'invoice' keys
        """
        invoice = self.invoice_repo.get_by_id(invoice_id)
        if not invoice:
            return {"success": False, "message": "Invoice not found", "error": "not_found"}

        from app.models import User

        actor = User.query.get(user_id) if user_id else None
        is_admin = bool(actor and getattr(actor, "is_admin", False))
        if not self.user_can_access_invoice(invoice, user_id, is_admin):
            return {"success": False, "message": "Permission denied", "error": "forbidden"}

        if "currency_code" in kwargs and self.currency_locked(invoice, kwargs["currency_code"]):
            return {
                "success": False,
                "message": CURRENCY_HAS_PAYMENTS_MESSAGE % {"currency": invoice.currency_code},
                "error": "has_payments",
            }

        # Update fields. Drafts refresh name/email/address from the linked Client;
        # issued invoices keep their frozen snapshot (client_* kwargs are ignored when draft sync runs).
        if invoice.status == "draft":
            invoice.sync_client_snapshot_from_client()
        else:
            if "client_name" in kwargs:
                invoice.client_name = kwargs["client_name"]
            if "client_email" in kwargs:
                invoice.client_email = kwargs["client_email"]
            if "client_address" in kwargs:
                invoice.client_address = kwargs["client_address"]
        if "due_date" in kwargs:
            invoice.due_date = kwargs["due_date"]
        if "notes" in kwargs:
            invoice.notes = kwargs["notes"]
        if "terms" in kwargs:
            invoice.terms = kwargs["terms"]
        if "tax_rate" in kwargs:
            invoice.tax_rate = Decimal(str(kwargs["tax_rate"]))
        if "currency_code" in kwargs:
            invoice.currency_code = kwargs["currency_code"]
            if invoice.status == "draft":
                from app.services.invoice_costs_service import InvoiceCostsService

                InvoiceCostsService().sync_currency(invoice)
        # status transitions only when explicitly allowed (e.g. cancel soft-delete)
        previous_status = invoice.status
        if "status" in kwargs and kwargs.get("_allow_status"):
            result = self.transition_status(invoice, kwargs["status"], actor_id=user_id)
            if not result.get("success"):
                db.session.rollback()
                return {
                    "success": False,
                    "message": result.get("message") or "Invalid status transition",
                    "error": result.get("error") or "invalid_transition",
                }
            previous_status = result.get("previous_status", previous_status)

        if not safe_commit("update_invoice", {"invoice_id": invoice_id, "user_id": user_id}):
            return {
                "success": False,
                "message": "Could not update invoice due to a database error",
                "error": "database_error",
            }

        from app.utils.invoice_events import emit_invoice_event

        emit_invoice_event(WebhookEvent.INVOICE_UPDATED.value, invoice)
        if invoice.status == "sent" and previous_status != "sent":
            emit_invoice_event(WebhookEvent.INVOICE_SENT.value, invoice)

        return {"success": True, "message": "Invoice updated successfully", "invoice": invoice}

    @staticmethod
    def currency_locked(invoice: Invoice, currency_code: Optional[str]) -> bool:
        """Whether ``currency_code`` is another currency than the one the invoice was already paid in."""
        from app.services.invoice_correction_service import InvoiceCorrectionService

        new, current = ((code or "").strip().upper() for code in (currency_code, invoice.currency_code))
        return bool(current) and new != current and InvoiceCorrectionService.has_payments(invoice)

    def delete_invoice(self, invoice_id: int, user_id: int) -> Dict[str, Any]:
        """
        Delete (cancel) an invoice.

        Returns:
            dict with 'success' and 'message' keys
        """
        invoice = self.invoice_repo.get_by_id(invoice_id)
        if not invoice:
            return {"success": False, "message": "Invoice not found", "error": "not_found"}

        # Only allow deletion of draft invoices
        if invoice.status != InvoiceStatus.DRAFT.value:
            return {
                "success": False,
                "message": "Only draft invoices can be deleted",
                "error": "invalid_status",
            }

        invoice_number = invoice.invoice_number
        invoice.release_invoiced_costs_and_expenses()
        db.session.delete(invoice)

        if not safe_commit("delete_invoice", {"invoice_id": invoice_id, "user_id": user_id}):
            return {
                "success": False,
                "message": "Could not delete invoice due to a database error",
                "error": "database_error",
            }

        emit_event(
            WebhookEvent.INVOICE_DELETED.value,
            {"invoice_id": invoice_id, "invoice_number": invoice_number},
        )

        return {"success": True, "message": "Invoice deleted successfully"}

    def list_invoices(
        self,
        status: Optional[str] = None,
        payment_status: Optional[str] = None,
        search: Optional[str] = None,
        user_id: Optional[int] = None,
        is_admin: bool = False,
        page: int = 1,
        per_page: int = 50,
        project_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """
        List invoices with filtering.
        Uses eager loading to prevent N+1 queries.

        Args:
            status: Filter by invoice status
            payment_status: Filter by payment status
            search: Search in invoice number or client name
            user_id: User ID for filtering (non-admin users)
            is_admin: Whether user is admin
            project_id: Only invoices of this project

        Returns:
            dict with 'invoices', 'summary' keys
        """
        from datetime import date

        from sqlalchemy.orm import joinedload

        from app.utils.invoice_currency import single_currency_totals, sum_by_currency

        query = self.invoice_repo.query()

        # Eagerly load relations to prevent N+1
        query = query.options(joinedload(Invoice.project), joinedload(Invoice.client))

        # Permission filter - non-admins only see their invoices
        if not is_admin and user_id:
            query = query.filter(Invoice.created_by == user_id)

        # Apply filters
        if status:
            query = query.filter(Invoice.status == status)

        if payment_status:
            query = query.filter(Invoice.payment_status == payment_status)

        if search:
            from app.models import Client

            like = f"%{search}%"
            query = query.outerjoin(Client, Invoice.client_id == Client.id).filter(
                db.or_(
                    Invoice.invoice_number.ilike(like),
                    Invoice.printed_number.ilike(like),
                    Invoice.client_name.ilike(like),
                    Client.name.ilike(like),
                )
            )

        if project_id:
            query = query.filter(Invoice.project_id == project_id)

        # Order by creation date and paginate
        pagination = query.order_by(Invoice.created_at.desc()).paginate(page=page, per_page=per_page, error_out=False)
        invoices = pagination.items

        # Calculate overdue status
        today = date.today()
        for invoice in invoices:
            if (
                invoice.due_date
                and invoice.due_date < today
                and invoice.payment_status != "fully_paid"
                and invoice.status != "paid"
            ):
                invoice._is_overdue = True
            else:
                invoice._is_overdue = False

        # Calculate summary statistics
        if is_admin:
            all_invoices = Invoice.query.all()
        else:
            all_invoices = Invoice.query.filter_by(created_by=user_id).all() if user_id else []

        amounts = {
            "total_amount": lambda inv: inv.total_amount,
            "paid_amount": lambda inv: inv.amount_paid,
            "fully_paid_amount": lambda inv: inv.total_amount if inv.payment_status == "fully_paid" else 0,
            "partially_paid_amount": lambda inv: inv.amount_paid if inv.payment_status == "partially_paid" else 0,
            "overdue_amount": lambda inv: inv.outstanding_amount if inv.status == "overdue" else 0,
            "outstanding_amount": lambda inv: inv.total_amount - (inv.amount_paid or 0),
        }
        by_currency = sum_by_currency(all_invoices, amounts)
        summary = {
            "total_invoices": len(all_invoices),
            "by_currency": by_currency,
            # One number each only while all amounts are in one currency, else None
            **{
                name: None if amount is None else float(amount)
                for name, amount in single_currency_totals(by_currency, amounts).items()
            },
        }

        return {"invoices": invoices, "summary": summary, "pagination": pagination}

    def get_invoice_with_details(self, invoice_id: int) -> Optional[Invoice]:
        """
        Get invoice with all related data using eager loading.

        Args:
            invoice_id: The invoice ID

        Returns:
            Invoice with eagerly loaded relations, or None if not found
        """
        return self.invoice_repo.get_with_relations(invoice_id)

    def get_unbilled_data_for_invoice(self, invoice: Invoice) -> Dict[str, Any]:
        """
        Get unbilled time entries, costs, expenses, and extra goods for an invoice's project,
        plus grouped time entries and totals. Used by the generate-from-time view.

        Returns:
            dict with time_entries, grouped_time_entries, project_costs, expenses, extra_goods,
            total_available_* totals, prepaid_summary, prepaid_plan_hours, currency, diagnostics.
        """
        from app.models import Expense, ExtraGood, Project, ProjectCost, Settings

        project_id = invoice.project_id
        client_id = invoice.client_id

        from app.models import InvoiceTimeLink
        from app.services.invoice_time_service import InvoiceTimeService

        time_links = InvoiceTimeService()
        on_this_invoice = set(time_links.invoice_entry_ids(invoice))

        from sqlalchemy.orm import joinedload

        all_project_entries = (
            TimeEntry.query.options(joinedload(TimeEntry.user), joinedload(TimeEntry.task))
            .filter(TimeEntry.project_id == project_id)
            .order_by(TimeEntry.start_time.asc())
            .all()
        )

        still_running = [e for e in all_project_entries if e.end_time is None]
        not_billable = [e for e in all_project_entries if e.end_time is not None and not e.billable]
        billable_completed = [e for e in all_project_entries if e.end_time is not None and e.billable]

        # Entries of this project billed by any invoice: one query, limited to the project
        billed_anywhere = {
            row[0]
            for row in time_links.active_entry_ids_query()
            .join(TimeEntry, TimeEntry.id == InvoiceTimeLink.time_entry_id)
            .filter(TimeEntry.project_id == project_id)
            .all()
        }
        already_on_this_invoice = [e for e in billable_completed if e.id in on_this_invoice]
        already_on_other_invoice = [
            e for e in billable_completed if e.id in billed_anywhere and e.id not in on_this_invoice
        ]
        unbilled_entries = (
            time_links.unbilled_query([project_id])
            .options(joinedload(TimeEntry.user), joinedload(TimeEntry.task))
            .order_by(TimeEntry.start_time.asc())
            .all()
        )

        unbilled_costs = ProjectCost.get_uninvoiced_costs(invoice.project_id)
        unbilled_expenses = Expense.get_uninvoiced_expenses(project_id=invoice.project_id)
        project_goods = (
            ExtraGood.query.filter(
                ExtraGood.project_id == invoice.project_id,
                ExtraGood.invoice_id.is_(None),
                ExtraGood.billable == True,
            )
            .order_by(ExtraGood.created_at.desc())
            .all()
        )

        grouped_time_entries = []
        current_date = None
        current_bucket: Optional[Dict[str, Any]] = None
        for entry in unbilled_entries:
            entry_date = entry.start_time.date() if entry.start_time else None
            if entry_date != current_date:
                current_date = entry_date
                current_bucket = {"date": current_date, "entries": [], "total_hours": 0.0}
                grouped_time_entries.append(current_bucket)
            assert current_bucket is not None
            current_bucket["entries"].append(entry)
            current_bucket["total_hours"] += float(entry.duration_hours or 0)

        total_available_hours = sum(entry.duration_hours for entry in unbilled_entries)
        total_available_costs = sum(float(c.amount) for c in unbilled_costs)
        total_available_expenses = sum(float(e.total_amount) for e in unbilled_expenses)
        total_available_goods = sum(float(g.total_amount) for g in project_goods)

        other_project_unbilled_hours = 0.0
        other_project_names: List[str] = []
        if client_id and project_id:
            other_projects = Project.query.filter(Project.client_id == client_id, Project.id != project_id).all()
            for other_project in other_projects:
                unbilled_other = time_links.billable_unbilled([other_project.id])
                if unbilled_other:
                    other_project_unbilled_hours += sum(float(e.duration_hours or 0) for e in unbilled_other)
                    other_project_names.append(other_project.name)

        prepaid_summary = []
        prepaid_plan_hours = None
        if invoice.client and getattr(invoice.client, "prepaid_plan_enabled", False):
            from app.utils.prepaid_hours import PrepaidHoursAllocator

            allocator = PrepaidHoursAllocator(client=invoice.client)
            summaries = allocator.build_summary(unbilled_entries)
            for summary in summaries:
                allocation_month = summary.allocation_month
                prepaid_summary.append(
                    {
                        "allocation_month": allocation_month,
                        "allocation_month_label": allocation_month.strftime("%Y-%m-%d") if allocation_month else "",
                        "plan_hours": float(summary.plan_hours),
                        "consumed_hours": float(summary.consumed_hours),
                        "remaining_hours": float(summary.remaining_hours),
                    }
                )
            prepaid_plan_hours = float(getattr(invoice.client, "prepaid_hours_decimal", 0) or 0)

        settings = Settings.get_settings()
        currency = settings.currency if settings else "USD"
        invoice_group_time_entries = getattr(settings, "invoice_group_time_entries", True)

        diagnostics = {
            "still_running_count": len(still_running),
            "not_billable_count": len(not_billable),
            "already_on_this_invoice_count": len(already_on_this_invoice),
            "already_on_other_invoice_count": len(already_on_other_invoice),
            "other_project_unbilled_hours": other_project_unbilled_hours,
            "other_project_names": other_project_names,
        }

        pending_approval_entry_ids = self.pending_approval_entry_ids([e.id for e in unbilled_entries])
        warning = None
        if pending_approval_entry_ids:
            warning = (
                f"{len(pending_approval_entry_ids)} unbilled time "
                f"{'entry has' if len(pending_approval_entry_ids) == 1 else 'entries have'} "
                "pending approval and should be confirmed before invoicing."
            )

        return {
            "time_entries": unbilled_entries,
            "grouped_time_entries": grouped_time_entries,
            "project_costs": unbilled_costs,
            "expenses": unbilled_expenses,
            "extra_goods": project_goods,
            "total_available_hours": total_available_hours,
            "total_available_costs": total_available_costs,
            "total_available_expenses": total_available_expenses,
            "total_available_goods": total_available_goods,
            "prepaid_summary": prepaid_summary,
            "prepaid_plan_hours": prepaid_plan_hours,
            "currency": currency,
            "prepaid_reset_day": invoice.client.prepaid_reset_day if invoice.client else None,
            "diagnostics": diagnostics,
            "invoice_group_time_entries": invoice_group_time_entries,
            "pending_approval_entry_ids": pending_approval_entry_ids,
            "warning": warning,
        }

    @staticmethod
    def pending_approval_entry_ids(entry_ids: List[int]) -> List[int]:
        """Return time entry IDs that currently have a pending TimeEntryApproval."""
        if not entry_ids:
            return []
        from app.models.time_entry_approval import ApprovalStatus, TimeEntryApproval

        rows = (
            TimeEntryApproval.query.filter(
                TimeEntryApproval.time_entry_id.in_(entry_ids),
                TimeEntryApproval.status == ApprovalStatus.PENDING,
            )
            .with_entities(TimeEntryApproval.time_entry_id)
            .all()
        )
        return sorted({r[0] for r in rows})

    def _time_entry_hours_decimal(self, entry: TimeEntry) -> Decimal:
        if not entry.duration_seconds:
            return Decimal("0")
        return Decimal(str(entry.duration_seconds)) / Decimal("3600")

    @staticmethod
    def _already_invoiced_result(conflicts) -> Optional[Dict[str, Any]]:
        """Error result for time entries that another invoice already bills, or None."""
        if not conflicts:
            return None
        parts = [f"{entry.id} (invoice {other.invoice_number})" for entry, other in conflicts]
        return {
            "success": False,
            "message": "Time entries already invoiced: " + ", ".join(parts),
            "error": "already_invoiced",
            "time_entry_ids": [entry.id for entry, _other in conflicts],
        }

    @staticmethod
    def _invoice_time_error_payload(exc) -> Dict[str, Any]:
        """Client-safe failure dict from InvoiceTimeError attributes (never str(exc))."""
        from app.services.invoice_time_service import TimeEntriesNotBillableError, TimeEntryAlreadyInvoicedError

        code = getattr(exc, "code", "invoice_time_error")
        payload: Dict[str, Any] = {"success": False, "error": code}
        if isinstance(exc, TimeEntriesNotBillableError):
            reasons = dict(getattr(exc, "reasons", {}) or {})
            parts = [f"{entry_id} ({reason})" for entry_id, reason in sorted(reasons.items())]
            payload["reasons"] = reasons
            payload["message"] = "These time entries cannot be billed on this invoice: " + ", ".join(parts)
            return payload
        if isinstance(exc, TimeEntryAlreadyInvoicedError):
            entry_id = getattr(exc, "entry_id", None)
            invoice_number = getattr(exc, "invoice_number", None) or "another invoice"
            payload["message"] = f"Time entry {entry_id} is already on invoice {invoice_number}"
            if entry_id is not None:
                payload["time_entry_ids"] = [entry_id]
            return payload
        payload["message"] = "Could not update linked time entries"
        return payload

    def _client_unbilled_invoice_state(self, client_id: int) -> Dict[str, Any]:
        """
        Shared logic for preview and create: candidate entries, unbilled subset, grouping.

        Returns keys: ok (bool), error (optional str), blocked_reason (optional str),
        unbilled_entries (list), groups (dict project_id -> entries), projects_by_id, currency.
        """
        from app.models import Client, Project, Settings

        client = Client.query.get(client_id)
        if not client:
            return {"ok": False, "error": "not_found"}

        projects = Project.query.filter_by(client_id=client_id).all()
        projects_by_id = {p.id: p for p in projects}
        project_ids = list(projects_by_id.keys())

        from app.services.invoice_time_service import InvoiceTimeService

        unbilled = InvoiceTimeService().billable_unbilled(project_ids, client_id=client_id)

        orphans = [e for e in unbilled if e.project_id is None]
        if orphans:
            return {
                "ok": False,
                "error": "no_project_entries",
                "message": "Unbilled time without a project cannot be invoiced; assign a project first.",
                "unbilled_entries": [],
                "groups": {},
                "projects_by_id": projects_by_id,
                "currency": (Settings.get_settings().currency if Settings.get_settings() else "EUR"),
            }

        invoicable = [e for e in unbilled if e.project_id is not None]
        if not invoicable:
            settings = Settings.get_settings()
            return {
                "ok": False,
                "error": "no_unbilled_entries",
                "message": "No unbilled time entries for this client.",
                "unbilled_entries": [],
                "groups": {},
                "projects_by_id": projects_by_id,
                "currency": settings.currency if settings else "EUR",
            }

        groups: Dict[int, List[TimeEntry]] = {}
        for entry in invoicable:
            pid = entry.project_id
            groups.setdefault(pid, []).append(entry)

        settings = Settings.get_settings()
        currency = settings.currency if settings else "EUR"

        return {
            "ok": True,
            "unbilled_entries": invoicable,
            "groups": groups,
            "projects_by_id": projects_by_id,
            "currency": currency,
        }

    def get_client_unbilled_invoice_preview(self, client_id: int) -> Dict[str, Any]:
        """Summarize unbilled time for one client (matches create eligibility)."""
        state = self._client_unbilled_invoice_state(client_id)
        currency = state.get("currency") or "EUR"

        if state.get("error") == "not_found":
            return {
                "entry_count": 0,
                "total_hours": 0.0,
                "estimated_total": 0.0,
                "currency": currency,
                "blocked_reason": None,
            }

        if not state.get("ok"):
            br = "no_project" if state.get("error") == "no_project_entries" else None
            return {
                "entry_count": 0,
                "total_hours": 0.0,
                "estimated_total": 0.0,
                "currency": currency,
                "blocked_reason": br,
            }

        from app.services.invoice_time_service import InvoiceTimeService
        from app.utils.invoice_time_entry_items import LAYOUT_PROJECT, build_time_entry_lines

        time_links = InvoiceTimeService()
        entries: List[TimeEntry] = state["unbilled_entries"]
        groups: Dict[int, List[TimeEntry]] = state["groups"]
        projects_by_id = state["projects_by_id"]

        total_hours = sum(self._time_entry_hours_decimal(e) for e in entries)
        estimated = Decimal("0")
        rate_warnings: List[str] = []
        for pid, elist in groups.items():
            proj = projects_by_id.get(pid)
            if not proj:
                continue
            # Same lines create_client_unbilled_invoice builds; nothing is added to the session
            layout, template = time_links.resolve_layout(proj, fallback_layout=LAYOUT_PROJECT)
            lines = build_time_entry_lines(None, elist, layout=layout, template=template, project_name=proj.name)
            estimated += sum((item.line_net for item in lines.items), Decimal("0"))
            rate_warnings.extend(lines.warnings)

        pending_approval_entry_ids = self.pending_approval_entry_ids([e.id for e in entries])
        warning = None
        if pending_approval_entry_ids:
            warning = (
                f"{len(pending_approval_entry_ids)} unbilled time "
                f"{'entry has' if len(pending_approval_entry_ids) == 1 else 'entries have'} "
                "pending approval and should be confirmed before invoicing."
            )

        return {
            "entry_count": len(entries),
            "total_hours": float(total_hours),
            "estimated_total": float(estimated.quantize(Decimal("0.01"))),
            "currency": currency,
            "blocked_reason": None,
            "pending_approval_entry_ids": pending_approval_entry_ids,
            "warning": warning,
            "rate_warnings": rate_warnings,
        }

    def get_unbilled_report(
        self,
        *,
        client_id: Optional[int] = None,
        project_id: Optional[int] = None,
        start_dt: Optional[datetime] = None,
        end_dt: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """Unbilled hours and amount per project using invoice rate resolution."""
        from sqlalchemy.orm import joinedload

        from app.models import Project, RateOverride, Settings
        from app.services.invoice_time_service import InvoiceTimeService

        query = (
            InvoiceTimeService.unbilled_query()
            .options(joinedload(TimeEntry.project), joinedload(TimeEntry.user))
            .filter(TimeEntry.project_id.isnot(None))
        )
        if project_id:
            query = query.filter(TimeEntry.project_id == project_id)
        if client_id:
            query = query.filter(
                db.or_(
                    TimeEntry.client_id == client_id,
                    TimeEntry.project_id.in_(
                        db.session.query(Project.id).filter(Project.client_id == client_id).scalar_subquery()
                    ),
                )
            )
        if start_dt:
            query = query.filter(TimeEntry.start_time >= start_dt)
        if end_dt:
            query = query.filter(TimeEntry.start_time <= end_dt)

        entries = query.order_by(TimeEntry.start_time.asc()).all()
        if not entries:
            settings = Settings.get_settings()
            return {
                "projects": [],
                "total_hours": 0.0,
                "total_amount": 0.0,
                "currency": settings.currency if settings else "EUR",
                "pending_approval_entry_ids": [],
                "warning": None,
            }

        unbilled: List[TimeEntry] = entries

        projects_by_id: Dict[int, Any] = {}
        for entry in unbilled:
            if entry.project_id and entry.project_id not in projects_by_id:
                projects_by_id[entry.project_id] = entry.project

        by_project: Dict[int, List[TimeEntry]] = {}
        for entry in unbilled:
            by_project.setdefault(entry.project_id, []).append(entry)

        project_rows = []
        total_hours = Decimal("0")
        total_amount = Decimal("0")
        for pid, elist in sorted(by_project.items(), key=lambda x: x[0]):
            proj = projects_by_id.get(pid)
            hrs = sum((self._time_entry_hours_decimal(e) for e in elist), Decimal("0"))
            rate = RateOverride.resolve_rate(proj) if proj else Decimal("0")
            amount = (hrs * rate).quantize(Decimal("0.01"))
            total_hours += hrs
            total_amount += amount
            project_rows.append(
                {
                    "project_id": pid,
                    "project_name": proj.name if proj else None,
                    "client_id": proj.client_id if proj else None,
                    "entry_count": len(elist),
                    "hours": float(hrs),
                    "hourly_rate": float(rate),
                    "amount": float(amount),
                    "entry_ids": [e.id for e in elist],
                }
            )

        settings = Settings.get_settings()
        pending_approval_entry_ids = self.pending_approval_entry_ids([e.id for e in unbilled])
        warning = None
        if pending_approval_entry_ids:
            warning = (
                f"{len(pending_approval_entry_ids)} unbilled time "
                f"{'entry has' if len(pending_approval_entry_ids) == 1 else 'entries have'} "
                "pending approval and should be confirmed before invoicing."
            )

        return {
            "projects": project_rows,
            "total_hours": float(total_hours),
            "total_amount": float(total_amount.quantize(Decimal("0.01"))),
            "currency": settings.currency if settings else "EUR",
            "pending_approval_entry_ids": pending_approval_entry_ids,
            "warning": warning,
        }

    def create_client_unbilled_invoice(self, client_id: int, acting_user_id: int) -> Dict[str, Any]:
        """
        Create one draft invoice for all unbilled billable time for a client, grouped by project.

        Returns:
            success + invoice_id, invoice_number, total, item_count; or success False + error/message.
        """
        from app.models import Client, Settings
        from app.utils.invoice_time_entry_items import LAYOUT_PROJECT

        state = self._client_unbilled_invoice_state(client_id)
        if state.get("error") == "not_found":
            return {"success": False, "error": "not_found", "message": "Client not found"}

        if not state.get("ok"):
            err = state.get("error", "unknown")
            return {
                "success": False,
                "error": err,
                "message": state.get("message", "Cannot create invoice."),
            }

        groups: Dict[int, List[TimeEntry]] = state["groups"]
        projects_by_id = state["projects_by_id"]
        settings = Settings.get_settings()
        currency = state.get("currency") or (settings.currency if settings else "EUR")

        # Invoice.project_id: project with largest unbilled hours (tie: lowest id)
        best_pid = None
        best_hours = Decimal("-1")
        for pid, elist in groups.items():
            hrs = sum((self._time_entry_hours_decimal(e) for e in elist), start=Decimal(0))
            if hrs > best_hours or (hrs == best_hours and (best_pid is None or pid < best_pid)):
                best_hours = hrs
                best_pid = pid

        if best_pid is None:
            return {
                "success": False,
                "error": "no_unbilled_entries",
                "message": "No unbilled time entries for this client.",
            }

        client = Client.query.get(client_id)
        from app.utils.invoice_defaults import due_date_for, terms_for

        issue_date = date.today()
        # Due date and terms as on the client's latest invoice; notes differ per invoice, so none
        due_date = due_date_for(client_id, issue_date)
        invoice_number = self.invoice_repo.generate_invoice_number()

        client_name = client.name
        client_email = getattr(client, "email", None) or None
        client_address = getattr(client, "address", None) or None
        try:
            from app.models import Contact

            primary = Contact.get_primary_contact(client_id)
            if primary and primary.email:
                client_email = primary.email
        except Exception as exc:
            from flask import current_app

            current_app.logger.warning(
                "Could not resolve primary contact email for client %s: %s",
                client_id,
                exc,
                exc_info=True,
            )

        tax_rate = Decimal("0")
        notes = None
        terms = terms_for(client_id, settings=settings)
        template_id = getattr(settings, "default_invoice_template_id", None) if settings else None

        invoice = Invoice(
            invoice_number=invoice_number,
            project_id=best_pid,
            client_name=client_name,
            due_date=due_date,
            created_by=acting_user_id,
            client_id=client_id,
            client_email=client_email,
            client_address=client_address,
            issue_date=issue_date,
            status=InvoiceStatus.DRAFT.value,
            tax_rate=tax_rate,
            currency_code=currency,
            notes=notes,
            terms=terms,
        )
        if template_id:
            invoice.template_id = template_id

        db.session.add(invoice)
        db.session.flush()

        item_count = 0
        warnings: List[str] = []
        from app.services.invoice_time_service import InvoiceTimeError, InvoiceTimeService

        time_links = InvoiceTimeService()
        try:
            for pid in sorted(groups.keys()):
                proj = projects_by_id.get(pid)
                if not proj:
                    continue
                # Each project's hours as on its last invoice, else one line per project (split by rate).
                # A one-click invoice does not change the project's default.
                lines = time_links.add_entries(
                    invoice,
                    groups[pid],
                    created_by=acting_user_id,
                    project=proj,
                    remember=False,
                    fallback_layout=LAYOUT_PROJECT,
                )
                item_count += len(lines.items)
                warnings.extend(lines.warnings)
        except InvoiceTimeError as exc:
            db.session.rollback()
            from app.utils.error_handling import sanitize_log_value

            logging.getLogger(__name__).warning(
                "Invoice unbilled for client %s failed",
                sanitize_log_value(client_id),
                exc_info=True,
            )
            return self._invoice_time_error_payload(exc)

        invoice.calculate_totals()

        if not safe_commit(
            "create_client_unbilled_invoice", {"client_id": client_id, "acting_user_id": acting_user_id}
        ):
            return {
                "success": False,
                "error": "database_error",
                "message": "Could not create invoice due to a database error.",
            }

        emit_event(
            WebhookEvent.INVOICE_CREATED.value,
            {"invoice_id": invoice.id, "project_id": best_pid, "client_id": client_id, "source": "client_unbilled"},
        )

        return {
            "success": True,
            "invoice_id": invoice.id,
            "invoice_number": invoice.invoice_number,
            "total": float(invoice.total_amount),
            "item_count": item_count,
            "invoice": invoice,
            "warnings": warnings,
        }

    def user_can_access_invoice(self, invoice: Invoice, user_id: int, is_admin: bool) -> bool:
        """Return True if the user may read or modify the invoice."""
        return bool(is_admin or invoice.created_by == user_id)

    def get_invoice_detail(self, invoice_id: int, user_id: int, is_admin: bool) -> Dict[str, Any]:
        """Load invoice with line items and payments for API detail responses."""
        from sqlalchemy.orm import joinedload

        from app.models import Payment

        invoice = (
            Invoice.query.options(joinedload(Invoice.project), joinedload(Invoice.client))
            .filter_by(id=invoice_id)
            .first()
        )
        if not invoice:
            return {"success": False, "message": "Invoice not found", "error": "not_found"}
        if not self.user_can_access_invoice(invoice, user_id, is_admin):
            return {"success": False, "message": "Permission denied", "error": "forbidden"}

        detail = invoice.to_dict()
        detail["items"] = [item.to_dict() for item in invoice.items.all()]
        detail["payments"] = [
            p.to_dict() for p in invoice.payments.order_by(Payment.payment_date.desc(), Payment.created_at.desc()).all()
        ]
        if invoice.project:
            detail["project_name"] = invoice.project.name
        return {"success": True, "invoice": detail}

    def set_invoice_items(
        self,
        invoice_id: int,
        user_id: int,
        items: List[Dict[str, Any]],
        is_admin: bool = False,
    ) -> Dict[str, Any]:
        """Replace all line items on a draft invoice."""
        invoice = self.invoice_repo.get_by_id(invoice_id)
        if not invoice:
            return {"success": False, "message": "Invoice not found", "error": "not_found"}
        if not self.user_can_access_invoice(invoice, user_id, is_admin):
            return {"success": False, "message": "Permission denied", "error": "forbidden"}
        if invoice.status not in (InvoiceStatus.DRAFT.value, "draft"):
            return {
                "success": False,
                "message": "Only draft invoices can have line items edited",
                "error": "invalid_status",
            }

        from app.services.invoice_time_service import InvoiceTimeError, InvoiceTimeService, line_entry_ids

        time_links = InvoiceTimeService()
        # A line id may come once: a second row with it would bill the same costs or entries twice
        sent_ids = [str(row.get("id")) for row in items if row.get("id") not in (None, "")]
        if len(sent_ids) != len(set(sent_ids)):
            return {"success": False, "message": "A line id appears more than once", "error": "duplicate_line_id"}
        # Every listed time entry must be one this invoice may bill (as in the picker), on one line only
        try:
            time_links.check_line_entries(
                invoice,
                [line_entry_ids(row.get("time_entry_ids")) for row in items if (row.get("description") or "").strip()],
            )
        except InvoiceTimeError as exc:
            return self._invoice_time_error_payload(exc)

        # The lines are replaced: their links go, and come back for the time entries the new lines list.
        # A row may carry the id of the line it replaces; a time line whose description, quantity or
        # price changes is marked as edited by hand.
        previous_lines = time_links.snapshot_lines(invoice)
        previous_hours = time_links.detach_lines(invoice)
        from app.services.invoice_costs_service import InvoiceCostsService

        cost_lines = InvoiceCostsService.snapshot_cost_lines(invoice)
        invoice.items.delete()
        new_items: List[InvoiceItem] = []
        row_ids: List[Any] = []
        for idx, row in enumerate(items):
            description = time_links.normalize_description(row.get("description"))
            if not description:
                continue
            try:
                quantity = Decimal(str(row.get("quantity", 1)))
                unit_price = Decimal(str(row.get("unit_price", 0)))
            except (InvalidOperation, TypeError, ValueError):
                return {"success": False, "message": "Invalid quantity or unit_price", "error": "validation"}

            # Optional per-line fields
            _tax_rate = None
            if row.get("tax_rate") is not None:
                try:
                    _tax_rate = Decimal(str(row["tax_rate"]))
                except (InvalidOperation, TypeError, ValueError):
                    _tax_rate = None
            _vat_category = row.get("vat_category") or None
            try:
                _disc_pct = Decimal(str(row.get("discount_percent") or 0))
            except (InvalidOperation, TypeError, ValueError):
                _disc_pct = Decimal("0")
            try:
                _disc_amt = Decimal(str(row.get("discount_amount") or 0))
            except (InvalidOperation, TypeError, ValueError):
                _disc_amt = Decimal("0")
            try:
                _position = int(row.get("position", idx))
            except (TypeError, ValueError):
                _position = idx

            item = InvoiceItem(
                invoice_id=invoice.id,
                description=description,
                quantity=quantity,
                unit_price=unit_price,
                time_entry_ids=",".join(str(i) for i in line_entry_ids(row.get("time_entry_ids"))) or None,
                tax_rate=_tax_rate,
                vat_category=_vat_category,
                discount_percent=_disc_pct,
                discount_amount=_disc_amt,
                position=_position,
            )
            db.session.add(item)
            new_items.append(item)
            row_ids.append(row.get("id"))

        try:
            time_links.link_items(invoice, new_items, hours_by_entry=previous_hours, created_by=user_id)
        except InvoiceTimeError as exc:
            db.session.rollback()
            return self._invoice_time_error_payload(exc)
        for item, row_id in zip(new_items, row_ids):
            time_links.carry_line_state(previous_lines, item, row_id)
        # A row with the id of a cost line keeps its project costs; the costs of a line left out are unbilled
        InvoiceCostsService().carry_cost_lines(invoice, cost_lines, new_items, row_ids)
        # Entries no line keeps any more give back the prepaid hours they used on this draft
        time_links.release_dropped_prepaid(invoice, previous_hours.keys())

        invoice.calculate_totals()
        if not safe_commit("set_invoice_items", {"invoice_id": invoice_id, "user_id": user_id}):
            return {
                "success": False,
                "message": "Could not update invoice items due to a database error",
                "error": "database_error",
            }
        return {"success": True, "message": "Invoice items updated", "invoice": invoice}

    def add_time_entries_to_invoice(
        self,
        invoice_id: int,
        user_id: int,
        time_entry_ids: List[int],
        is_admin: bool = False,
        replace_existing: bool = True,
        group: Optional[bool] = None,
        hours_layout: Optional[str] = None,
        line_template: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Add line items from billable time entries to an existing invoice.

        ``hours_layout`` and ``line_template`` say how the hours become lines; by default the
        project's last ones (``group`` is the older switch: False means one line per entry).
        """
        from app.utils.invoice_time_entry_items import BillableTimeEntry, legacy_layout

        invoice = self.invoice_repo.get_by_id(invoice_id)
        if not invoice:
            return {"success": False, "message": "Invoice not found", "error": "not_found"}
        if not self.user_can_access_invoice(invoice, user_id, is_admin):
            return {"success": False, "message": "Permission denied", "error": "forbidden"}
        if invoice.status not in (InvoiceStatus.DRAFT.value, "draft"):
            return {
                "success": False,
                "message": "Time can only be added to draft invoices",
                "error": "invalid_status",
            }
        if not time_entry_ids:
            return {"success": False, "message": "No time entries provided", "error": "no_entries"}

        entries = TimeEntry.query.filter(
            TimeEntry.id.in_(time_entry_ids),
            TimeEntry.project_id == invoice.project_id,
            TimeEntry.billable == True,
        ).all()

        from app.models import User
        from app.utils.scope_filter import user_can_access_client, user_can_access_project
        from app.utils.time_entry_access import filter_time_entries_for_invoicing

        caller = User.query.get(user_id)
        if invoice.project_id and (not caller or not user_can_access_project(caller, invoice.project_id)):
            return {"success": False, "message": "Permission denied", "error": "forbidden"}
        if not invoice.project_id and invoice.client_id and not user_can_access_client(caller, invoice.client_id):
            return {"success": False, "message": "Permission denied", "error": "forbidden"}
        entries = filter_time_entries_for_invoicing(caller, entries)
        if not entries:
            return {"success": False, "message": "No billable time entries found", "error": "no_entries"}

        project = self.project_repo.get_by_id(invoice.project_id)
        if not project:
            return {"success": False, "message": "Invalid project", "error": "invalid_project"}

        from app.services.invoice_time_service import InvoiceTimeService

        time_links = InvoiceTimeService()
        # Same set the picker offers (decided before this invoice's own links are dropped)
        eligible = time_links.eligible_entry_ids(invoice, [e.id for e in entries])
        previous_hours: Dict[int, Decimal] = {}
        if replace_existing:
            # Only the lines go: entries covered by prepaid hours keep their link without a line,
            # in step with the prepaid ledger
            previous_hours = time_links.detach_lines(invoice)
            invoice.items.delete()

        # Entries on another invoice, or (when adding) already on a line of this one, are refused:
        # the same hours are never billed twice
        conflict = self._already_invoiced_result(time_links.find_conflicts(entries, invoice))
        if conflict:
            db.session.rollback()
            return conflict

        # Running entries and entries marked paid outside an invoice are left out
        entries = [e for e in entries if e.id in eligible]
        if not entries:
            db.session.rollback()
            return {"success": False, "message": "No billable time entries found", "error": "no_entries"}

        if hours_layout is None and group is not None:
            hours_layout = legacy_layout(group)
        # An entry that stays keeps the hours its old line billed: what prepaid hours did not cover.
        # Its full duration would bill the prepaid part a second time.
        to_bill = [
            BillableTimeEntry(entry=e, billable_hours=previous_hours[e.id]) if e.id in previous_hours else e
            for e in entries
        ]
        lines = time_links.add_entries(
            invoice,
            to_bill,
            hours_layout,
            line_template,
            hours_by_entry=previous_hours,
            created_by=user_id,
            project=project,
        )
        # Replaced lines: entries no new line keeps give back the prepaid hours they used on this draft
        time_links.release_dropped_prepaid(invoice, previous_hours.keys())

        invoice.calculate_totals()
        if not safe_commit("add_time_entries_to_invoice", {"invoice_id": invoice_id, "user_id": user_id}):
            return {
                "success": False,
                "message": "Could not generate items due to a database error",
                "error": "database_error",
            }
        return {
            "success": True,
            "message": "Invoice items generated from time entries",
            "invoice": invoice,
            "warnings": lines.warnings,
        }

    def generate_pdf_bytes(
        self,
        invoice_id: int,
        user_id: int,
        is_admin: bool,
        page_size: str = "A4",
    ) -> Dict[str, Any]:
        """Generate invoice PDF bytes for API download."""
        import io

        invoice = self.invoice_repo.get_by_id(invoice_id)
        if not invoice:
            return {"success": False, "message": "Invoice not found", "error": "not_found"}
        if not self.user_can_access_invoice(invoice, user_id, is_admin):
            return {"success": False, "message": "Permission denied", "error": "forbidden"}

        valid_sizes = ["A4", "Letter", "Legal", "A3", "A5", "Tabloid"]
        if page_size not in valid_sizes:
            page_size = "A4"

        # Eager-load dynamic relationships for PDF generator
        _ = invoice.items.all()
        _ = invoice.extra_goods.all() if hasattr(invoice, "extra_goods") else []
        if hasattr(invoice, "expenses"):
            _ = invoice.expenses.all() if hasattr(invoice.expenses, "all") else []

        try:
            from app.models import Settings
            from app.utils.invoice_pdf_postprocess import postprocess_invoice_pdf_bytes
            from app.utils.invoice_receipts import attach_invoice_files
            from app.utils.pdf_generator import InvoicePDFGenerator

            settings = Settings.get_settings()
            pdf_generator = InvoicePDFGenerator(invoice, settings=settings, page_size=page_size)
            pdf_bytes = pdf_generator.generate_pdf()
            # The receipts and bills the invoice is set to attach follow it in the same PDF
            pdf_bytes, _attached = attach_invoice_files(pdf_bytes, invoice, "api")
            pdf_bytes, embed_err, pdfa_err = postprocess_invoice_pdf_bytes(pdf_bytes, invoice, settings)
            if embed_err or pdfa_err:
                return {
                    "success": False,
                    "message": embed_err or pdfa_err or "PDF post-processing failed",
                    "error": "pdf_error",
                }
            filename = f"{invoice.invoice_number}.pdf"
            return {
                "success": True,
                "pdf_bytes": pdf_bytes,
                "filename": filename,
                "mimetype": "application/pdf",
            }
        except Exception as exc:
            try:
                from app.utils.invoice_receipts import attach_invoice_files
                from app.utils.pdf_generator_fallback import InvoicePDFGeneratorFallback

                fallback = InvoicePDFGeneratorFallback(invoice, page_size=page_size)
                pdf_bytes = fallback.generate_pdf()
                pdf_bytes, _attached = attach_invoice_files(pdf_bytes, invoice, "api")
                return {
                    "success": True,
                    "pdf_bytes": pdf_bytes,
                    "filename": f"{invoice.invoice_number}.pdf",
                    "mimetype": "application/pdf",
                }
            except Exception as fallback_exc:
                import logging

                logging.getLogger(__name__).warning(
                    "Invoice PDF fallback also failed (primary=%s): %s",
                    exc,
                    fallback_exc,
                    exc_info=True,
                )
                return {"success": False, "message": str(exc), "error": "pdf_error"}
