"""
Service for payment business logic.
"""

from datetime import date
from decimal import Decimal
from typing import Any, Dict, List, Optional

from flask_babel import gettext as _

from app import db
from app.constants import WebhookEvent
from app.models import Invoice, Payment, PaymentTransaction
from app.repositories import InvoiceRepository, PaymentRepository
from app.utils.db import safe_commit
from app.utils.event_bus import emit_event


def _mark_paid_by_payments(invoice, actor_id=None) -> Optional[Dict[str, Any]]:
    """Payments cover the invoice in full: it becomes paid through ``transition_status``.

    That bills its time entries (a draft paid in full included). ``force`` because the status map has no
    draft or issued -> paid step for a manual change; a cancelled invoice keeps its status.
    Returns None, or the failure to return when the draft could not get its number (rolled back).
    """
    if invoice.status in ("paid", "cancelled"):
        return None
    from app.services import InvoiceService
    from app.utils import billing_entities as billing

    result = InvoiceService().transition_status(invoice, "paid", actor_id=actor_id, force=True)
    number_error = result.get("number_error")
    if number_error is not None:
        return {"success": False, "message": billing.issue_error_text(number_error), "error": number_error.code}
    return None


def payment_currency(currency: Optional[str], invoice: Invoice) -> str:
    """The code to compare and store: upper case, and the invoice's own when none is given."""
    return str(currency or "").strip().upper() or (invoice.currency_code or "EUR").strip().upper()


def payment_currency_error(invoice: Invoice, currency: Optional[str]) -> Optional[str]:
    """Why a payment in ``currency`` cannot count on the invoice, or None. Amounts are never converted."""
    expected, given = payment_currency(None, invoice), payment_currency(currency, invoice)
    if given == expected:
        return None
    return _(
        "The payment is in %(payment)s, but the invoice is in %(invoice)s. Enter the amount in %(invoice)s; "
        "the original amount can go in the notes.",
        payment=given,
        invoice=expected,
    )


def payment_update_error(payment: Payment, amount: Decimal, currency: Optional[str], status: str) -> Optional[str]:
    """Why a payment cannot be saved with these values, or None.

    A payment already stored in another currency keeps its notes editable and can be refunded, failed or set
    to pending. Its amount cannot change and it cannot become completed until it is in the invoice currency.
    """
    same_money = amount == payment.amount and payment_currency(currency, payment.invoice) == payment_currency(
        payment.currency, payment.invoice
    )
    if same_money and (status != "completed" or payment.status == "completed"):
        return None
    return payment_currency_error(payment.invoice, currency)


def gateway_refund_error(payment: Payment) -> Optional[str]:
    """Why the provider cannot refund this payment, or None: it returns money only in the currency it took."""
    taken = PaymentTransaction.query.filter_by(transaction_id=payment.gateway_transaction_id).first()
    if not taken or payment_currency(taken.currency, payment.invoice) == payment_currency(
        payment.currency, payment.invoice
    ):
        return None
    return _(
        "The provider took %(amount)s %(currency)s, but the payment is recorded in another currency. Refund it in "
        "your account at the provider, then change the status of this payment to refunded.",
        amount=taken.amount,
        currency=taken.currency,
    )


