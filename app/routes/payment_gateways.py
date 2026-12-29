"""
Routes for payment gateway management and payment processing.
"""

from decimal import Decimal

from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for
from flask_babel import gettext as _
from flask_login import current_user, login_required

from app.models import Invoice
from app.services.checkout_service import CheckoutService
from app.services.payment_gateway_service import PaymentGatewayService
from app.utils.module_helpers import module_enabled
from app.utils.permissions import admin_or_permission_required

payment_gateways_bp = Blueprint("payment_gateways", __name__)


@payment_gateways_bp.route("/payment-gateways")
@login_required
@module_enabled("payment_gateways")
@admin_or_permission_required("manage_payment_gateways")
def list_gateways():
    """List payment gateways"""
    from app.models import PaymentGateway

    gateways = PaymentGateway.query.all()
    return render_template("payment_gateways/list.html", gateways=gateways)


@payment_gateways_bp.route("/payment-gateways/create", methods=["GET", "POST"])
@login_required
@module_enabled("payment_gateways")
@admin_or_permission_required("manage_payment_gateways")
def create_gateway():
    """Create a payment gateway"""
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        provider = request.form.get("provider", "").strip()
        is_test_mode = request.form.get("is_test_mode", "false").lower() == "true"

        config = {}
        if provider == "stripe":
            config = {
                "api_key": request.form.get("api_key", "").strip(),
                "publishable_key": request.form.get("publishable_key", "").strip(),
                "webhook_secret": request.form.get("webhook_secret", "").strip(),
            }
        elif provider == "paypal":
            config = {
                "client_id": request.form.get("client_id", "").strip(),
                "client_secret": request.form.get("client_secret", "").strip(),
                "webhook_id": request.form.get("webhook_id", "").strip(),
                "sandbox": is_test_mode,
            }
        elif provider == "mollie":
            config = {
                "api_key": request.form.get("api_key", "").strip(),
            }
        elif provider == "nano":
            from app.payments.nano_provider import DEFAULT_QUOTE_MINUTES
            from app.utils.nano_currency import normalize_account

            address = normalize_account(request.form.get("nano_address", ""))
            if not address:
                flash(_("Enter a valid Nano account address (nano_...)."), "error")
                return render_template("payment_gateways/create.html")
            config = {
                "address": address,
                "node_url": request.form.get("nano_node_url", "").strip(),
                "quote_minutes": request.form.get("nano_quote_minutes", "").strip() or DEFAULT_QUOTE_MINUTES,
            }

        service = PaymentGatewayService()
        result = service.create_gateway(name=name, provider=provider, config=config, is_test_mode=is_test_mode)

        if result["success"]:
            flash(_("Payment gateway created successfully."), "success")
            return redirect(url_for("payment_gateways.list_gateways"))
        flash(result["message"], "error")

    return render_template("payment_gateways/create.html")


@payment_gateways_bp.route("/invoices/<int:invoice_id>/pay", methods=["GET", "POST"])
@login_required
@module_enabled("payment_gateways")
def pay_invoice(invoice_id):
    """Pay an invoice (staff)"""
    invoice = Invoice.query.get_or_404(invoice_id)
    if not current_user.is_admin and invoice.created_by != current_user.id:
        flash(_("You do not have permission to pay this invoice."), "error")
        return redirect(url_for("invoices.list_invoices"))
    checkout = CheckoutService()
    gateway = checkout.get_checkout_gateway()

    if not gateway:
        flash(_("No payment gateway configured. Please contact an administrator."), "error")
        return redirect(url_for("invoices.view_invoice", invoice_id=invoice_id))

    if request.method == "POST":
        result = checkout.start_checkout(
            invoice,
            success_endpoint="payment_gateways.payment_success",
            cancel_endpoint="invoices.view_invoice",
        )
        if result.get("success"):
            return redirect(result["url"])
        flash(result.get("message") or _("Payment failed"), "error")

    return render_template("payment_gateways/pay.html", invoice=invoice, gateway=gateway)