class PaymentService:
    """Service for payment operations"""

    def __init__(self):
        self.payment_repo = PaymentRepository()
        self.invoice_repo = InvoiceRepository()

    def create_payment(
        self,
        invoice_id: int,
        amount: Decimal,
        payment_date: date,
        received_by: int,
        currency: Optional[str] = None,
        method: Optional[str] = None,
        reference: Optional[str] = None,
        notes: Optional[str] = None,
        status: str = "completed",
        gateway_transaction_id: Optional[str] = None,
        gateway_fee: Optional[Decimal] = None,
        already_received: bool = False,
    ) -> Dict[str, Any]:
        """
        Create a new payment.

        A payment in another currency than the invoice is refused. With ``already_received`` (a payment
        provider has taken the money) it is kept as pending instead, so it is seen but not counted.

        Returns:
            dict with 'success', 'message', and 'payment' keys
        """
        # Validate invoice
        invoice = self.invoice_repo.get_by_id(invoice_id)
        if not invoice:
            return {"success": False, "message": "Invoice not found", "error": "invalid_invoice"}

        # A cancelled invoice has let go of its hours; a payment must not bring it back as paid
        if invoice.status == "cancelled":
            return {
                "success": False,
                "message": f"Invoice {invoice.invoice_number} is cancelled; payments cannot be recorded on it",
                "error": "invoice_cancelled",
            }

        # Validate amount
        if amount <= 0:
            return {"success": False, "message": "Amount must be greater than zero", "error": "invalid_amount"}

        currency_error = payment_currency_error(invoice, currency)
        if currency_error and not already_received:
            return {"success": False, "message": currency_error, "error": "currency_mismatch"}
        currency = payment_currency(currency, invoice)
        if currency_error:
            status = "pending"
            notes = currency_error

        # Create payment
        payment = self.payment_repo.create(
            invoice_id=invoice_id,
            amount=amount,
            currency=currency,
            payment_date=payment_date,
            method=method,
            reference=reference,
            notes=notes,
            status=status,
            received_by=received_by,
            gateway_transaction_id=gateway_transaction_id,
            gateway_fee=gateway_fee,
        )

        # Calculate net amount
        payment.calculate_net_amount()

        overpayment_warning = None
        outstanding = invoice.outstanding_amount
        if status == "completed" and amount > outstanding and outstanding >= 0:
            overpayment_warning = (
                f"Payment of {amount} exceeds outstanding amount of {outstanding}; invoice will be marked overpaid."
            )

        # Update invoice payment status if payment is completed
        if status == "completed":
            # Flush so the new payment is counted once by the total below, as
            # in update_payment/delete_payment; adding ``amount`` on top of an
            # autoflushed total counted it twice.
            db.session.flush()
            total_payments = self.payment_repo.get_total_for_invoice(invoice_id)
            invoice.amount_paid = total_payments
            invoice.update_payment_status()
            if invoice.payment_status in ("fully_paid", "overpaid"):
                # Through the status hook: a draft paid in full gets its time entries billed
                failed = _mark_paid_by_payments(invoice)
                if failed:
                    return failed

        if not safe_commit("create_payment", {"invoice_id": invoice_id, "received_by": received_by}):
            return {
                "success": False,
                "message": "Could not create payment due to a database error",
                "error": "database_error",
            }

        # Emit domain event
        emit_event("payment.created", {"payment_id": payment.id, "invoice_id": invoice_id, "amount": float(amount)})

        if status == "completed" and invoice.payment_status in ("fully_paid", "overpaid"):
            from app.utils.invoice_events import emit_invoice_event
            from app.utils.workflow_bridge import fire_invoice_paid_workflow

            emit_invoice_event(WebhookEvent.INVOICE_PAID.value, invoice, payment_id=payment.id)
            fire_invoice_paid_workflow(invoice, received_by)

        # Notify client about payment received
        if invoice.client_id and status == "completed":
            try:
                from app.services.client_notification_service import ClientNotificationService

                notification_service = ClientNotificationService()
                notification_service.notify_invoice_paid(invoice_id, invoice.client_id, float(amount))
            except Exception as e:
                import logging

                logger = logging.getLogger(__name__)
                logger.error(f"Failed to send client notification for payment {payment.id}: {e}", exc_info=True)

            try:
                from app.services.client_survey_service import ClientSurveyService

                ClientSurveyService().on_invoice_paid(invoice)
            except Exception as e:
                import logging

                logging.getLogger(__name__).error(
                    "Failed to send client survey for payment %s: %s", payment.id, e, exc_info=True
                )

        # Send payment receipt email to client if configured and email is available
        if status == "completed" and invoice.client_email:
            try:
                self._send_receipt_email(invoice, payment)
            except Exception as exc:
                import logging as _logging

                _logging.getLogger(__name__).error(
                    "Failed to send payment receipt email for payment %s: %s", payment.id, exc, exc_info=True
                )

        result = {"success": True, "message": "Payment created successfully", "payment": payment}
        if overpayment_warning:
            result["warning"] = overpayment_warning
            result["overpayment"] = True
        return result

    def _send_receipt_email(self, invoice, payment) -> None:
        """Send a payment receipt email to the invoice client. Errors are silently logged."""
        from app.models import Settings

        settings = Settings.get_settings()
        # Respect optional setting flag (default True when attribute missing)
        send_flag = getattr(settings, "send_payment_receipt_email", True)
        if not send_flag:
            return

        from app.utils.email import send_template_email

        send_template_email(
            to=invoice.client_email,
            subject=f"Payment Receipt — Invoice {invoice.display_number}",
            template="email/payment_receipt.html",
            client_name=invoice.client_name or "",
            invoice_number=invoice.display_number or str(invoice.id),
            amount=payment.amount,
            currency=payment.currency or invoice.currency_code or "EUR",
            payment_date=str(payment.payment_date),
            payment_method=payment.method or "",
            reference=payment.reference or "",
        )

    def get_invoice_payments(self, invoice_id: int) -> List[Payment]:
        """Get all payments for an invoice"""
        return self.payment_repo.get_by_invoice(invoice_id, include_relations=True)

    def get_total_paid(self, invoice_id: int) -> Decimal:
        """Get total amount paid for an invoice"""
        return self.payment_repo.get_total_for_invoice(invoice_id)

    def update_payment(self, payment_id: int, user_id: int, **kwargs) -> Dict[str, Any]:
        """
        Update a payment.

        Returns:
            dict with 'success', 'message', and 'payment' keys
        """
        payment = self.payment_repo.get_by_id(payment_id)
        if not payment:
            return {"success": False, "message": "Payment not found", "error": "not_found"}

        if "currency" in kwargs:
            # Left empty, the payment keeps its own: 1,000 GEL must not become 1,000 EUR
            kwargs["currency"] = payment_currency(kwargs["currency"] or payment.currency, payment.invoice)
        currency_error = payment_update_error(
            payment,
            amount=kwargs.get("amount", payment.amount),
            currency=kwargs.get("currency", payment.currency),
            status=kwargs.get("status", payment.status),
        )
        if currency_error:
            return {"success": False, "message": currency_error, "error": "currency_mismatch"}

        was_completed = payment.status == "completed"
        previous_status = payment.status

        # Update fields
        for field in ("currency", "method", "reference", "notes", "status"):
            if field in kwargs:
                setattr(payment, field, kwargs[field])
        if "amount" in kwargs:
            payment.amount = kwargs["amount"]
        if "payment_date" in kwargs:
            payment.payment_date = kwargs["payment_date"]

        # Recalculate net amount
        payment.calculate_net_amount()

        became_fully_paid = False
        # Recompute the invoice whenever the payment counts or used to count:
        # a completed payment moved to refunded, failed or pending must drop
        # out of amount_paid, as it does in delete_payment.
        if (was_completed or payment.status == "completed") and payment.invoice:
            db.session.flush()
            total_payments = self.payment_repo.get_total_for_invoice(payment.invoice_id)
            payment.invoice.amount_paid = total_payments
            payment.invoice.update_payment_status()
            if payment.invoice.status == "cancelled":
                pass  # a cancelled invoice keeps its status
            elif payment.invoice.payment_status in ("fully_paid", "overpaid"):
                failed = _mark_paid_by_payments(payment.invoice)
                if failed:
                    return failed
                became_fully_paid = True
            elif payment.invoice.status == "paid" and payment.invoice.payment_status != "fully_paid":
                payment.invoice.status = "sent"

        if not safe_commit("update_payment", {"payment_id": payment_id, "user_id": user_id}):
            return {
                "success": False,
                "message": "Could not update payment due to a database error",
                "error": "database_error",
            }

        if payment.status == "refunded" and previous_status != "refunded":
            from app.utils.invoice_events import emit_payment_event

            emit_payment_event(WebhookEvent.PAYMENT_REFUNDED.value, payment)

        if became_fully_paid and payment.invoice:
            from app.utils.invoice_events import emit_invoice_event

            emit_invoice_event(WebhookEvent.INVOICE_PAID.value, payment.invoice, payment_id=payment.id)

        return {"success": True, "message": "Payment updated successfully", "payment": payment}

    def delete_payment(self, payment_id: int, user_id: int) -> Dict[str, Any]:
        """
        Delete a payment.

        Returns:
            dict with 'success' and 'message' keys
        """
        payment = self.payment_repo.get_by_id(payment_id)
        if not payment:
            return {"success": False, "message": "Payment not found", "error": "not_found"}

        invoice = payment.invoice
        invoice_id = payment.invoice_id

        # Delete payment
        db.session.delete(payment)
        # Flush so the just-deleted payment is excluded from the recomputed
        # total below; otherwise get_total_for_invoice still counts it and the
        # status never changes.
        db.session.flush()

        # Update invoice payment status from the remaining payments
        if invoice:
            total_payments = self.payment_repo.get_total_for_invoice(invoice_id)
            invoice.amount_paid = total_payments
            invoice.update_payment_status()
            if invoice.status == "cancelled":
                pass  # a cancelled invoice keeps its status
            elif invoice.payment_status in ("fully_paid", "overpaid"):
                failed = _mark_paid_by_payments(invoice)
                if failed:
                    return failed
            elif invoice.status == "paid" and invoice.payment_status != "fully_paid":
                invoice.status = "sent"

        if not safe_commit("delete_payment", {"payment_id": payment_id, "user_id": user_id}):
            return {
                "success": False,
                "message": "Could not delete payment due to a database error",
                "error": "database_error",
            }

        return {"success": True, "message": "Payment deleted successfully"}