@payment_gateways_bp.route("/payment-gateways/stripe/webhook", methods=["POST"])
def stripe_webhook():
    """Handle Stripe webhook"""
    gateway = PaymentGatewayService().get_active_gateway(provider="stripe")
    if not gateway:
        return jsonify({"error": "Gateway not found"}), 404

    result = CheckoutService().complete_webhook(gateway, request.data, dict(request.headers))
    status = result.get("status", 500 if not result.get("success") else 200)
    if not result.get("success"):
        return jsonify({"error": result.get("message")}), status
    return jsonify({"status": "success"}), status


@payment_gateways_bp.route("/payment-gateways/paypal/webhook", methods=["POST"])
def paypal_webhook():
    """Handle PayPal webhook"""
    gateway = PaymentGatewayService().get_active_gateway(provider="paypal")
    if not gateway:
        return jsonify({"error": "Gateway not found"}), 404

    result = CheckoutService().complete_webhook(gateway, request.data, dict(request.headers))
    status = result.get("status", 500 if not result.get("success") else 200)
    if not result.get("success"):
        return jsonify({"error": result.get("message")}), status
    return jsonify({"status": "success"}), status


@payment_gateways_bp.route("/payment-gateways/mollie/webhook", methods=["POST"])
def mollie_webhook():
    """Handle Mollie webhook"""
    gateway = PaymentGatewayService().get_active_gateway(provider="mollie")
    if not gateway:
        return jsonify({"error": "Gateway not found"}), 404

    result = CheckoutService().complete_webhook(gateway, request.data, dict(request.headers))
    status = result.get("status", 500 if not result.get("success") else 200)
    if not result.get("success"):
        return jsonify({"error": result.get("message")}), status
    return jsonify({"status": "success"}), status


@payment_gateways_bp.route("/payment-gateways/payment-success/<int:invoice_id>")
@login_required
@module_enabled("payment_gateways")
def payment_success(invoice_id):
    """Payment success page"""
    flash(_("Payment processed successfully."), "success")
    return redirect(url_for("invoices.view_invoice", invoice_id=invoice_id))


def _nano_qr_svg(data: str) -> str:
    """Render ``data`` as an inline SVG QR code (ReportLab is already a dependency)."""
    from reportlab.graphics import renderSVG
    from reportlab.graphics.barcode.qr import QrCodeWidget
    from reportlab.graphics.shapes import Drawing

    widget = QrCodeWidget(data, barLevel="M")
    x1, y1, x2, y2 = widget.getBounds()
    size = 220
    drawing = Drawing(size, size, transform=[size / (x2 - x1), 0, 0, size / (y2 - y1), 0, 0])
    drawing.add(widget)
    svg = renderSVG.drawToString(drawing)
    return svg[svg.find("<svg") :]


@payment_gateways_bp.route("/pay/nano/<token>")
def nano_pay(token):
    """Nano (XNO) pay page. Public by design: the unguessable token is the access check,
    so both staff and client-portal users (who log in differently) can open it."""
    from app.services.nano_checkout import check_nano_transaction, page_context, transaction_for_token

    tx = transaction_for_token(token)
    if tx is None:
        abort(404)
    if tx.status == "pending":
        check_nano_transaction(tx)
    invoice = Invoice.query.get(tx.invoice_id)
    ctx = page_context(tx)
    return render_template(
        "payment_gateways/nano_pay.html",
        tx=tx,
        invoice=invoice,
        token=token,
        nano=ctx,
        qr_svg=_nano_qr_svg(ctx["uri"]) if tx.status == "pending" and not ctx["expired"] else "",
    )


@payment_gateways_bp.route("/pay/nano/<token>/status")
def nano_status(token):
    """Polled by the pay page; asks the node at most once every few seconds per quote."""
    from app.services.nano_checkout import check_nano_transaction, page_context, transaction_for_token

    tx = transaction_for_token(token)
    if tx is None:
        return jsonify({"error": "not found"}), 404
    state = check_nano_transaction(tx)
    ctx = page_context(tx)
    paid = state == "completed" or tx.status == "completed"
    return jsonify(
        {
            "status": "completed" if paid else state,
            "paid": paid,
            "expired": ctx["expired"],
            "redirect": ctx["success_url"] if paid else None,
        }
    )
