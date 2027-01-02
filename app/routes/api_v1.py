"""REST API v1 - Comprehensive API endpoints with token authentication"""

import io
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from flask import Blueprint, Response, current_app, g, jsonify, request, send_file
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app import db, limiter
from app.models import (
    ApiToken,
    BudgetAlert,
    CalendarEvent,
    Client,
    ClientNote,
    Comment,
    Contact,
    CreditNote,
    Currency,
    Deal,
    ExchangeRate,
    Expense,
    FocusSession,
    Invoice,
    InvoicePDFTemplate,
    InvoiceTemplate,
    KanbanColumn,
    Lead,
    Mileage,
    Payment,
    PerDiem,
    PerDiemRate,
    Project,
    ProjectCost,
    PurchaseOrder,
    RecurringBlock,
    RecurringInvoice,
    RecurringProjectCost,
    SavedFilter,
    SavedReportView,
    SharedReportLink,
    StockItem,
    StockMovement,
    StockReservation,
    Supplier,
    Task,
    TaxRule,
    TimeEntry,
    TimeEntryTemplate,
    User,
    Warehouse,
    WarehouseStock,
    Webhook,
    WebhookDelivery,
)
from app.models.time_entry import local_now
from app.models.time_entry_approval import ApprovalStatus, TimeEntryApproval
from app.services.global_search_service import run_global_search
from app.services.shared_report_service import SharedReportService
from app.utils.api_auth import require_api_token
from app.utils.api_permissions import require_inventory_api
from app.utils.api_responses import (
    error_response,
    forbidden_response,
    not_found_response,
    paginated_response,
    success_response,
    validation_error_response,
)
from app.utils.error_handling import DEFAULT_CLIENT_ERROR, client_error_payload, client_error_response, safe_log
from app.utils.quote_access import quote_list_scope_user_id
from app.utils.scope_filter import apply_client_scope, apply_project_scope
from app.utils.timezone import get_app_timezone, parse_local_datetime, utc_to_local

api_v1_bp = Blueprint("api_v1", __name__, url_prefix="/api/v1")

# Shared helpers for API v1 (used here and in api_v1_time_entries)
from app.routes.api_v1_common import (
    _parse_date,
    _parse_date_range,
    _require_module_enabled_for_api,
    paginate_query,
    parse_datetime,
)

# ==================== API Info & Health ====================


@api_v1_bp.route("/info", methods=["GET"])
def api_info():
    """Get API information and version
    ---
    tags:
      - System
    responses:
      200:
        description: API information
        schema:
          type: object
          properties:
            api_version:
              type: string
            app_version:
              type: string
            endpoints:
              type: array
            documentation_url:
              type: string
    """
    # Get app version from setup.py (single source of truth)
    from app.config.analytics_defaults import get_version_from_setup

    app_version = get_version_from_setup()
    if app_version == "unknown":
        # Fallback to config or default
        app_version = current_app.config.get("APP_VERSION", "1.0.0")

    from app.utils.installation import get_installation_config

    installation_config = get_installation_config()
    setup_required = not installation_config.is_setup_complete()

    enabled_modules = []
    try:
        from app.models import Settings
        from app.utils.module_registry import ModuleRegistry

        settings = Settings.get_settings()
        enabled_modules = [m.id for m in ModuleRegistry.get_enabled_modules(settings=settings)]
    except Exception:
        enabled_modules = []

    return jsonify(
        {
            "api_version": "v1",
            "app_version": app_version,
            "setup_required": setup_required,
            "enabled_modules": enabled_modules,
            "documentation_url": "/api/docs",
            "authentication": "API Token (Bearer or X-API-Key header)",
            "endpoints": {
                "projects": "/api/v1/projects",
                "time_entries": "/api/v1/time-entries",
                "tasks": "/api/v1/tasks",
                "clients": "/api/v1/clients",
                "invoices": "/api/v1/invoices",
                "expenses": "/api/v1/expenses",
                "payments": "/api/v1/payments",
                "mileage": "/api/v1/mileage",
                "deals": "/api/v1/deals",
                "deal_activities": "/api/v1/deals/<deal_id>/activities",
                "deal_stage": "/api/v1/deals/<deal_id>/stage",
                "deals_forecast": "/api/v1/deals/forecast",
                "leads": "/api/v1/leads",
                "lead_activities": "/api/v1/leads/<lead_id>/activities",
                "lead_convert_client": "/api/v1/leads/<lead_id>/convert-to-client",
                "lead_convert_deal": "/api/v1/leads/<lead_id>/convert-to-deal",
                "lead_source_analytics": "/api/v1/leads/analytics/sources",
                "contacts": "/api/v1/clients/<client_id>/contacts",
                "contact_communications": "/api/v1/contacts/<contact_id>/communications",
                "issues": "/api/v1/issues",
                "time_entry_approvals": "/api/v1/time-entry-approvals",
                "per_diems": "/api/v1/per-diems",
                "per_diem_rates": "/api/v1/per-diem-rates",
                "budget_alerts": "/api/v1/budget-alerts",
                "calendar_events": "/api/v1/calendar/events",
                "kanban_columns": "/api/v1/kanban/columns",
                "saved_filters": "/api/v1/saved-filters",
                "time_entry_templates": "/api/v1/time-entry-templates",
                "comments": "/api/v1/comments",
                "recurring_invoices": "/api/v1/recurring-invoices",
                "credit_notes": "/api/v1/credit-notes",
                "client_notes": "/api/v1/clients/<client_id>/notes",
                "client_invoice_unbilled": "/api/v1/clients/<client_id>/invoice-unbilled",
                "project_costs": "/api/v1/projects/<project_id>/costs",
                "tax_rules": "/api/v1/tax-rules",
                "currencies": "/api/v1/currencies",
                "exchange_rates": "/api/v1/exchange-rates",
                "favorites": "/api/v1/users/me/favorites/projects",
                "activities": "/api/v1/activities",
                "audit_logs": "/api/v1/audit-logs",
                "ai": "/api/v1/ai/chat",
                "invoice_pdf_templates": "/api/v1/invoice-pdf-templates",
                "invoice_templates": "/api/v1/invoice-templates",
                "webhooks": "/api/v1/webhooks",
                "users": "/api/v1/users",
                "reports": "/api/v1/reports",
                "timesheet_periods": "/api/v1/timesheet-periods",
                "timesheet_policy": "/api/v1/timesheet-policy",
                "time_off": {
                    "leave_types": "/api/v1/time-off/leave-types",
                    "requests": "/api/v1/time-off/requests",
                    "balances": "/api/v1/time-off/balances",
                    "holidays": "/api/v1/time-off/holidays",
                },
                "payroll_export": "/api/v1/exports/payroll",
                "capacity_report": "/api/v1/reports/capacity",
                "expenses_report": "/api/v1/reports/expenses",
                "missing_hours_report": "/api/v1/reports/missing-hours",
                "expense_categories": "/api/v1/expense-categories",
                "compliance_reports": {
                    "locked_periods": "/api/v1/reports/compliance/locked-periods",
                    "audit_events": "/api/v1/reports/compliance/audit-events",
                },
                "mileage_gps": "/api/v1/mileage/gps",
                "focus_sessions": "/api/v1/focus-sessions",
                "gamification": {
                    "me": "/api/v1/gamification/me",
                    "badges": "/api/v1/gamification/badges",
                    "leaderboard": "/api/v1/gamification/leaderboard",
                },
                "search": "/api/v1/search",
                "inventory": {
                    "items": "/api/v1/inventory/items",
                    "warehouses": "/api/v1/inventory/warehouses",
                    "stock_levels": "/api/v1/inventory/stock-levels",
                    "movements": "/api/v1/inventory/movements",
                    "transfers": "/api/v1/inventory/transfers",
                    "reservations": "/api/v1/inventory/reservations",
                    "suppliers": "/api/v1/inventory/suppliers",
                    "purchase_orders": "/api/v1/inventory/purchase-orders",
                    "reports": {
                        "valuation": "/api/v1/inventory/reports/valuation",
                        "movement_history": "/api/v1/inventory/reports/movement-history",
                        "turnover": "/api/v1/inventory/reports/turnover",
                        "low_stock": "/api/v1/inventory/reports/low-stock",
                    },
                },
            },
            "timezone": get_app_timezone(),
        }
    )


@api_v1_bp.route("/health", methods=["GET"])
@limiter.exempt
def health_check():
    """API health check endpoint
    ---
    tags:
      - System
    responses:
      200:
        description: API is healthy
    """
    return jsonify({"status": "healthy", "timestamp": local_now().isoformat()})


# ==================== Auth (unauthenticated) ====================


def _issue_app_login_api_token(user: User) -> str:
    """Mint an API token for desktop/mobile/extension login (no wildcards)."""
    from app.utils.api_object_auth import default_app_login_scopes

    scopes = default_app_login_scopes(user)
    expiry_days = current_app.config.get("API_TOKEN_DEFAULT_EXPIRY_DAYS", 90)
    api_token, plain_token = ApiToken.create_token(
        user_id=user.id,
        name=f"App login - {user.username}",
        description="Token issued via desktop/mobile app login",
        scopes=scopes,
        expires_days=expiry_days if expiry_days else None,
    )
    db.session.add(api_token)
    db.session.commit()
    return plain_token


@api_v1_bp.route("/auth/login", methods=["POST"])
@limiter.limit("5 per minute", methods=["POST"])
def auth_login():
    """Login with username and password; returns an API token for app use.

    Accepts JSON: { "username": "...", "password": "..." }.
    Returns 200 with { "token": "tt_..." } or 401 with { "error": "..." }.
    When the user has TOTP 2FA enabled, returns 403 with
    { "requires_2fa": true, "temp_token": "..." } instead of a full API token.
    Admin users receive admin scope; regular users receive broad read/write API scopes.
    """
    current_app.logger.info(
        "POST /api/v1/auth/login from %s",
        request.remote_addr or request.headers.get("X-Forwarded-For", "unknown"),
    )
    data = request.get_json(silent=True) or {}
    username = (data.get("username") or "").strip().lower()
    password = data.get("password") or ""

    if not username or not password:
        return jsonify({"error": "Invalid username or password"}), 401

    user = User.query.filter_by(username=username).first()
    if not user or not user.check_password(password):
        return jsonify({"error": "Invalid username or password"}), 401

    if not user.is_active:
        return jsonify({"error": "Invalid username or password"}), 401

    if getattr(user, "two_factor_enabled", False):
        from app.utils.api_auth_2fa import make_api_2fa_temp_token

        return (
            jsonify(
                {
                    "requires_2fa": True,
                    "temp_token": make_api_2fa_temp_token(user.id),
                    "error": "Two-factor authentication required",
                }
            ),
            403,
        )

    plain_token = _issue_app_login_api_token(user)
    return jsonify({"token": plain_token})


@api_v1_bp.route("/auth/2fa/verify", methods=["POST"])
@limiter.limit("10 per minute", methods=["POST"])
def auth_2fa_verify():
    """Complete app login after TOTP verification.

    Accepts JSON: { "temp_token": "...", "code": "123456" }.
    Returns 200 with { "token": "tt_..." } on success.
    """
    from app.utils.api_auth_2fa import load_api_2fa_user_id

    data = request.get_json(silent=True) or {}
    temp_token = (data.get("temp_token") or "").strip()
    code = (data.get("code") or "").strip().replace(" ", "")

    if not temp_token or not code:
        return jsonify({"error": "temp_token and code are required"}), 400

    user_id = load_api_2fa_user_id(temp_token)
    if not user_id:
        return jsonify({"error": "Invalid or expired login challenge. Sign in again."}), 401

    user = User.query.get(user_id)
    if not user or not user.is_active or not getattr(user, "two_factor_enabled", False):
        return jsonify({"error": "Invalid or expired login challenge. Sign in again."}), 401

    try:
        import pyotp

        totp = pyotp.TOTP(user.get_two_factor_secret())
        ok = totp.verify(code, valid_window=1)
    except Exception:
        ok = False

    if not ok:
        return jsonify({"error": "Invalid authentication code"}), 401

    plain_token = _issue_app_login_api_token(user)
    return jsonify({"token": plain_token})


# Projects and Tasks routes are in api_v1_projects.py and api_v1_tasks.py (sub-blueprints)


# Clients and Invoices routes are in api_v1_clients.py and api_v1_invoices.py (sub-blueprints)


# Expenses, Payments, Mileage, Deals, Leads, Contacts are in api_v1_* sub-blueprints


# ==================== Time Entry Approvals ====================


@api_v1_bp.route("/time-entry-approvals", methods=["GET"])
@require_api_token("read:time_approvals")
def list_time_entry_approvals():
    """List pending time entry approvals for the current user (as approver)."""
    blocked = _require_module_enabled_for_api("time_approvals")
    if blocked:
        return blocked
    from app.services.time_approval_service import TimeApprovalService

    service = TimeApprovalService()
    approvals = service.get_pending_approvals(g.api_user.id)
    return jsonify({"approvals": [a.to_dict() for a in approvals]})


@api_v1_bp.route("/time-entry-approvals/<int:approval_id>", methods=["GET"])
@require_api_token("read:time_approvals")
def get_time_entry_approval(approval_id):
    """Get a time entry approval by id."""
    blocked = _require_module_enabled_for_api("time_approvals")
    if blocked:
        return blocked
    approval = TimeEntryApproval.query.filter_by(id=approval_id).first_or_404()
    from app.services.time_approval_service import TimeApprovalService

    service = TimeApprovalService()
    approver_ids = service._get_approvers_for_entry(approval.time_entry)
    if approval.requested_by != g.api_user.id and (approval.approved_by or 0) != g.api_user.id:
        if g.api_user.id not in approver_ids and not g.api_user.is_admin:
            return forbidden_response("Access denied")
    return jsonify({"approval": approval.to_dict()})


@api_v1_bp.route("/time-entry-approvals/<int:approval_id>/approve", methods=["POST"])
@require_api_token("write:time_approvals")
def approve_time_entry(approval_id):
    """Approve a time entry."""
    blocked = _require_module_enabled_for_api("time_approvals")
    if blocked:
        return blocked
    from app.services.time_approval_service import TimeApprovalService

    service = TimeApprovalService()
    data = request.get_json(silent=True) or {}
    result = service.approve(approval_id=approval_id, approver_id=g.api_user.id, comment=data.get("comment"))
    if not result.get("success"):
        return error_response(result.get("message", "Approval failed"), status_code=400)
    return jsonify(result)


@api_v1_bp.route("/time-entry-approvals/<int:approval_id>/reject", methods=["POST"])
@require_api_token("write:time_approvals")
def reject_time_entry(approval_id):
    """Reject a time entry."""
    blocked = _require_module_enabled_for_api("time_approvals")
    if blocked:
        return blocked
    from app.services.time_approval_service import TimeApprovalService

    service = TimeApprovalService()
    data = request.get_json(silent=True) or {}
    reason = data.get("reason") or data.get("rejection_reason")
    if not reason:
        return error_response("Rejection reason required", status_code=400)
    result = service.reject(approval_id=approval_id, approver_id=g.api_user.id, reason=reason)
    if not result.get("success"):
        return error_response(result.get("message", "Rejection failed"), status_code=400)
    return jsonify(result)


@api_v1_bp.route("/time-entry-approvals/<int:approval_id>/cancel", methods=["POST"])
@require_api_token("write:time_approvals")
def cancel_time_entry_approval(approval_id):
    """Cancel an approval request (requester only)."""
    blocked = _require_module_enabled_for_api("time_approvals")
    if blocked:
        return blocked
    from app.services.time_approval_service import TimeApprovalService

    service = TimeApprovalService()
    result = service.cancel_approval(approval_id=approval_id, user_id=g.api_user.id)
    if not result.get("success"):
        return error_response(result.get("message", "Cancellation failed"), status_code=400)
    return jsonify(result)


@api_v1_bp.route("/time-entries/<int:entry_id>/request-approval", methods=["POST"])
@require_api_token("write:time_approvals")
def request_time_entry_approval(entry_id):
    """Request approval for a time entry."""
    blocked = _require_module_enabled_for_api("time_approvals")
    if blocked:
        return blocked
    from app.services.time_approval_service import TimeApprovalService

    service = TimeApprovalService()
    data = request.get_json(silent=True) or {}
    result = service.request_approval(
        time_entry_id=entry_id,
        requested_by=g.api_user.id,
        comment=data.get("comment"),
        approver_ids=data.get("approver_ids"),
    )
    if not result.get("success"):
        return error_response(result.get("message", "Request failed"), status_code=400)
    return jsonify(result)


@api_v1_bp.route("/time-entry-approvals/bulk-approve", methods=["POST"])
@require_api_token("write:time_approvals")
def bulk_approve_time_entries():
    """Bulk approve multiple time entry approvals."""
    blocked = _require_module_enabled_for_api("time_approvals")
    if blocked:
        return blocked
    from app.services.time_approval_service import TimeApprovalService

    service = TimeApprovalService()
    data = request.get_json(silent=True) or {}
    approval_ids = data.get("approval_ids", [])
    if not approval_ids:
        return error_response("approval_ids required", status_code=400)
    result = service.bulk_approve(approval_ids=approval_ids, approver_id=g.api_user.id, comment=data.get("comment"))
    return jsonify(result)


# ==================== Per Diem ====================


@api_v1_bp.route("/per-diems", methods=["GET"])
@require_api_token("read:per_diem")
def list_per_diems():
    """List per diem claims (non-admin see own only)
    ---
    tags:
      - PerDiem
    """
    from sqlalchemy.orm import joinedload

    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 50, type=int)

    # Use eager loading to avoid N+1 queries
    query = PerDiem.query.options(joinedload(PerDiem.user))

    if not g.api_user.is_admin:
        query = query.filter(PerDiem.user_id == g.api_user.id)

    query = query.order_by(PerDiem.start_date.desc())

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    pagination_dict = {
        "page": pagination.page,
        "per_page": pagination.per_page,
        "total": pagination.total,
        "pages": pagination.pages,
        "has_next": pagination.has_next,
        "has_prev": pagination.has_prev,
        "next_page": pagination.page + 1 if pagination.has_next else None,
        "prev_page": pagination.page - 1 if pagination.has_prev else None,
    }

    return jsonify({"per_diems": [p.to_dict() for p in pagination.items], "pagination": pagination_dict})


@api_v1_bp.route("/per-diems/<int:pd_id>", methods=["GET"])
@require_api_token("read:per_diem")
def get_per_diem(pd_id):
    """Get a per diem claim
    ---
    tags:
      - PerDiem
    """
    from sqlalchemy.orm import joinedload

    pd = PerDiem.query.options(joinedload(PerDiem.user)).filter_by(id=pd_id).first_or_404()

    if not g.api_user.is_admin and pd.user_id != g.api_user.id:
        return forbidden_response("Access denied")

    return jsonify({"per_diem": pd.to_dict()})


@api_v1_bp.route("/per-diems", methods=["POST"])
@require_api_token("write:per_diem")
def create_per_diem():
    """Create a per diem claim
    ---
    tags:
      - PerDiem
    """
    data = request.get_json() or {}
    required = ["trip_purpose", "start_date", "end_date", "country", "full_day_rate", "half_day_rate"]
    missing = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400
    sdate = _parse_date(data.get("start_date"))
    edate = _parse_date(data.get("end_date"))
    if not sdate or not edate or edate < sdate:
        return jsonify({"error": "Invalid date range"}), 400
    from decimal import Decimal

    try:
        fdr = Decimal(str(data["full_day_rate"]))
        hdr = Decimal(str(data["half_day_rate"]))
    except Exception:
        return jsonify({"error": "Invalid rates"}), 400
    pd = PerDiem(
        user_id=g.api_user.id,
        trip_purpose=data["trip_purpose"],
        start_date=sdate,
        end_date=edate,
        country=data["country"],
        full_day_rate=fdr,
        half_day_rate=hdr,
        city=data.get("city"),
        description=data.get("description"),
        currency_code=data.get("currency_code", "EUR"),
        full_days=data.get("full_days", 0),
        half_days=data.get("half_days", 0),
        breakfast_provided=data.get("breakfast_provided", 0),
        lunch_provided=data.get("lunch_provided", 0),
        dinner_provided=data.get("dinner_provided", 0),
    )
    pd.recalculate_amount()
    db.session.add(pd)
    db.session.commit()
    return jsonify({"message": "Per diem created successfully", "per_diem": pd.to_dict()}), 201


@api_v1_bp.route("/per-diems/<int:pd_id>", methods=["PUT", "PATCH"])
@require_api_token("write:per_diem")
def update_per_diem(pd_id):
    """Update a per diem claim
    ---
    tags:
      - PerDiem
    """
    from sqlalchemy.orm import joinedload

    pd = PerDiem.query.options(joinedload(PerDiem.user)).filter_by(id=pd_id).first_or_404()

    if not g.api_user.is_admin and pd.user_id != g.api_user.id:
        return forbidden_response("Access denied")

    data = request.get_json() or {}
    # Approving is a decision about the claim, so owners cannot set it on their own claim.
    if "status" in data and data["status"] != pd.status:
        if not g.api_user.is_admin:
            return forbidden_response("Only administrators can change the status")
        if data["status"] not in ("pending", "approved", "rejected", "reimbursed"):
            return validation_error_response({"status": ["Invalid value."]}, message="Invalid status")
        pd.status = data["status"]
    for field in ("trip_purpose", "description", "country", "city", "currency_code", "notes"):
        if field in data:
            setattr(pd, field, data[field])
    for numfield in ("full_days", "half_days", "breakfast_provided", "lunch_provided", "dinner_provided"):
        if numfield in data:
            try:
                setattr(pd, numfield, int(data[numfield]))
            except (ValueError, TypeError):
                return validation_error_response(
                    {numfield: ["Invalid value."]}, message="Invalid value for " + numfield
                )
    for ratefield in ("full_day_rate", "half_day_rate", "breakfast_deduction", "lunch_deduction", "dinner_deduction"):
        if ratefield in data:
            try:
                from decimal import Decimal

                setattr(pd, ratefield, Decimal(str(data[ratefield])))
            except (ValueError, TypeError, InvalidOperation):
                return validation_error_response(
                    {ratefield: ["Invalid value."]}, message="Invalid value for " + ratefield
                )
    if "start_date" in data:
        parsed = _parse_date(data["start_date"])
        if parsed:
            pd.start_date = parsed
    if "end_date" in data:
        parsed = _parse_date(data["end_date"])
        if parsed:
            pd.end_date = parsed
    pd.recalculate_amount()
    db.session.commit()
    return jsonify({"message": "Per diem updated successfully", "per_diem": pd.to_dict()})


@api_v1_bp.route("/per-diems/<int:pd_id>", methods=["DELETE"])
@require_api_token("write:per_diem")
def delete_per_diem(pd_id):
    """Reject a per diem claim
    ---
    tags:
      - PerDiem
    """
    from sqlalchemy.orm import joinedload

    pd = PerDiem.query.options(joinedload(PerDiem.user)).filter_by(id=pd_id).first_or_404()

    if not g.api_user.is_admin and pd.user_id != g.api_user.id:
        return forbidden_response("Access denied")

    pd.status = "rejected"
    db.session.commit()
    return jsonify({"message": "Per diem rejected successfully"})


@api_v1_bp.route("/per-diem-rates", methods=["GET"])
@require_api_token("read:per_diem")
def list_per_diem_rates():
    """List per diem rates
    ---
    tags:
      - PerDiemRates
    """
    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 50, type=int)

    query = PerDiemRate.query.filter(PerDiemRate.is_active == True)
    query = query.order_by(PerDiemRate.country.asc(), PerDiemRate.city.asc())

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    pagination_dict = {
        "page": pagination.page,
        "per_page": pagination.per_page,
        "total": pagination.total,
        "pages": pagination.pages,
        "has_next": pagination.has_next,
        "has_prev": pagination.has_prev,
        "next_page": pagination.page + 1 if pagination.has_next else None,
        "prev_page": pagination.page - 1 if pagination.has_prev else None,
    }

    return jsonify({"rates": [r.to_dict() for r in pagination.items], "pagination": pagination_dict})


@api_v1_bp.route("/per-diem-rates", methods=["POST"])
@require_api_token("admin:all")
def create_per_diem_rate():
    """Create a per diem rate (admin)
    ---
    tags:
      - PerDiemRates
    """
    data = request.get_json() or {}
    required = ["country", "full_day_rate", "half_day_rate", "effective_from"]
    missing = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400
    eff_from = _parse_date(data.get("effective_from"))
    eff_to = _parse_date(data.get("effective_to"))
    from decimal import Decimal

    try:
        fdr = Decimal(str(data["full_day_rate"]))
        hdr = Decimal(str(data["half_day_rate"]))
    except Exception:
        return jsonify({"error": "Invalid rates"}), 400
    rate = PerDiemRate(
        country=data["country"],
        full_day_rate=fdr,
        half_day_rate=hdr,
        effective_from=eff_from,
        effective_to=eff_to,
        city=data.get("city"),
        currency_code=data.get("currency_code", "EUR"),
        breakfast_rate=data.get("breakfast_rate"),
        lunch_rate=data.get("lunch_rate"),
        dinner_rate=data.get("dinner_rate"),
        incidental_rate=data.get("incidental_rate"),
        is_active=bool(data.get("is_active", True)),
        notes=data.get("notes"),
    )
    db.session.add(rate)
    db.session.commit()
    return jsonify({"message": "Per diem rate created successfully", "rate": rate.to_dict()}), 201


# ==================== Budget Alerts ====================


@api_v1_bp.route("/budget-alerts", methods=["GET"])
@require_api_token("read:budget_alerts")
def list_budget_alerts():
    """List budget alerts
    ---
    tags:
      - BudgetAlerts
    """
    from sqlalchemy.orm import joinedload

    project_id = request.args.get("project_id", type=int)
    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 50, type=int)

    # Use eager loading to avoid N+1 queries
    query = BudgetAlert.query.options(joinedload(BudgetAlert.project))

    if project_id:
        query = query.filter(BudgetAlert.project_id == project_id)

    query = query.order_by(BudgetAlert.created_at.desc())

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    pagination_dict = {
        "page": pagination.page,
        "per_page": pagination.per_page,
        "total": pagination.total,
        "pages": pagination.pages,
        "has_next": pagination.has_next,
        "has_prev": pagination.has_prev,
        "next_page": pagination.page + 1 if pagination.has_next else None,
        "prev_page": pagination.page - 1 if pagination.has_prev else None,
    }

    return jsonify({"alerts": [a.to_dict() for a in pagination.items], "pagination": pagination_dict})


@api_v1_bp.route("/budget-alerts", methods=["POST"])
@require_api_token("admin:all")
def create_budget_alert():
    """Create a budget alert (admin)
    ---
    tags:
      - BudgetAlerts
    """
    data = request.get_json() or {}
    required = ["project_id", "alert_type", "budget_consumed_percent", "budget_amount", "consumed_amount", "message"]
    missing = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400
    alert = BudgetAlert(
        project_id=data["project_id"],
        alert_type=data["alert_type"],
        alert_level=data.get("alert_level", "info"),
        budget_consumed_percent=data["budget_consumed_percent"],
        budget_amount=data["budget_amount"],
        consumed_amount=data["consumed_amount"],
        message=data["message"],
    )
    db.session.add(alert)
    db.session.commit()
    return jsonify({"message": "Budget alert created successfully", "alert": alert.to_dict()}), 201


@api_v1_bp.route("/budget-alerts/<int:alert_id>/ack", methods=["POST"])
@require_api_token("write:budget_alerts")
def acknowledge_budget_alert(alert_id):
    """Acknowledge a budget alert
    ---
    tags:
      - BudgetAlerts
    """
    from sqlalchemy.orm import joinedload

    alert = BudgetAlert.query.options(joinedload(BudgetAlert.project)).filter_by(id=alert_id).first_or_404()

    from app.utils.scope_filter import user_can_access_project

    if not user_can_access_project(g.api_user, alert.project_id):
        return forbidden_response("Access denied")
    alert.acknowledge(g.api_user.id)
    return jsonify({"message": "Alert acknowledged"})


# ==================== Calendar Events ====================


@api_v1_bp.route("/calendar/events", methods=["GET"])
@require_api_token("read:calendar")
def list_calendar_events():
    """List calendar events for current user
    ---
    tags:
      - Calendar
    parameters:
      - name: start
        in: query
        type: string
      - name: end
        in: query
        type: string
    """
    start = request.args.get("start")
    end = request.args.get("end")
    start_dt = parse_datetime(start) if start else None
    end_dt = parse_datetime(end) if end else None
    from sqlalchemy.orm import joinedload

    query = CalendarEvent.query.options(joinedload(CalendarEvent.user))
    query = query.filter(CalendarEvent.user_id == g.api_user.id)

    if start_dt:
        query = query.filter(CalendarEvent.start_time >= start_dt)
    if end_dt:
        query = query.filter(CalendarEvent.start_time <= end_dt)

    events = query.order_by(CalendarEvent.start_time.asc()).all()
    return jsonify({"events": [e.to_dict() for e in events]})


@api_v1_bp.route("/calendar/events/<int:event_id>", methods=["GET"])
@require_api_token("read:calendar")
def get_calendar_event(event_id):
    """Get calendar event
    ---
    tags:
      - Calendar
    """
    from sqlalchemy.orm import joinedload

    ev = CalendarEvent.query.options(joinedload(CalendarEvent.user)).filter_by(id=event_id).first_or_404()

    if not g.api_user.is_admin and ev.user_id != g.api_user.id:
        return forbidden_response("Access denied")

    return jsonify({"event": ev.to_dict()})


@api_v1_bp.route("/calendar/events", methods=["POST"])
@require_api_token("write:calendar")
def create_calendar_event():
    """Create calendar event
    ---
    tags:
      - Calendar
    """
    data = request.get_json() or {}
    required = ["title", "start_time", "end_time"]
    missing = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400
    start_dt = parse_datetime(data["start_time"])
    end_dt = parse_datetime(data["end_time"])
    if not start_dt or not end_dt or end_dt <= start_dt:
        return jsonify({"error": "Invalid start/end time"}), 400
    ev = CalendarEvent(
        user_id=g.api_user.id,
        title=data["title"],
        start_time=start_dt,
        end_time=end_dt,
        description=data.get("description"),
        all_day=bool(data.get("all_day", False)),
        location=data.get("location"),
        project_id=data.get("project_id"),
        task_id=data.get("task_id"),
        client_id=data.get("client_id"),
        event_type=data.get("event_type", "event"),
        reminder_minutes=data.get("reminder_minutes"),
        color=data.get("color"),
        is_private=bool(data.get("is_private", False)),
    )
    db.session.add(ev)
    db.session.commit()
    return jsonify({"message": "Event created successfully", "event": ev.to_dict()}), 201


@api_v1_bp.route("/calendar/events/<int:event_id>", methods=["PUT", "PATCH"])
@require_api_token("write:calendar")
def update_calendar_event(event_id):
    """Update calendar event
    ---
    tags:
      - Calendar
    """
    from sqlalchemy.orm import joinedload

    ev = CalendarEvent.query.options(joinedload(CalendarEvent.user)).filter_by(id=event_id).first_or_404()

    if not g.api_user.is_admin and ev.user_id != g.api_user.id:
        return forbidden_response("Access denied")

    data = request.get_json() or {}
    for field in ("title", "description", "location", "event_type", "color", "is_private", "reminder_minutes"):
        if field in data:
            setattr(ev, field, data[field])
    if "start_time" in data:
        parsed = parse_datetime(data["start_time"])
        if parsed:
            ev.start_time = parsed
    if "end_time" in data:
        parsed = parse_datetime(data["end_time"])
        if parsed:
            ev.end_time = parsed
    db.session.commit()
    return jsonify({"message": "Event updated successfully", "event": ev.to_dict()})


@api_v1_bp.route("/calendar/events/<int:event_id>", methods=["DELETE"])
@require_api_token("write:calendar")
def delete_calendar_event(event_id):
    """Delete calendar event
    ---
    tags:
      - Calendar
    """
    from sqlalchemy.orm import joinedload

    ev = CalendarEvent.query.options(joinedload(CalendarEvent.user)).filter_by(id=event_id).first_or_404()

    if not g.api_user.is_admin and ev.user_id != g.api_user.id:
        return forbidden_response("Access denied")

    db.session.delete(ev)
    db.session.commit()
    return jsonify({"message": "Event deleted successfully"})


# ==================== Kanban Columns ====================


@api_v1_bp.route("/kanban/columns", methods=["GET"])
@require_api_token("read:tasks")
def list_kanban_columns():
    """List kanban columns
    ---
    tags:
      - Kanban
    parameters:
      - name: project_id
        in: query
        type: integer
    """
    project_id = request.args.get("project_id", type=int)
    if project_id:
        from app.utils.scope_filter import user_can_access_project

        if not user_can_access_project(g.api_user, project_id):
            return forbidden_response("Access denied")
    cols = KanbanColumn.get_all_columns(project_id=project_id)
    return jsonify({"columns": [c.to_dict() for c in cols]})


def _require_manage_kanban():
    """Return a 403 response if the API user lacks manage_kanban (mirrors web UI)."""
    if g.api_user.is_admin or g.api_user.has_permission("manage_kanban"):
        return None
    return jsonify({"error": "Permission denied: manage_kanban required"}), 403


@api_v1_bp.route("/kanban/columns", methods=["POST"])
@require_api_token("write:tasks")
def create_kanban_column():
    """Create kanban column
    ---
    tags:
      - Kanban
    """
    denied = _require_manage_kanban()
    if denied:
        return denied
    data = request.get_json() or {}
    required = ["key", "label"]
    missing = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400
    project_id = data.get("project_id")
    if project_id:
        from app.utils.api_object_auth import require_project_access

        err = require_project_access(project_id, edit=True)
        if err:
            return err
    col = KanbanColumn(
        key=data["key"],
        label=data["label"],
        icon=data.get("icon", "fas fa-circle"),
        color=data.get("color", "secondary"),
        position=data.get("position", 0),
        is_active=bool(data.get("is_active", True)),
        is_system=bool(data.get("is_system", False)),
        is_complete_state=bool(data.get("is_complete_state", False)),
        project_id=project_id,
    )
    db.session.add(col)
    db.session.commit()
    return jsonify({"message": "Column created successfully", "column": col.to_dict()}), 201


@api_v1_bp.route("/kanban/columns/<int:col_id>", methods=["PUT", "PATCH"])
@require_api_token("write:tasks")
def update_kanban_column(col_id):
    """Update kanban column
    ---
    tags:
      - Kanban
    """
    denied = _require_manage_kanban()
    if denied:
        return denied
    col = KanbanColumn.query.filter_by(id=col_id).first_or_404()
    if col.project_id:
        from app.utils.api_object_auth import require_project_access

        err = require_project_access(col.project_id, edit=True)
        if err:
            return err

    data = request.get_json() or {}
    for field in ("key", "label", "icon", "color", "position", "is_active", "is_complete_state"):
        if field in data:
            setattr(col, field, data[field])
    db.session.commit()
    return jsonify({"message": "Column updated successfully", "column": col.to_dict()})


@api_v1_bp.route("/kanban/columns/<int:col_id>", methods=["DELETE"])
@require_api_token("write:tasks")
def delete_kanban_column(col_id):
    """Delete kanban column
    ---
    tags:
      - Kanban
    """
    denied = _require_manage_kanban()
    if denied:
        return denied
    col = KanbanColumn.query.filter_by(id=col_id).first_or_404()
    if col.project_id:
        from app.utils.api_object_auth import require_project_access

        err = require_project_access(col.project_id, edit=True)
        if err:
            return err

    if col.is_system:
        return jsonify({"error": "Cannot delete system column"}), 400

    db.session.delete(col)
    db.session.commit()
    return jsonify({"message": "Column deleted successfully"})


@api_v1_bp.route("/kanban/columns/reorder", methods=["POST"])
@require_api_token("write:tasks")
def reorder_kanban_columns():
    """Reorder kanban columns
    ---
    tags:
      - Kanban
    """
    denied = _require_manage_kanban()
    if denied:
        return denied
    data = request.get_json() or {}
    ids = data.get("column_ids") or []
    project_id = data.get("project_id")
    if not isinstance(ids, list) or not ids:
        return jsonify({"error": "column_ids must be a non-empty list"}), 400
    if project_id:
        from app.utils.api_object_auth import require_project_access

        err = require_project_access(project_id, edit=True)
        if err:
            return err
    KanbanColumn.reorder_columns(ids, project_id=project_id)
    return jsonify({"message": "Columns reordered successfully"})


# ==================== Saved Filters ====================


@api_v1_bp.route("/saved-filters", methods=["GET"])
@require_api_token("read:filters")
def list_saved_filters():
    """List saved filters for current user
    ---
    tags:
      - SavedFilters
    """
    from sqlalchemy.orm import joinedload

    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 50, type=int)

    query = SavedFilter.query
    query = query.filter(SavedFilter.user_id == g.api_user.id)
    query = query.order_by(SavedFilter.created_at.desc())

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    pagination_dict = {
        "page": pagination.page,
        "per_page": pagination.per_page,
        "total": pagination.total,
        "pages": pagination.pages,
        "has_next": pagination.has_next,
        "has_prev": pagination.has_prev,
        "next_page": pagination.page + 1 if pagination.has_next else None,
        "prev_page": pagination.page - 1 if pagination.has_prev else None,
    }

    return jsonify({"filters": [f.to_dict() for f in pagination.items], "pagination": pagination_dict})


@api_v1_bp.route("/saved-filters/<int:filter_id>", methods=["GET"])
@require_api_token("read:filters")
def get_saved_filter(filter_id):
    """Get saved filter
    ---
    tags:
      - SavedFilters
    """
    from sqlalchemy.orm import joinedload

    sf = SavedFilter.query.filter_by(id=filter_id).first_or_404()

    if sf.user_id != g.api_user.id and not (sf.is_shared or g.api_user.is_admin):
        return forbidden_response("Access denied")

    return jsonify({"filter": sf.to_dict()})


@api_v1_bp.route("/saved-filters", methods=["POST"])
@require_api_token("write:filters")
def create_saved_filter():
    """Create saved filter
    ---
    tags:
      - SavedFilters
    """
    data = request.get_json() or {}
    required = ["name", "scope", "payload"]
    missing = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400
    sf = SavedFilter(
        user_id=g.api_user.id,
        name=data["name"],
        scope=data["scope"],
        payload=data["payload"],
        is_shared=bool(data.get("is_shared", False)),
    )
    db.session.add(sf)
    db.session.commit()
    return jsonify({"message": "Saved filter created successfully", "filter": sf.to_dict()}), 201


@api_v1_bp.route("/saved-filters/<int:filter_id>", methods=["PUT", "PATCH"])
@require_api_token("write:filters")
def update_saved_filter(filter_id):
    """Update saved filter
    ---
    tags:
      - SavedFilters
    """
    from sqlalchemy.orm import joinedload

    sf = SavedFilter.query.filter_by(id=filter_id).first_or_404()

    if sf.user_id != g.api_user.id and not g.api_user.is_admin:
        return forbidden_response("Access denied")

    data = request.get_json() or {}
    for field in ("name", "scope", "payload", "is_shared"):
        if field in data:
            setattr(sf, field, data[field])
    db.session.commit()
    return jsonify({"message": "Saved filter updated successfully", "filter": sf.to_dict()})


@api_v1_bp.route("/saved-filters/<int:filter_id>", methods=["DELETE"])
@require_api_token("write:filters")
def delete_saved_filter(filter_id):
    """Delete saved filter
    ---
    tags:
      - SavedFilters
    """
    from sqlalchemy.orm import joinedload

    sf = SavedFilter.query.filter_by(id=filter_id).first_or_404()

    if sf.user_id != g.api_user.id and not g.api_user.is_admin:
        return forbidden_response("Access denied")

    db.session.delete(sf)
    db.session.commit()
    return jsonify({"message": "Saved filter deleted successfully"})


# ==================== Time Entry Templates ====================


@api_v1_bp.route("/time-entry-templates", methods=["GET"])
@require_api_token("read:time_entries")
def list_time_entry_templates():
    """List time entry templates for current user
    ---
    tags:
      - TimeEntryTemplates
    """
    from sqlalchemy.orm import joinedload

    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 50, type=int)

    query = TimeEntryTemplate.query.options(joinedload(TimeEntryTemplate.user), joinedload(TimeEntryTemplate.project))
    query = query.filter(TimeEntryTemplate.user_id == g.api_user.id)
    query = query.order_by(TimeEntryTemplate.created_at.desc())

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    pagination_dict = {
        "page": pagination.page,
        "per_page": pagination.per_page,
        "total": pagination.total,
        "pages": pagination.pages,
        "has_next": pagination.has_next,
        "has_prev": pagination.has_prev,
        "next_page": pagination.page + 1 if pagination.has_next else None,
        "prev_page": pagination.page - 1 if pagination.has_prev else None,
    }

    return jsonify({"templates": [t.to_dict() for t in pagination.items], "pagination": pagination_dict})


@api_v1_bp.route("/time-entry-templates/<int:tpl_id>", methods=["GET"])
@require_api_token("read:time_entries")
def get_time_entry_template(tpl_id):
    """Get time entry template
    ---
    tags:
      - TimeEntryTemplates
    """
    from sqlalchemy.orm import joinedload

    tpl = (
        TimeEntryTemplate.query.options(joinedload(TimeEntryTemplate.user), joinedload(TimeEntryTemplate.project))
        .filter_by(id=tpl_id)
        .first_or_404()
    )

    if tpl.user_id != g.api_user.id and not g.api_user.is_admin:
        return forbidden_response("Access denied")

    return jsonify({"template": tpl.to_dict()})


@api_v1_bp.route("/time-entry-templates", methods=["POST"])
@require_api_token("write:time_entries")
def create_time_entry_template():
    """Create time entry template
    ---
    tags:
      - TimeEntryTemplates
    """
    data = request.get_json() or {}
    required = ["name"]
    missing = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400
    tpl = TimeEntryTemplate(
        user_id=g.api_user.id,
        name=data["name"],
        description=data.get("description"),
        project_id=data.get("project_id"),
        task_id=data.get("task_id"),
        default_duration_minutes=data.get("default_duration_minutes"),
        default_notes=data.get("default_notes"),
        tags=data.get("tags"),
        billable=bool(data.get("billable", True)),
    )
    db.session.add(tpl)
    db.session.commit()
    return jsonify({"message": "Template created successfully", "template": tpl.to_dict()}), 201


@api_v1_bp.route("/time-entry-templates/<int:tpl_id>", methods=["PUT", "PATCH"])
@require_api_token("write:time_entries")
def update_time_entry_template(tpl_id):
    """Update time entry template
    ---
    tags:
      - TimeEntryTemplates
    """
    from sqlalchemy.orm import joinedload

    tpl = (
        TimeEntryTemplate.query.options(joinedload(TimeEntryTemplate.user), joinedload(TimeEntryTemplate.project))
        .filter_by(id=tpl_id)
        .first_or_404()
    )

    if tpl.user_id != g.api_user.id and not g.api_user.is_admin:
        return forbidden_response("Access denied")

    data = request.get_json() or {}
    for field in (
        "name",
        "description",
        "project_id",
        "task_id",
        "default_duration_minutes",
        "default_notes",
        "tags",
        "billable",
    ):
        if field in data:
            setattr(tpl, field, data[field])
    db.session.commit()
    return jsonify({"message": "Template updated successfully", "template": tpl.to_dict()})


@api_v1_bp.route("/time-entry-templates/<int:tpl_id>", methods=["DELETE"])
@require_api_token("write:time_entries")
def delete_time_entry_template(tpl_id):
    """Delete time entry template
    ---
    tags:
      - TimeEntryTemplates
    """
    from sqlalchemy.orm import joinedload

    tpl = (
        TimeEntryTemplate.query.options(joinedload(TimeEntryTemplate.user), joinedload(TimeEntryTemplate.project))
        .filter_by(id=tpl_id)
        .first_or_404()
    )

    if tpl.user_id != g.api_user.id and not g.api_user.is_admin:
        return forbidden_response("Access denied")

    db.session.delete(tpl)
    db.session.commit()
    return jsonify({"message": "Template deleted successfully"})


# ==================== Comments ====================


@api_v1_bp.route("/comments", methods=["GET"])
@require_api_token("read:comments")
def list_comments():
    """List comments by project or task
    ---
    tags:
      - Comments
    parameters:
      - name: project_id
        in: query
        type: integer
      - name: task_id
        in: query
        type: integer
    """
    from app.utils.scope_filter import user_can_access_project

    project_id = request.args.get("project_id", type=int)
    task_id = request.args.get("task_id", type=int)
    if not project_id and not task_id:
        return jsonify({"error": "project_id or task_id is required"}), 400
    if project_id:
        if not user_can_access_project(g.api_user, project_id):
            return forbidden_response("Access denied")
        comments = Comment.get_project_comments(project_id)
    else:
        task = Task.query.get(task_id)
        if not task:
            return not_found_response("Task")
        if task.project_id and not user_can_access_project(g.api_user, task.project_id):
            return forbidden_response("Access denied")
        comments = Comment.get_task_comments(task_id)
    return jsonify({"comments": [c.to_dict() for c in comments]})


@api_v1_bp.route("/comments", methods=["POST"])
@require_api_token("write:comments")
def create_comment():
    """Create comment
    ---
    tags:
      - Comments
    """
    data = request.get_json() or {}
    content = (data.get("content") or "").strip()
    project_id = data.get("project_id")
    task_id = data.get("task_id")
    if not content:
        return jsonify({"error": "content is required"}), 400
    if (not project_id and not task_id) or (project_id and task_id):
        return jsonify({"error": "Provide either project_id or task_id"}), 400
    from app.utils.scope_filter import user_can_access_project

    if project_id:
        if not user_can_access_project(g.api_user, int(project_id)):
            return forbidden_response("Access denied")
    else:
        task = Task.query.get(task_id)
        if not task:
            return not_found_response("Task")
        if task.project_id and not user_can_access_project(g.api_user, task.project_id):
            return forbidden_response("Access denied")
    cmt = Comment(
        content=content, user_id=g.api_user.id, project_id=project_id, task_id=task_id, parent_id=data.get("parent_id")
    )
    db.session.add(cmt)
    db.session.commit()
    # Notify any @mentioned teammates (best-effort; never blocks the response)
    from app.services.mention_service import notify_mentioned_users

    notify_mentioned_users(cmt, g.api_user)
    return jsonify({"message": "Comment created successfully", "comment": cmt.to_dict()}), 201


@api_v1_bp.route("/quotes", methods=["GET"])
@require_api_token("read:quotes")
def list_quotes():
    """List quotes
    ---
    tags:
      - Quotes
    """
    from sqlalchemy.orm import joinedload

    from app.models import Quote
    from app.services import QuoteService

    status = request.args.get("status")
    client_id = request.args.get("client_id", type=int)
    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 50, type=int)

    # Use service layer with eager loading
    quote_service = QuoteService()
    result = quote_service.list_quotes(
        user_id=quote_list_scope_user_id(g.api_user),
        is_admin=g.api_user.is_admin,
        status=status,
        search=None,
        include_analytics=False,
    )

    quotes = result["quotes"]

    # Apply client filter if needed
    if client_id:
        quotes = [q for q in quotes if q.client_id == client_id]

    # Paginate manually (service doesn't paginate yet)
    start = (page - 1) * per_page
    end = start + per_page
    paginated_quotes = quotes[start:end]

    pagination_dict = {
        "page": page,
        "per_page": per_page,
        "total": len(quotes),
        "pages": (len(quotes) + per_page - 1) // per_page,
        "has_next": end < len(quotes),
        "has_prev": page > 1,
        "next_page": page + 1 if end < len(quotes) else None,
        "prev_page": page - 1 if page > 1 else None,
    }

    return jsonify({"quotes": [q.to_dict() for q in paginated_quotes], "pagination": pagination_dict}), 200


@api_v1_bp.route("/quotes/<int:quote_id>", methods=["GET"])
@require_api_token("read:quotes")
def get_quote(quote_id):
    """Get quote
    ---
    tags:
      - Quotes
    """
    from app.models import Quote
    from app.services import QuoteService

    quote_service = QuoteService()
    quote = quote_service.get_quote_with_details(
        quote_id=quote_id,
        user_id=quote_list_scope_user_id(g.api_user),
        is_admin=g.api_user.is_admin,
    )

    if not quote:
        return jsonify({"error": "Quote not found"}), 404

    return jsonify({"quote": quote.to_dict()}), 200


@api_v1_bp.route("/quotes", methods=["POST"])
@require_api_token("write:quotes")
def create_quote():
    """Create quote
    ---
    tags:
      - Quotes
    """
    from decimal import Decimal

    from app.models import QuoteItem
    from app.services import QuoteService

    data = request.get_json() or {}
    client_id = data.get("client_id")
    title = data.get("title", "").strip()

    if not client_id or not title:
        return jsonify({"error": "client_id and title are required"}), 400
    if not g.api_user.is_admin and not g.api_user.has_permission("create_quotes"):
        return forbidden_response("You do not have permission to create quotes")
    from app.utils.scope_filter import user_can_access_client

    if not user_can_access_client(g.api_user, int(client_id)):
        return forbidden_response("Access denied")

    # Parse valid_until if provided
    valid_until = None
    if data.get("valid_until"):
        valid_until = _parse_date(data.get("valid_until"))

    # Use service layer to create quote
    quote_service = QuoteService()
    result = quote_service.create_quote(
        client_id=client_id,
        title=title,
        created_by=g.api_user.id,
        description=data.get("description"),
        total_amount=Decimal(str(data.get("total_amount", 0))) if data.get("total_amount") else None,
        hourly_rate=Decimal(str(data.get("hourly_rate"))) if data.get("hourly_rate") else None,
        estimated_hours=data.get("estimated_hours"),
        tax_rate=Decimal(str(data.get("tax_rate", 0))) if data.get("tax_rate") else None,
        currency_code=data.get("currency_code", "EUR"),
        valid_until=valid_until,
    )

    if not result.get("success"):
        return jsonify({"error": result.get("message", "Could not create quote")}), 400

    quote = result["quote"]

    # Add items
    items = data.get("items", [])
    for position, item_data in enumerate(items):
        kind = (item_data.get("line_kind") or "item").strip() or "item"
        if kind not in ("item", "expense", "good"):
            kind = "item"
        sid = item_data.get("stock_item_id")
        wid = item_data.get("warehouse_id")
        try:
            stock_item_id = int(sid) if sid is not None and str(sid).strip() != "" else None
        except (TypeError, ValueError):
            stock_item_id = None
        try:
            warehouse_id = int(wid) if wid is not None and str(wid).strip() != "" else None
        except (TypeError, ValueError):
            warehouse_id = None
        line_dt = _parse_date(item_data.get("line_date")) if item_data.get("line_date") else None
        item = QuoteItem(
            quote_id=quote.id,
            description=item_data.get("description", ""),
            quantity=Decimal(str(item_data.get("quantity", 1))),
            unit_price=Decimal(str(item_data.get("unit_price", 0))),
            unit=item_data.get("unit"),
            stock_item_id=stock_item_id,
            warehouse_id=warehouse_id,
            position=position,
            line_kind=kind,
            display_name=item_data.get("display_name"),
            category=item_data.get("category"),
            line_date=line_dt,
            sku=item_data.get("sku"),
        )
        db.session.add(item)

    quote.calculate_totals()
    db.session.commit()

    return jsonify({"message": "Quote created successfully", "quote": quote.to_dict()}), 201


@api_v1_bp.route("/quotes/<int:quote_id>", methods=["PUT", "PATCH"])
@require_api_token("write:quotes")
def update_quote(quote_id):
    """Update quote
    ---
    tags:
      - Quotes
    """
    from decimal import Decimal

    from app.models import Quote, QuoteItem
    from app.services import QuoteService

    data = request.get_json() or {}

    # Use service layer to update quote
    quote_service = QuoteService()

    # Prepare update kwargs
    update_kwargs = {}
    if "title" in data:
        update_kwargs["title"] = data["title"].strip()
    if "description" in data:
        update_kwargs["description"] = data["description"].strip() if data["description"] else None
    if "tax_rate" in data:
        update_kwargs["tax_rate"] = Decimal(str(data["tax_rate"]))
    if "currency_code" in data:
        update_kwargs["currency_code"] = data["currency_code"]
    # status is not mass-assignable via generic update (use dedicated quote workflow routes).
    if "payment_terms" in data:
        update_kwargs["payment_terms"] = data["payment_terms"]
    if "valid_until" in data:
        valid_until = _parse_date(data["valid_until"])
        if valid_until:
            update_kwargs["valid_until"] = valid_until

    result = quote_service.update_quote(
        quote_id=quote_id, user_id=g.api_user.id, is_admin=g.api_user.is_admin, **update_kwargs
    )

    if not result.get("success"):
        return jsonify({"error": result.get("message", "Could not update quote")}), 400

    quote = result["quote"]

    # Update items if provided
    if "items" in data:
        # Delete existing items
        for item in quote.items:
            db.session.delete(item)

        # Add new items
        for position, item_data in enumerate(data["items"]):
            kind = (item_data.get("line_kind") or "item").strip() or "item"
            if kind not in ("item", "expense", "good"):
                kind = "item"
            sid = item_data.get("stock_item_id")
            wid = item_data.get("warehouse_id")
            try:
                stock_item_id = int(sid) if sid is not None and str(sid).strip() != "" else None
            except (TypeError, ValueError):
                stock_item_id = None
            try:
                warehouse_id = int(wid) if wid is not None and str(wid).strip() != "" else None
            except (TypeError, ValueError):
                warehouse_id = None
            line_dt = _parse_date(item_data.get("line_date")) if item_data.get("line_date") else None
            item = QuoteItem(
                quote_id=quote.id,
                description=item_data.get("description", ""),
                quantity=Decimal(str(item_data.get("quantity", 1))),
                unit_price=Decimal(str(item_data.get("unit_price", 0))),
                unit=item_data.get("unit"),
                stock_item_id=stock_item_id,
                warehouse_id=warehouse_id,
                position=position,
                line_kind=kind,
                display_name=item_data.get("display_name"),
                category=item_data.get("category"),
                line_date=line_dt,
                sku=item_data.get("sku"),
            )
            db.session.add(item)

        quote.calculate_totals()
        quote.invalidate_approval()
        db.session.commit()

    return jsonify({"message": "Quote updated successfully", "quote": quote.to_dict()}), 200


@api_v1_bp.route("/quotes/<int:quote_id>", methods=["DELETE"])
@require_api_token("write:quotes")
def delete_quote(quote_id):
    """Delete quote
    ---
    tags:
      - Quotes
    """
    from sqlalchemy.orm import joinedload

    from app.models import Quote
    from app.services import QuoteService

    # Use service layer with eager loading
    quote_service = QuoteService()
    quote = quote_service.get_quote_with_details(
        quote_id=quote_id,
        user_id=quote_list_scope_user_id(g.api_user),
        is_admin=g.api_user.is_admin,
    )

    if not quote:
        return jsonify({"error": "Quote not found"}), 404

    # Check permissions
    if not g.api_user.is_admin and quote.created_by != g.api_user.id:
        return forbidden_response("Access denied")

    db.session.delete(quote)
    db.session.commit()
    return jsonify({"message": "Quote deleted successfully"}), 200


@api_v1_bp.route("/comments/<int:comment_id>", methods=["PUT", "PATCH"])
@require_api_token("write:comments")
def update_comment(comment_id):
    """Update comment
    ---
    tags:
      - Comments
    """
    from sqlalchemy.orm import joinedload

    cmt = (
        Comment.query.options(joinedload(Comment.author), joinedload(Comment.project), joinedload(Comment.task))
        .filter_by(id=comment_id)
        .first_or_404()
    )

    if cmt.user_id != g.api_user.id and not g.api_user.is_admin:
        return forbidden_response("Access denied")

    data = request.get_json() or {}
    new_content = (data.get("content") or "").strip()
    if not new_content:
        return jsonify({"error": "content is required"}), 400
    try:
        cmt.edit_content(new_content, g.api_user)
    except PermissionError:
        return forbidden_response("Access denied")
    return jsonify({"message": "Comment updated successfully", "comment": cmt.to_dict()})


@api_v1_bp.route("/comments/<int:comment_id>", methods=["DELETE"])
@require_api_token("write:comments")
def delete_comment(comment_id):
    """Delete comment
    ---
    tags:
      - Comments
    """
    from sqlalchemy.orm import joinedload

    cmt = (
        Comment.query.options(joinedload(Comment.author), joinedload(Comment.project), joinedload(Comment.task))
        .filter_by(id=comment_id)
        .first_or_404()
    )

    try:
        cmt.delete_comment(g.api_user)
    except PermissionError:
        return forbidden_response("Access denied")
    return jsonify({"message": "Comment deleted successfully"})


# ==================== Client Notes ====================


@api_v1_bp.route("/clients/<int:client_id>/notes", methods=["GET"])
@require_api_token("read:clients")
def list_client_notes(client_id):
    """List client notes (paginated, important first)"""
    blocked = _require_module_enabled_for_api("clients")
    if blocked:
        return blocked
    from sqlalchemy.orm import joinedload

    from app.utils.api_object_auth import require_client_access

    err = require_client_access(client_id)
    if err:
        return err

    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 50, type=int)

    query = ClientNote.query.options(joinedload(ClientNote.client), joinedload(ClientNote.author))
    query = query.filter(ClientNote.client_id == client_id)
    query = query.order_by(ClientNote.is_important.desc(), ClientNote.created_at.desc())

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    pagination_dict = {
        "page": pagination.page,
        "per_page": pagination.per_page,
        "total": pagination.total,
        "pages": pagination.pages,
        "has_next": pagination.has_next,
        "has_prev": pagination.has_prev,
        "next_page": pagination.page + 1 if pagination.has_next else None,
        "prev_page": pagination.page - 1 if pagination.has_prev else None,
    }

    return jsonify({"notes": [n.to_dict() for n in pagination.items], "pagination": pagination_dict})


@api_v1_bp.route("/clients/<int:client_id>/notes", methods=["POST"])
@require_api_token("write:clients")
def create_client_note(client_id):
    """Create client note"""
    blocked = _require_module_enabled_for_api("clients")
    if blocked:
        return blocked
    from app.utils.api_object_auth import require_client_access

    err = require_client_access(client_id, edit=True)
    if err:
        return err
    data = request.get_json() or {}
    content = (data.get("content") or "").strip()
    if not content:
        return jsonify({"error": "content is required"}), 400
    note = ClientNote(
        content=content, user_id=g.api_user.id, client_id=client_id, is_important=bool(data.get("is_important", False))
    )
    db.session.add(note)
    db.session.commit()
    return jsonify({"message": "Client note created successfully", "note": note.to_dict()}), 201


@api_v1_bp.route("/client-notes/<int:note_id>", methods=["GET"])
@require_api_token("read:clients")
def get_client_note(note_id):
    blocked = _require_module_enabled_for_api("clients")
    if blocked:
        return blocked
    from sqlalchemy.orm import joinedload

    from app.utils.api_object_auth import not_found, require_client_access

    note = (
        ClientNote.query.options(joinedload(ClientNote.client), joinedload(ClientNote.author))
        .filter_by(id=note_id)
        .first()
    )
    if not note:
        return not_found("Note not found")
    err = require_client_access(note.client_id)
    if err:
        return err

    return jsonify({"note": note.to_dict()})


@api_v1_bp.route("/client-notes/<int:note_id>", methods=["PUT", "PATCH"])
@require_api_token("write:clients")
def update_client_note(note_id):
    blocked = _require_module_enabled_for_api("clients")
    if blocked:
        return blocked
    from sqlalchemy.orm import joinedload

    from app.utils.api_object_auth import not_found, require_client_access

    note = (
        ClientNote.query.options(joinedload(ClientNote.client), joinedload(ClientNote.author))
        .filter_by(id=note_id)
        .first()
    )
    if not note:
        return not_found("Note not found")
    err = require_client_access(note.client_id, edit=True)
    if err:
        return err

    data = request.get_json() or {}
    new_content = (data.get("content") or "").strip()
    if not new_content:
        return jsonify({"error": "content is required"}), 400
    if not (g.api_user.is_admin or note.user_id == g.api_user.id):
        return forbidden_response("Access denied")
    note.content = new_content
    if "is_important" in data:
        note.is_important = bool(data["is_important"])
    db.session.commit()
    return jsonify({"message": "Client note updated successfully", "note": note.to_dict()})


@api_v1_bp.route("/client-notes/<int:note_id>", methods=["DELETE"])
@require_api_token("write:clients")
def delete_client_note(note_id):
    blocked = _require_module_enabled_for_api("clients")
    if blocked:
        return blocked
    from sqlalchemy.orm import joinedload

    from app.utils.api_object_auth import not_found, require_client_access

    note = (
        ClientNote.query.options(joinedload(ClientNote.client), joinedload(ClientNote.author))
        .filter_by(id=note_id)
        .first()
    )
    if not note:
        return not_found("Note not found")
    err = require_client_access(note.client_id, edit=True)
    if err:
        return err

    if not (g.api_user.is_admin or note.user_id == g.api_user.id):
        return forbidden_response("Access denied")

    db.session.delete(note)
    db.session.commit()
    return jsonify({"message": "Client note deleted successfully"})


# ==================== Project Costs ====================


@api_v1_bp.route("/projects/<int:project_id>/costs", methods=["GET"])
@require_api_token("read:projects")
def list_project_costs(project_id):
    """List project costs (paginated)"""
    from app.utils.api_object_auth import require_project_access

    err = require_project_access(project_id)
    if err:
        return err
    start_date = _parse_date(request.args.get("start_date"))
    end_date = _parse_date(request.args.get("end_date"))
    user_id = request.args.get("user_id", type=int)
    billable_only = request.args.get("billable_only", "false").lower() == "true"
    from sqlalchemy.orm import joinedload

    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 50, type=int)

    query = ProjectCost.query.options(joinedload(ProjectCost.project), joinedload(ProjectCost.user))
    query = query.filter(ProjectCost.project_id == project_id)

    if start_date:
        query = query.filter(ProjectCost.cost_date >= start_date)
    if end_date:
        query = query.filter(ProjectCost.cost_date <= end_date)
    if user_id:
        query = query.filter(ProjectCost.user_id == user_id)
    if billable_only:
        query = query.filter(ProjectCost.billable == True)

    query = query.order_by(ProjectCost.cost_date.desc(), ProjectCost.created_at.desc())

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    pagination_dict = {
        "page": pagination.page,
        "per_page": pagination.per_page,
        "total": pagination.total,
        "pages": pagination.pages,
        "has_next": pagination.has_next,
        "has_prev": pagination.has_prev,
        "next_page": pagination.page + 1 if pagination.has_next else None,
        "prev_page": pagination.page - 1 if pagination.has_prev else None,
    }

    return jsonify({"costs": [c.to_dict() for c in pagination.items], "pagination": pagination_dict})


@api_v1_bp.route("/projects/<int:project_id>/costs", methods=["POST"])
@require_api_token("write:projects")
def create_project_cost(project_id):
    """Create project cost"""
    from app.utils.api_object_auth import require_project_access

    err = require_project_access(project_id, edit=True)
    if err:
        return err
    data = request.get_json() or {}
    required = ["description", "amount", "cost_date"]
    missing = [f for f in required if not data.get(f)]
    if not data.get("category_id") and not data.get("category"):
        missing.insert(1, "category")
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400
    from decimal import Decimal

    try:
        amount = Decimal(str(data["amount"]))
    except Exception:
        return jsonify({"error": "Invalid amount"}), 400
    cost_date = _parse_date(data.get("cost_date"))
    if not cost_date:
        return jsonify({"error": "Invalid cost_date"}), 400
    cost = ProjectCost(
        project_id=project_id,
        user_id=g.api_user.id,
        description=data["description"],
        category=None,
        amount=amount,
        cost_date=cost_date,
        billable=bool(data.get("billable", True)),
        notes=data.get("notes"),
        currency_code=data.get("currency_code", "EUR"),
    )
    category_error = cost.set_category_from_input(data.get("category_id"), data.get("category"))
    if category_error:
        return jsonify({"error": category_error}), 400
    db.session.add(cost)
    db.session.commit()
    return jsonify({"message": "Project cost created successfully", "cost": cost.to_dict()}), 201


@api_v1_bp.route("/project-costs/<int:cost_id>", methods=["GET"])
@require_api_token("read:projects")
def get_project_cost(cost_id):
    from sqlalchemy.orm import joinedload

    from app.utils.api_object_auth import not_found, require_project_access

    cost = (
        ProjectCost.query.options(joinedload(ProjectCost.project), joinedload(ProjectCost.user))
        .filter_by(id=cost_id)
        .first()
    )
    if not cost:
        return not_found("Project cost not found")
    err = require_project_access(cost.project_id)
    if err:
        return err

    return jsonify({"cost": cost.to_dict()})


@api_v1_bp.route("/project-costs/<int:cost_id>", methods=["PUT", "PATCH"])
@require_api_token("write:projects")
def update_project_cost(cost_id):
    from sqlalchemy.orm import joinedload

    from app.utils.api_object_auth import not_found, require_project_access

    cost = (
        ProjectCost.query.options(joinedload(ProjectCost.project), joinedload(ProjectCost.user))
        .filter_by(id=cost_id)
        .first()
    )
    if not cost:
        return not_found("Project cost not found")
    err = require_project_access(cost.project_id, edit=True)
    if err:
        return err
    data = request.get_json() or {}
    # An issued invoice bills this cost: its amount, date and billable flag stay
    from decimal import Decimal as _Decimal

    from app.services.invoice_costs_service import InvoiceCostsService

    changes = {}
    if "amount" in data:
        try:
            changes["amount"] = _Decimal(str(data["amount"]))
        except (ValueError, TypeError, InvalidOperation):
            return validation_error_response({"amount": ["Invalid value."]}, message="Invalid amount")
    if "cost_date" in data and _parse_date(data["cost_date"]):
        changes["date"] = _parse_date(data["cost_date"])
    if "billable" in data:
        changes["billable"] = data["billable"]
    if "currency_code" in data:
        changes["currency_code"] = data["currency_code"]
    locked = InvoiceCostsService().edit_lock(cost, **changes)
    if locked:
        return error_response(
            InvoiceCostsService.lock_message(cost, locked), status_code=409, error_code="cost_invoiced"
        )
    for field in ("description", "currency_code", "notes", "billable"):
        if field in data:
            setattr(cost, field, data[field])
    if "category_id" in data or "category" in data:
        category_error = cost.set_category_from_input(data.get("category_id"), data.get("category"))
        if category_error:
            return validation_error_response({"category": [category_error]}, message=category_error)
    if "amount" in data:
        try:
            from decimal import Decimal

            cost.amount = Decimal(str(data["amount"]))
        except (ValueError, TypeError, InvalidOperation):
            return validation_error_response({"amount": ["Invalid value."]}, message="Invalid amount")
    if "cost_date" in data:
        parsed = _parse_date(data["cost_date"])
        if parsed:
            cost.cost_date = parsed
    InvoiceCostsService().record_changed(cost)
    db.session.commit()
    return jsonify({"message": "Project cost updated successfully", "cost": cost.to_dict()})


@api_v1_bp.route("/project-costs/<int:cost_id>", methods=["DELETE"])
@require_api_token("write:projects")
def delete_project_cost(cost_id):
    from sqlalchemy.orm import joinedload

    from app.utils.api_object_auth import not_found, require_project_access

    cost = (
        ProjectCost.query.options(joinedload(ProjectCost.project), joinedload(ProjectCost.user))
        .filter_by(id=cost_id)
        .first()
    )
    if not cost:
        return not_found("Project cost not found")
    err = require_project_access(cost.project_id, edit=True)
    if err:
        return err
    from app.services.invoice_costs_service import InvoiceCostsService

    locked = InvoiceCostsService().edit_lock(cost, delete=True)
    if locked:
        return error_response(
            InvoiceCostsService.lock_message(cost, locked), status_code=409, error_code="cost_invoiced"
        )

    db.session.delete(cost)
    db.session.commit()
    return jsonify({"message": "Project cost deleted successfully"})


# ==================== Recurring Project Costs ====================


@api_v1_bp.route("/projects/<int:project_id>/recurring-costs", methods=["GET"])
@require_api_token("read:projects")
def list_recurring_project_costs(project_id):
    """List recurring project cost templates."""
    from app.utils.api_object_auth import require_project_access

    err = require_project_access(project_id)
    if err:
        return err

    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 50, type=int)

    query = RecurringProjectCost.query.filter(RecurringProjectCost.project_id == project_id)
    is_active = request.args.get("is_active")
    if is_active is not None:
        query = query.filter(RecurringProjectCost.is_active == (is_active.lower() == "true"))

    query = query.order_by(RecurringProjectCost.next_run_date.asc())
    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    pagination_dict = {
        "page": pagination.page,
        "per_page": pagination.per_page,
        "total": pagination.total,
        "pages": pagination.pages,
        "has_next": pagination.has_next,
        "has_prev": pagination.has_prev,
        "next_page": pagination.page + 1 if pagination.has_next else None,
        "prev_page": pagination.page - 1 if pagination.has_prev else None,
    }
    return jsonify(
        {
            "recurring_costs": [item.to_dict() for item in pagination.items],
            "pagination": pagination_dict,
        }
    )


@api_v1_bp.route("/projects/<int:project_id>/recurring-costs", methods=["POST"])
@require_api_token("write:projects")
def create_recurring_project_cost(project_id):
    """Create a recurring project cost template."""
    from app.utils.api_object_auth import require_project_access

    err = require_project_access(project_id, edit=True)
    if err:
        return err

    data = request.get_json() or {}
    required = ["description", "amount", "frequency", "next_run_date"]
    missing = [field for field in required if not data.get(field)]
    if not data.get("category_id") and not data.get("category"):
        missing.insert(1, "category")
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400

    freq = (data.get("frequency") or "").lower()
    if freq not in ("daily", "weekly", "monthly", "yearly"):
        return jsonify({"error": "Invalid frequency"}), 400

    next_date = _parse_date(data.get("next_run_date"))
    if not next_date:
        return jsonify({"error": "Invalid next_run_date (YYYY-MM-DD)"}), 400

    try:
        amount = Decimal(str(data["amount"]))
    except (ValueError, TypeError, InvalidOperation):
        return jsonify({"error": "Invalid amount"}), 400

    recurring = RecurringProjectCost(
        project_id=project_id,
        user_id=g.api_user.id,
        description=data["description"],
        category=None,
        amount=amount,
        frequency=freq,
        next_run_date=next_date,
        interval=data.get("interval", 1),
        end_date=_parse_date(data.get("end_date")),
        billable=bool(data.get("billable", True)),
        currency_code=data.get("currency_code", "EUR"),
        is_active=bool(data.get("is_active", True)),
    )
    category_error = recurring.set_category_from_input(data.get("category_id"), data.get("category"))
    if category_error:
        return jsonify({"error": category_error}), 400
    db.session.add(recurring)
    db.session.commit()
    return (
        jsonify({"message": "Recurring project cost created successfully", "recurring_cost": recurring.to_dict()}),
        201,
    )


@api_v1_bp.route("/projects/<int:project_id>/recurring-costs/<int:rid>", methods=["GET"])
@require_api_token("read:projects")
def get_recurring_project_cost(project_id, rid):
    from app.utils.api_object_auth import require_project_access

    err = require_project_access(project_id)
    if err:
        return err
    recurring = RecurringProjectCost.query.filter_by(id=rid, project_id=project_id).first_or_404()
    return jsonify({"recurring_cost": recurring.to_dict()})


@api_v1_bp.route("/projects/<int:project_id>/recurring-costs/<int:rid>", methods=["PUT", "PATCH"])
@require_api_token("write:projects")
def update_recurring_project_cost(project_id, rid):
    from app.utils.api_object_auth import require_project_access

    err = require_project_access(project_id, edit=True)
    if err:
        return err
    recurring = RecurringProjectCost.query.filter_by(id=rid, project_id=project_id).first_or_404()
    data = request.get_json() or {}

    for field in ("description", "currency_code"):
        if field in data:
            setattr(recurring, field, data[field])
    if "category_id" in data or "category" in data:
        category_error = recurring.set_category_from_input(data.get("category_id"), data.get("category"))
        if category_error:
            return validation_error_response({"category": [category_error]}, message=category_error)
    if "frequency" in data and data["frequency"] in ("daily", "weekly", "monthly", "yearly"):
        recurring.frequency = data["frequency"]
    if "interval" in data:
        try:
            recurring.interval = int(data["interval"])
        except (ValueError, TypeError):
            return validation_error_response({"interval": ["Invalid value."]}, message="Invalid interval")
    if "next_run_date" in data:
        parsed = _parse_date(data["next_run_date"])
        if parsed:
            if parsed != recurring.next_run_date:
                recurring.start_date = parsed
            recurring.next_run_date = parsed
    if "start_date" in data:
        parsed_start = _parse_date(data["start_date"])
        if parsed_start:
            recurring.start_date = parsed_start
    if "end_date" in data:
        recurring.end_date = _parse_date(data["end_date"])
    for bfield in ("billable", "is_active"):
        if bfield in data:
            setattr(recurring, bfield, bool(data[bfield]))
    if "amount" in data:
        try:
            recurring.amount = Decimal(str(data["amount"]))
        except (ValueError, TypeError, InvalidOperation):
            return validation_error_response({"amount": ["Invalid value."]}, message="Invalid amount")

    db.session.commit()
    return jsonify({"message": "Recurring project cost updated successfully", "recurring_cost": recurring.to_dict()})


@api_v1_bp.route("/projects/<int:project_id>/recurring-costs/<int:rid>", methods=["DELETE"])
@require_api_token("write:projects")
def delete_recurring_project_cost(project_id, rid):
    from app.utils.api_object_auth import require_project_access

    err = require_project_access(project_id, edit=True)
    if err:
        return err
    recurring = RecurringProjectCost.query.filter_by(id=rid, project_id=project_id).first_or_404()
    db.session.delete(recurring)
    db.session.commit()
    return jsonify({"message": "Recurring project cost deleted successfully"})


@api_v1_bp.route("/projects/<int:project_id>/recurring-costs/<int:rid>/generate", methods=["POST"])
@require_api_token("write:projects")
def generate_recurring_project_cost(project_id, rid):
    from app.utils.api_object_auth import require_project_access

    err = require_project_access(project_id, edit=True)
    if err:
        return err
    recurring = RecurringProjectCost.query.filter_by(id=rid, project_id=project_id).first_or_404()
    data = request.get_json(silent=True) or {}
    force = bool(data.get("force", True))  # API generate was always a manual force
    cost = recurring.generate_cost(force=force)
    if not cost:
        return jsonify({"message": "No cost generated (not due yet or inactive)"}), 200
    db.session.commit()
    return jsonify({"message": "Project cost generated successfully", "cost": cost.to_dict()}), 201


# ==================== Shared Report Links ====================


@api_v1_bp.route("/reports/saved/<int:view_id>/share", methods=["POST"])
@require_api_token("write:reports")
def create_shared_report_link(view_id):
    """Create a public share link for a saved report view."""
    saved_view = SavedReportView.query.get_or_404(view_id)
    if saved_view.owner_id != g.api_user.id and not g.api_user.is_admin:
        return jsonify({"error": "Access denied"}), 403

    data = request.get_json(silent=True) or {}
    expiry = (data.get("expiry") or "never").lower()
    expires_in_days = None
    if expiry == "7d":
        expires_in_days = 7
    elif expiry == "30d":
        expires_in_days = 30
    elif expiry not in ("never", ""):
        return jsonify({"error": "Invalid expiry option"}), 400

    password = (data.get("password") or "").strip() or None
    service = SharedReportService()
    link = service.create_link(
        saved_view=saved_view,
        created_by_id=g.api_user.id,
        expires_in_days=expires_in_days,
        password=password,
    )
    db.session.commit()
    url = service.get_public_url(link)
    return (
        jsonify(
            {
                "message": "Share link created successfully",
                "link": link.to_dict(include_url=True),
                "url": url,
            }
        ),
        201,
    )


@api_v1_bp.route("/reports/saved/<int:view_id>/share/<token>", methods=["DELETE"])
@require_api_token("write:reports")
def revoke_shared_report_link(view_id, token):
    """Revoke a shared report link."""
    saved_view = SavedReportView.query.get_or_404(view_id)
    if saved_view.owner_id != g.api_user.id and not g.api_user.is_admin:
        return jsonify({"error": "Access denied"}), 403

    service = SharedReportService()
    if not service.revoke_link(view_id, token):
        return jsonify({"error": "Share link not found"}), 404
    return jsonify({"message": "Share link revoked successfully"})


# ==================== Tax Rules (Admin) ====================


@api_v1_bp.route("/tax-rules", methods=["GET"])
@require_api_token("admin:all")
def list_tax_rules():
    """List tax rules (admin)"""
    rules = TaxRule.query.order_by(TaxRule.created_at.desc()).all()
    return jsonify(
        {
            "tax_rules": [
                {
                    "id": r.id,
                    "name": r.name,
                    "country": r.country,
                    "region": r.region,
                    "client_id": r.client_id,
                    "project_id": r.project_id,
                    "tax_code": r.tax_code,
                    "rate_percent": float(r.rate_percent),
                    "compound": r.compound,
                    "inclusive": r.inclusive,
                    "start_date": r.start_date.isoformat() if r.start_date else None,
                    "end_date": r.end_date.isoformat() if r.end_date else None,
                    "active": r.active,
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in rules
            ]
        }
    )


@api_v1_bp.route("/tax-rules", methods=["POST"])
@require_api_token("admin:all")
def create_tax_rule():
    data = request.get_json() or {}
    required = ["name", "rate_percent"]
    missing = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400
    from decimal import Decimal

    try:
        rate = Decimal(str(data["rate_percent"]))
    except Exception:
        return jsonify({"error": "Invalid rate_percent"}), 400
    rule = TaxRule(
        name=data["name"],
        country=data.get("country"),
        region=data.get("region"),
        client_id=data.get("client_id"),
        project_id=data.get("project_id"),
        tax_code=data.get("tax_code"),
        rate_percent=rate,
        compound=bool(data.get("compound", False)),
        inclusive=bool(data.get("inclusive", False)),
        start_date=_parse_date(data.get("start_date")),
        end_date=_parse_date(data.get("end_date")),
        active=bool(data.get("active", True)),
    )
    db.session.add(rule)
    db.session.commit()
    return jsonify({"message": "Tax rule created successfully", "tax_rule": {"id": rule.id}}), 201


@api_v1_bp.route("/tax-rules/<int:rule_id>", methods=["PUT", "PATCH"])
@require_api_token("admin:all")
def update_tax_rule(rule_id):
    from sqlalchemy.orm import joinedload

    rule = (
        TaxRule.query.options(joinedload(TaxRule.client), joinedload(TaxRule.project))
        .filter_by(id=rule_id)
        .first_or_404()
    )

    data = request.get_json() or {}
    for field in (
        "name",
        "country",
        "region",
        "client_id",
        "project_id",
        "tax_code",
        "compound",
        "inclusive",
        "active",
    ):
        if field in data:
            setattr(rule, field, data[field])
    if "rate_percent" in data:
        try:
            from decimal import Decimal

            rule.rate_percent = Decimal(str(data["rate_percent"]))
        except Exception:
            pass
    if "start_date" in data:
        rule.start_date = _parse_date(data["start_date"])
    if "end_date" in data:
        rule.end_date = _parse_date(data["end_date"])
    db.session.commit()
    return jsonify({"message": "Tax rule updated successfully"})


@api_v1_bp.route("/tax-rules/<int:rule_id>", methods=["DELETE"])
@require_api_token("admin:all")
def delete_tax_rule(rule_id):
    rule = TaxRule.query.get_or_404(rule_id)
    db.session.delete(rule)
    db.session.commit()
    return jsonify({"message": "Tax rule deleted successfully"})


# ==================== Currencies & Exchange Rates ====================


@api_v1_bp.route("/currencies", methods=["GET"])
@require_api_token("read:invoices")
def list_currencies():
    cur_list = Currency.query.order_by(Currency.code.asc()).all()
    return jsonify(
        {
            "currencies": [
                {
                    "code": c.code,
                    "name": c.name,
                    "symbol": c.symbol,
                    "decimal_places": c.decimal_places,
                    "is_active": c.is_active,
                }
                for c in cur_list
            ]
        }
    )


@api_v1_bp.route("/currencies", methods=["POST"])
@require_api_token("admin:all")
def create_currency():
    data = request.get_json() or {}
    required = ["code", "name"]
    missing = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400
    code = data["code"].upper().strip()
    if Currency.query.get(code):
        return jsonify({"error": "Currency already exists"}), 400
    cur = Currency(
        code=code,
        name=data["name"],
        symbol=data.get("symbol"),
        decimal_places=int(data.get("decimal_places", 2)),
        is_active=bool(data.get("is_active", True)),
    )
    db.session.add(cur)
    db.session.commit()
    return jsonify({"message": "Currency created successfully", "currency": {"code": cur.code}}), 201


@api_v1_bp.route("/currencies/<string:code>", methods=["PUT", "PATCH"])
@require_api_token("admin:all")
def update_currency(code):
    cur = Currency.query.get_or_404(code.upper())
    data = request.get_json() or {}
    for field in ("name", "symbol", "decimal_places", "is_active"):
        if field in data:
            setattr(cur, field, data[field])
    db.session.commit()
    return jsonify({"message": "Currency updated successfully"})


@api_v1_bp.route("/exchange-rates", methods=["GET"])
@require_api_token("read:invoices")
def list_exchange_rates():
    base = request.args.get("base_code")
    quote = request.args.get("quote_code")
    date_str = request.args.get("date")
    q = ExchangeRate.query
    if base:
        q = q.filter(ExchangeRate.base_code == base.upper())
    if quote:
        q = q.filter(ExchangeRate.quote_code == quote.upper())
    if date_str:
        d = _parse_date(date_str)
        if d:
            q = q.filter(ExchangeRate.date == d)
    rates = q.order_by(ExchangeRate.date.desc()).limit(200).all()
    return jsonify(
        {
            "exchange_rates": [
                {
                    "id": r.id,
                    "base_code": r.base_code,
                    "quote_code": r.quote_code,
                    "rate": float(r.rate),
                    "date": r.date.isoformat(),
                    "source": r.source,
                }
                for r in rates
            ]
        }
    )


@api_v1_bp.route("/exchange-rates", methods=["POST"])
@require_api_token("admin:all")
def create_exchange_rate():
    data = request.get_json() or {}
    required = ["base_code", "quote_code", "rate", "date"]
    missing = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400
    from decimal import Decimal

    try:
        rate_val = Decimal(str(data["rate"]))
    except Exception:
        return jsonify({"error": "Invalid rate"}), 400
    d = _parse_date(data["date"])
    if not d:
        return jsonify({"error": "Invalid date"}), 400
    base_code = data["base_code"].upper()
    quote_code = data["quote_code"].upper()
    if not Currency.query.get(base_code) or not Currency.query.get(quote_code):
        return jsonify({"error": "Base and quote currencies must exist before creating an exchange rate"}), 400
    er = ExchangeRate(
        base_code=base_code,
        quote_code=quote_code,
        rate=rate_val,
        date=d,
        source=data.get("source"),
    )
    db.session.add(er)
    db.session.commit()
    return jsonify({"message": "Exchange rate created successfully", "exchange_rate": {"id": er.id}}), 201


@api_v1_bp.route("/exchange-rates/<int:rate_id>", methods=["PUT", "PATCH"])
@require_api_token("admin:all")
def update_exchange_rate(rate_id):
    er = ExchangeRate.query.get_or_404(rate_id)
    data = request.get_json() or {}
    if "rate" in data:
        try:
            from decimal import Decimal

            er.rate = Decimal(str(data["rate"]))
        except (ValueError, TypeError, InvalidOperation):
            return validation_error_response({"rate": ["Invalid value."]}, message="Invalid rate")
    if "date" in data:
        d = _parse_date(data["date"])
        if d:
            er.date = d
    if "source" in data:
        er.source = data["source"]
    db.session.commit()
    return jsonify({"message": "Exchange rate updated successfully"})


# Favorites and activities: see api_v1_favorites.py, api_v1_activities.py

# ==================== Invoice PDF Templates (Admin) ====================


@api_v1_bp.route("/invoice-pdf-templates", methods=["GET"])
@require_api_token("admin:all")
def list_invoice_pdf_templates():
    templates = InvoicePDFTemplate.get_all_templates()
    return jsonify({"templates": [t.to_dict() for t in templates]})


@api_v1_bp.route("/invoice-pdf-templates/<string:page_size>", methods=["GET"])
@require_api_token("admin:all")
def get_invoice_pdf_template(page_size):
    tpl = InvoicePDFTemplate.get_template(page_size)
    return jsonify({"template": tpl.to_dict()})


# ==================== Invoice Templates (Admin) ====================


@api_v1_bp.route("/invoice-templates", methods=["GET"])
@require_api_token("admin:all")
def list_invoice_templates():
    """List invoice templates (admin)"""
    templates = InvoiceTemplate.query.order_by(InvoiceTemplate.name.asc()).all()
    return jsonify(
        {
            "templates": [
                {
                    "id": t.id,
                    "name": t.name,
                    "description": t.description,
                    "html": t.html or "",
                    "css": t.css or "",
                    "is_default": t.is_default,
                    "created_at": t.created_at.isoformat() if t.created_at else None,
                    "updated_at": t.updated_at.isoformat() if t.updated_at else None,
                }
                for t in templates
            ]
        }
    )


@api_v1_bp.route("/invoice-templates/<int:template_id>", methods=["GET"])
@require_api_token("admin:all")
def get_invoice_template(template_id):
    t = InvoiceTemplate.query.get_or_404(template_id)
    return jsonify(
        {
            "template": {
                "id": t.id,
                "name": t.name,
                "description": t.description,
                "html": t.html or "",
                "css": t.css or "",
                "is_default": t.is_default,
                "created_at": t.created_at.isoformat() if t.created_at else None,
                "updated_at": t.updated_at.isoformat() if t.updated_at else None,
            }
        }
    )


@api_v1_bp.route("/invoice-templates", methods=["POST"])
@require_api_token("admin:all")
def create_invoice_template():
    data = request.get_json() or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "name is required"}), 400
    # Enforce unique name
    if InvoiceTemplate.query.filter_by(name=name).first():
        return jsonify({"error": "Template name already exists"}), 400
    is_default = bool(data.get("is_default", False))
    if is_default:
        InvoiceTemplate.query.update({InvoiceTemplate.is_default: False})
    t = InvoiceTemplate(
        name=name,
        description=(data.get("description") or "").strip() or None,
        html=(data.get("html") or "").strip() or None,
        css=(data.get("css") or "").strip() or None,
        is_default=is_default,
    )
    db.session.add(t)
    db.session.commit()
    return jsonify({"message": "Invoice template created successfully", "template": {"id": t.id}}), 201


@api_v1_bp.route("/invoice-templates/<int:template_id>", methods=["PUT", "PATCH"])
@require_api_token("admin:all")
def update_invoice_template(template_id):
    t = InvoiceTemplate.query.get_or_404(template_id)
    data = request.get_json() or {}
    if "name" in data:
        name = (data.get("name") or "").strip()
        if not name:
            return jsonify({"error": "name cannot be empty"}), 400
        # Check duplicate name
        existing = InvoiceTemplate.query.filter(InvoiceTemplate.name == name, InvoiceTemplate.id != template_id).first()
        if existing:
            return jsonify({"error": "Template name already exists"}), 400
        t.name = name
    for field in ("description", "html", "css"):
        if field in data:
            setattr(t, field, (data.get(field) or "").strip() or None)
    if "is_default" in data and bool(data["is_default"]):
        # set this as default, unset others
        InvoiceTemplate.query.filter(InvoiceTemplate.id != template_id).update({InvoiceTemplate.is_default: False})
        t.is_default = True
    db.session.commit()
    return jsonify({"message": "Invoice template updated successfully"})


@api_v1_bp.route("/invoice-templates/<int:template_id>", methods=["DELETE"])
@require_api_token("admin:all")
def delete_invoice_template(template_id):
    t = InvoiceTemplate.query.get_or_404(template_id)
    # In a stricter implementation, we could prevent deletion if referenced
    db.session.delete(t)
    db.session.commit()
    return jsonify({"message": "Invoice template deleted successfully"})


# ==================== Recurring Invoices ====================


@api_v1_bp.route("/recurring-invoices", methods=["GET"])
@require_api_token("read:recurring_invoices")
def list_recurring_invoices():
    """List recurring invoice templates
    ---
    tags:
      - RecurringInvoices
    """
    from sqlalchemy.orm import joinedload

    from app.utils.api_object_auth import api_user_is_admin

    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 50, type=int)

    query = RecurringInvoice.query.options(joinedload(RecurringInvoice.project), joinedload(RecurringInvoice.client))
    if not api_user_is_admin():
        query = query.filter(RecurringInvoice.created_by == g.api_user.id)

    is_active = request.args.get("is_active")
    if is_active is not None:
        query = query.filter(RecurringInvoice.is_active == (is_active.lower() == "true"))
    client_id = request.args.get("client_id", type=int)
    if client_id:
        query = query.filter(RecurringInvoice.client_id == client_id)
    project_id = request.args.get("project_id", type=int)
    if project_id:
        query = query.filter(RecurringInvoice.project_id == project_id)

    query = query.order_by(RecurringInvoice.created_at.desc())

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    pagination_dict = {
        "page": pagination.page,
        "per_page": pagination.per_page,
        "total": pagination.total,
        "pages": pagination.pages,
        "has_next": pagination.has_next,
        "has_prev": pagination.has_prev,
        "next_page": pagination.page + 1 if pagination.has_next else None,
        "prev_page": pagination.page - 1 if pagination.has_prev else None,
    }

    return jsonify({"recurring_invoices": [ri.to_dict() for ri in pagination.items], "pagination": pagination_dict})


@api_v1_bp.route("/recurring-invoices/<int:ri_id>", methods=["GET"])
@require_api_token("read:recurring_invoices")
def get_recurring_invoice(ri_id):
    """Get a recurring invoice template"""
    from sqlalchemy.orm import joinedload

    from app.utils.api_object_auth import api_user_is_admin, not_found

    ri = (
        RecurringInvoice.query.options(joinedload(RecurringInvoice.project), joinedload(RecurringInvoice.client))
        .filter_by(id=ri_id)
        .first()
    )
    if not ri or (not api_user_is_admin() and ri.created_by != g.api_user.id):
        return not_found("Recurring invoice not found")

    return jsonify({"recurring_invoice": ri.to_dict()})


@api_v1_bp.route("/recurring-invoices", methods=["POST"])
@require_api_token("write:recurring_invoices")
def create_recurring_invoice():
    """Create a recurring invoice template
    ---
    tags:
      - RecurringInvoices
    """
    data = request.get_json() or {}
    required = ["name", "project_id", "client_id", "client_name", "frequency", "next_run_date"]
    missing = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400
    freq = (data.get("frequency") or "").lower()
    if freq not in ("daily", "weekly", "monthly", "yearly"):
        return jsonify({"error": "Invalid frequency"}), 400
    next_date = _parse_date(data.get("next_run_date"))
    if not next_date:
        return jsonify({"error": "Invalid next_run_date (YYYY-MM-DD)"}), 400
    from app.utils.scope_filter import user_can_access_client, user_can_access_project

    if not user_can_access_project(g.api_user, int(data["project_id"])) or not user_can_access_client(
        g.api_user, int(data["client_id"])
    ):
        return forbidden_response("Access denied")
    start_date = _parse_date(data.get("start_date")) or next_date
    ri = RecurringInvoice(
        name=data["name"],
        project_id=data["project_id"],
        client_id=data["client_id"],
        frequency=freq,
        next_run_date=next_date,
        start_date=start_date,
        created_by=g.api_user.id,
        interval=data.get("interval", 1),
        end_date=_parse_date(data.get("end_date")),
        client_name=data["client_name"],
        client_email=data.get("client_email"),
        client_address=data.get("client_address"),
        due_date_days=data.get("due_date_days", 30),
        tax_rate=data.get("tax_rate", 0),
        currency_code=data.get("currency_code", "EUR"),
        notes=data.get("notes"),
        terms=data.get("terms"),
        template_id=data.get("template_id"),
        auto_send=bool(data.get("auto_send", False)),
        auto_include_time_entries=bool(data.get("auto_include_time_entries", True)),
        is_active=bool(data.get("is_active", True)),
    )
    db.session.add(ri)
    db.session.commit()
    return jsonify({"message": "Recurring invoice created successfully", "recurring_invoice": ri.to_dict()}), 201


@api_v1_bp.route("/recurring-invoices/<int:ri_id>", methods=["PUT", "PATCH"])
@require_api_token("write:recurring_invoices")
def update_recurring_invoice(ri_id):
    """Update a recurring invoice template"""
    from sqlalchemy.orm import joinedload

    from app.utils.api_object_auth import api_user_is_admin, not_found

    ri = (
        RecurringInvoice.query.options(joinedload(RecurringInvoice.project), joinedload(RecurringInvoice.client))
        .filter_by(id=ri_id)
        .first()
    )
    if not ri or (not api_user_is_admin() and ri.created_by != g.api_user.id):
        return not_found("Recurring invoice not found")

    data = request.get_json() or {}
    for field in ("name", "client_name", "client_email", "client_address", "notes", "terms", "currency_code"):
        if field in data:
            setattr(ri, field, data[field])
    if "frequency" in data and data["frequency"] in ("daily", "weekly", "monthly", "yearly"):
        ri.frequency = data["frequency"]
    if "interval" in data:
        try:
            ri.interval = int(data["interval"])
        except (ValueError, TypeError):
            return validation_error_response({"interval": ["Invalid value."]}, message="Invalid interval")
    if "next_run_date" in data:
        parsed = _parse_date(data["next_run_date"])
        if parsed:
            if parsed != ri.next_run_date:
                ri.start_date = parsed
            ri.next_run_date = parsed
    if "start_date" in data:
        parsed_start = _parse_date(data["start_date"])
        if parsed_start:
            ri.start_date = parsed_start
    if "end_date" in data:
        ri.end_date = _parse_date(data["end_date"])
    for bfield in ("auto_send", "auto_include_time_entries", "is_active"):
        if bfield in data:
            setattr(ri, bfield, bool(data[bfield]))
    if "due_date_days" in data:
        try:
            ri.due_date_days = int(data["due_date_days"])
        except (ValueError, TypeError):
            return validation_error_response({"due_date_days": ["Invalid value."]}, message="Invalid due_date_days")
    if "tax_rate" in data:
        try:
            from decimal import Decimal

            ri.tax_rate = Decimal(str(data["tax_rate"]))
        except (ValueError, TypeError, InvalidOperation):
            return validation_error_response({"tax_rate": ["Invalid value."]}, message="Invalid tax_rate")
    db.session.commit()
    return jsonify({"message": "Recurring invoice updated successfully", "recurring_invoice": ri.to_dict()})


@api_v1_bp.route("/recurring-invoices/<int:ri_id>", methods=["DELETE"])
@require_api_token("write:recurring_invoices")
def delete_recurring_invoice(ri_id):
    """Deactivate a recurring invoice template"""
    from app.utils.api_object_auth import api_user_is_admin, not_found

    ri = RecurringInvoice.query.get(ri_id)
    if not ri or (not api_user_is_admin() and ri.created_by != g.api_user.id):
        return not_found("Recurring invoice not found")
    ri.is_active = False
    db.session.commit()
    return jsonify({"message": "Recurring invoice deactivated successfully"})


@api_v1_bp.route("/recurring-invoices/<int:ri_id>/generate", methods=["POST"])
@require_api_token("write:recurring_invoices")
def generate_from_recurring_invoice(ri_id):
    """Generate an invoice from a recurring template.

    Pass ``{"force": true}`` to generate even when not due (manual generate).
    """
    from app.utils.api_object_auth import api_user_is_admin, not_found

    ri = RecurringInvoice.query.get(ri_id)
    if not ri or (not api_user_is_admin() and ri.created_by != g.api_user.id):
        return not_found("Recurring invoice not found")
    data = request.get_json(silent=True) or {}
    force = bool(data.get("force", False))
    invoice = ri.generate_invoice(force=force)
    if not invoice:
        return jsonify({"message": "No invoice generated (not due yet or inactive)"}), 200
    db.session.commit()
    return jsonify({"message": "Invoice generated successfully", "invoice": invoice.to_dict()}), 201


# ==================== Credit Notes ====================


@api_v1_bp.route("/credit-notes", methods=["GET"])
@require_api_token("read:invoices")
def list_credit_notes():
    """List credit notes
    ---
    tags:
      - CreditNotes
    """
    from sqlalchemy.orm import joinedload

    from app.utils.api_object_auth import filter_credit_notes_query, require_invoice_access

    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 50, type=int)

    query = CreditNote.query.options(joinedload(CreditNote.invoice))

    invoice_id = request.args.get("invoice_id", type=int)
    if invoice_id:
        inv = Invoice.query.get(invoice_id)
        err = require_invoice_access(inv)
        if err:
            return err
        query = query.filter(CreditNote.invoice_id == invoice_id)

    query = filter_credit_notes_query(query)
    query = query.order_by(CreditNote.created_at.desc())

    pagination = query.paginate(page=page, per_page=per_page, error_out=False)
    pagination_dict = {
        "page": pagination.page,
        "per_page": pagination.per_page,
        "total": pagination.total,
        "pages": pagination.pages,
        "has_next": pagination.has_next,
        "has_prev": pagination.has_prev,
        "next_page": pagination.page + 1 if pagination.has_next else None,
        "prev_page": pagination.page - 1 if pagination.has_prev else None,
    }

    return jsonify(
        {
            "credit_notes": [
                {
                    "id": cn.id,
                    "invoice_id": cn.invoice_id,
                    "credit_number": cn.credit_number,
                    "amount": float(cn.amount),
                    "reason": cn.reason,
                    "created_by": cn.created_by,
                    "created_at": cn.created_at.isoformat() if cn.created_at else None,
                }
                for cn in pagination.items
            ],
            "pagination": pagination_dict,
        }
    )


@api_v1_bp.route("/credit-notes/<int:cn_id>", methods=["GET"])
@require_api_token("read:invoices")
def get_credit_note(cn_id):
    """Get credit note"""
    from sqlalchemy.orm import joinedload

    from app.utils.api_object_auth import not_found, require_invoice_access

    cn = CreditNote.query.options(joinedload(CreditNote.invoice)).filter_by(id=cn_id).first()
    if not cn:
        return not_found("Credit note not found")
    err = require_invoice_access(cn.invoice)
    if err:
        return err

    return jsonify(
        {
            "credit_note": {
                "id": cn.id,
                "invoice_id": cn.invoice_id,
                "credit_number": cn.credit_number,
                "amount": float(cn.amount),
                "reason": cn.reason,
                "created_by": cn.created_by,
                "created_at": cn.created_at.isoformat() if cn.created_at else None,
            }
        }
    )


@api_v1_bp.route("/credit-notes", methods=["POST"])
@require_api_token("write:invoices")
def create_credit_note():
    """Create credit note"""
    from app.utils.api_object_auth import require_invoice_access

    data = request.get_json() or {}
    required = ["invoice_id", "amount"]
    missing = [f for f in required if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400
    inv = Invoice.query.get(data["invoice_id"])
    if not inv:
        return jsonify({"error": "Invalid invoice_id"}), 400
    err = require_invoice_access(inv, write=True)
    if err:
        return err
    from decimal import Decimal

    try:
        amt = Decimal(str(data["amount"]))
    except Exception:
        return jsonify({"error": "Invalid amount"}), 400
    from app.services.credit_note_service import CreditNoteService

    cn = CreditNoteService.create_amount_credit(
        inv,
        g.api_user.id,
        amt,
        reason=data.get("reason"),
        description=data.get("reason") or "Credit",
        auto_issue=False,
    )
    return (
        jsonify(
            {
                "message": "Credit note created successfully",
                "credit_note": {
                    "id": cn.id,
                    "invoice_id": cn.invoice_id,
                    "credit_number": cn.credit_number,
                    "amount": float(cn.amount),
                    "reason": cn.reason,
                    "created_by": cn.created_by,
                    "created_at": cn.created_at.isoformat() if cn.created_at else None,
                },
            }
        ),
        201,
    )


@api_v1_bp.route("/credit-notes/<int:cn_id>", methods=["PUT", "PATCH"])
@require_api_token("write:invoices")
def update_credit_note(cn_id):
    """Update credit note"""
    from sqlalchemy.orm import joinedload

    from app.utils.api_object_auth import not_found, require_invoice_access

    cn = CreditNote.query.options(joinedload(CreditNote.invoice)).filter_by(id=cn_id).first()
    if not cn:
        return not_found("Credit note not found")
    err = require_invoice_access(cn.invoice, write=True)
    if err:
        return err

    data = request.get_json() or {}
    if "reason" in data:
        cn.reason = data["reason"]
    if "amount" in data:
        try:
            from decimal import Decimal

            cn.amount = Decimal(str(data["amount"]))
        except (ValueError, TypeError, InvalidOperation):
            return validation_error_response({"amount": ["Invalid value."]}, message="Invalid amount")
    db.session.commit()
    return jsonify({"message": "Credit note updated successfully"})


@api_v1_bp.route("/credit-notes/<int:cn_id>", methods=["DELETE"])
@require_api_token("write:invoices")
def delete_credit_note(cn_id):
    """Delete credit note"""
    from sqlalchemy.orm import joinedload

    from app.utils.api_object_auth import not_found, require_invoice_access

    cn = CreditNote.query.options(joinedload(CreditNote.invoice)).filter_by(id=cn_id).first()
    if not cn:
        return not_found("Credit note not found")
    err = require_invoice_access(cn.invoice, write=True)
    if err:
        return err

    db.session.delete(cn)
    db.session.commit()
    return jsonify({"message": "Credit note deleted successfully"})


@api_v1_bp.route("/credit-notes/<int:cn_id>/pdf", methods=["GET"])
@require_api_token("read:invoices")
def download_credit_note_pdf_api(cn_id):
    """Download credit note as PDF."""
    from sqlalchemy.orm import joinedload

    from app.utils.api_object_auth import not_found, require_invoice_access
    from app.utils.credit_note_pdf import generate_credit_note_pdf

    cn = CreditNote.query.options(joinedload(CreditNote.invoice)).filter_by(id=cn_id).first()
    if not cn:
        return not_found("Credit note not found")
    err = require_invoice_access(cn.invoice)
    if err:
        return err
    try:
        pdf_bytes = generate_credit_note_pdf(cn)
    except Exception as e:
        current_app.logger.error("Credit note PDF failed for cn=%s: %s", cn_id, e, exc_info=True)
        return error_response("Failed to generate credit note PDF", status_code=500)
    filename = f"credit-note-{cn.credit_number}.pdf"
    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=filename,
    )


@api_v1_bp.route("/credit-notes/<int:cn_id>/ubl", methods=["GET"])
@require_api_token("read:invoices")
def download_credit_note_ubl_api(cn_id):
    """Download credit note as Peppol UBL CreditNote XML."""
    from sqlalchemy.orm import joinedload

    from app.integrations.peppol import PeppolParty, build_peppol_ubl_credit_note_xml
    from app.models import Settings
    from app.utils.api_object_auth import not_found, require_invoice_access

    cn = CreditNote.query.options(joinedload(CreditNote.invoice)).filter_by(id=cn_id).first()
    if not cn:
        return not_found("Credit note not found")
    err = require_invoice_access(cn.invoice)
    if err:
        return err
    invoice = cn.invoice
    try:
        settings = Settings.get_settings()
        supplier = PeppolParty(
            endpoint_id=getattr(settings, "peppol_sender_id", "") or "",
            endpoint_scheme_id=getattr(settings, "peppol_sender_scheme", "0088") or "0088",
            name=getattr(settings, "company_name", "Supplier") or "Supplier",
            tax_id=getattr(settings, "company_tax_id", None),
        )
        customer = PeppolParty(
            endpoint_id=getattr(invoice, "buyer_reference", "") or "",
            endpoint_scheme_id="0088",
            name=invoice.client_name or "Customer",
        )
        xml_str, _ = build_peppol_ubl_credit_note_xml(cn, invoice, supplier, customer)
    except Exception as e:
        current_app.logger.error("Credit note UBL failed for cn=%s: %s", cn_id, e, exc_info=True)
        return error_response("Failed to generate credit note UBL", status_code=500)
    filename = f"credit-note-{cn.credit_number}-ubl.xml"
    return Response(
        xml_str,
        mimetype="application/xml",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ==================== Reports ====================


@api_v1_bp.route("/reports/unbilled", methods=["GET"])
@require_api_token("read:reports")
def report_unbilled():
    """Unbilled time and amount per project (same rate resolution as invoice generation)."""
    from app.services.invoice_service import InvoiceService

    if not g.api_user.is_admin:
        return forbidden_response("Admin access required for unbilled report")

    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")
    start_dt = parse_datetime(start_date) if start_date else None
    end_dt = parse_datetime(end_date) if end_date else None
    if start_date or end_date:
        parsed_start, parsed_end = _parse_date_range(start_date, end_date)
        start_dt = parsed_start or start_dt
        end_dt = parsed_end or end_dt

    client_id = request.args.get("client_id", type=int)
    project_id = request.args.get("project_id", type=int)
    report = InvoiceService().get_unbilled_report(
        client_id=client_id,
        project_id=project_id,
        start_dt=start_dt,
        end_dt=end_dt,
    )
    return jsonify(report)


@api_v1_bp.route("/reports/expenses", methods=["GET"])
@require_api_token("read:reports")
def report_expenses():
    """Aggregate expenses by project, user, and category for a period."""
    if not g.api_user.is_admin:
        return forbidden_response("Admin access required for expenses report")

    start = _parse_date(request.args.get("start_date"))
    end = _parse_date(request.args.get("end_date"))
    if not start or not end:
        return validation_error_response(
            errors={"start_date": ["required"], "end_date": ["required"]},
            message="start_date and end_date are required (YYYY-MM-DD)",
        )
    if end < start:
        return validation_error_response(
            errors={"end_date": ["must be on or after start_date"]},
            message="end_date must be on or after start_date",
        )

    project_id = request.args.get("project_id", type=int)
    user_id = request.args.get("user_id", type=int)
    category = request.args.get("category")
    status = request.args.get("status")

    def _apply_filters(query):
        query = query.filter(Expense.expense_date >= start, Expense.expense_date <= end)
        if project_id:
            query = query.filter(Expense.project_id == project_id)
        if user_id:
            query = query.filter(Expense.user_id == user_id)
        if category:
            query = query.filter(Expense.category == category)
        if status:
            query = query.filter(Expense.status == status)
        return query

    amount_expr = Expense.amount + func.coalesce(Expense.tax_amount, 0)

    by_project_rows = (
        _apply_filters(
            db.session.query(
                Expense.project_id,
                func.sum(amount_expr).label("total_amount"),
                func.count(Expense.id).label("count"),
            )
        )
        .group_by(Expense.project_id)
        .all()
    )
    by_user_rows = (
        _apply_filters(
            db.session.query(
                Expense.user_id,
                func.sum(amount_expr).label("total_amount"),
                func.count(Expense.id).label("count"),
            )
        )
        .group_by(Expense.user_id)
        .all()
    )
    by_category_rows = (
        _apply_filters(
            db.session.query(
                Expense.category,
                func.sum(amount_expr).label("total_amount"),
                func.count(Expense.id).label("count"),
            )
        )
        .group_by(Expense.category)
        .all()
    )
    grand_total = _apply_filters(db.session.query(func.sum(amount_expr), func.count(Expense.id))).first()

    return jsonify(
        {
            "filters": {
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "project_id": project_id,
                "user_id": user_id,
                "category": category,
                "status": status,
            },
            "total_amount": float(grand_total[0] or 0),
            "count": int(grand_total[1] or 0),
            "by_project": [
                {
                    "project_id": row.project_id,
                    "total_amount": float(row.total_amount or 0),
                    "count": int(row.count or 0),
                }
                for row in by_project_rows
            ],
            "by_user": [
                {
                    "user_id": row.user_id,
                    "total_amount": float(row.total_amount or 0),
                    "count": int(row.count or 0),
                }
                for row in by_user_rows
            ],
            "by_category": [
                {
                    "category": row.category,
                    "total_amount": float(row.total_amount or 0),
                    "count": int(row.count or 0),
                }
                for row in by_category_rows
            ],
        }
    )


@api_v1_bp.route("/reports/missing-hours", methods=["GET"])
@require_api_token("read:reports")
def report_missing_hours():
    """Who logged less than their standard hours in a period (weekdays × standard_hours_per_day)."""
    if not g.api_user.is_admin:
        return forbidden_response("Admin access required for missing-hours report")

    start = _parse_date(request.args.get("start_date"))
    end = _parse_date(request.args.get("end_date"))
    if not start or not end:
        return validation_error_response(
            errors={"start_date": ["required"], "end_date": ["required"]},
            message="start_date and end_date are required (YYYY-MM-DD)",
        )
    if end < start:
        return validation_error_response(
            errors={"end_date": ["must be on or after start_date"]},
            message="end_date must be on or after start_date",
        )

    weekdays = 0
    cursor = start
    while cursor <= end:
        if cursor.weekday() < 5:
            weekdays += 1
        cursor += timedelta(days=1)

    users = User.query.filter_by(is_active=True).order_by(User.username).all()
    start_dt = datetime.combine(start, datetime.min.time())
    end_dt = datetime.combine(end, datetime.max.time())

    rows = []
    for u in users:
        standard = float(getattr(u, "standard_hours_per_day", 8.0) or 8.0)
        expected_hours = standard * weekdays
        logged_seconds = (
            db.session.query(func.coalesce(func.sum(TimeEntry.duration_seconds), 0))
            .filter(
                TimeEntry.user_id == u.id,
                TimeEntry.end_time.isnot(None),
                TimeEntry.start_time >= start_dt,
                TimeEntry.start_time <= end_dt,
            )
            .scalar()
        )
        try:
            logged_seconds = int(logged_seconds or 0)
        except (TypeError, ValueError):
            logged_seconds = 0
        logged_hours = round(logged_seconds / 3600.0, 2)
        missing_hours = round(max(0.0, expected_hours - logged_hours), 2)
        rows.append(
            {
                "user_id": u.id,
                "username": u.username,
                "full_name": getattr(u, "full_name", None),
                "standard_hours_per_day": standard,
                "weekdays": weekdays,
                "expected_hours": expected_hours,
                "logged_hours": logged_hours,
                "missing_hours": missing_hours,
            }
        )

    only_missing = (request.args.get("only_missing") or "true").lower() not in ("0", "false", "no")
    if only_missing:
        rows = [r for r in rows if r["missing_hours"] > 0]

    return jsonify(
        {
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
            "weekdays": weekdays,
            "users": rows,
        }
    )


@api_v1_bp.route("/reports/summary", methods=["GET"])
@require_api_token("read:reports")
def report_summary():
    """Get time tracking summary report
    ---
    tags:
      - Reports
    parameters:
      - name: start_date
        in: query
        type: string
        format: date
      - name: end_date
        in: query
        type: string
        format: date
      - name: project_id
        in: query
        type: integer
      - name: user_id
        in: query
        type: integer
    security:
      - Bearer: []
    responses:
      200:
        description: Summary report
    """
    # Date range (default to last 30 days)
    end_date = request.args.get("end_date")
    start_date = request.args.get("start_date")

    if not end_date:
        end_dt = datetime.utcnow()
    else:
        end_dt = parse_datetime(end_date) or datetime.utcnow()

    if not start_date:
        start_dt = end_dt - timedelta(days=30)
    else:
        start_dt = parse_datetime(start_date) or (end_dt - timedelta(days=30))

    # Build query with eager loading
    from sqlalchemy.orm import joinedload

    query = TimeEntry.query.options(
        joinedload(TimeEntry.project), joinedload(TimeEntry.user), joinedload(TimeEntry.task)
    ).filter(TimeEntry.end_time.isnot(None), TimeEntry.start_time >= start_dt, TimeEntry.start_time <= end_dt)

    # Filter by user
    user_id = request.args.get("user_id", type=int)
    if user_id:
        if g.api_user.is_admin or user_id == g.api_user.id:
            query = query.filter_by(user_id=user_id)
        else:
            return forbidden_response("Access denied")
    elif not g.api_user.is_admin:
        query = query.filter_by(user_id=g.api_user.id)

    # Filter by project
    project_id = request.args.get("project_id", type=int)
    if project_id:
        query = query.filter_by(project_id=project_id)

    entries = query.all()

    # Calculate summary
    total_hours = sum(e.duration_hours or 0 for e in entries)
    billable_hours = sum(e.duration_hours or 0 for e in entries if e.billable)
    total_entries = len(entries)

    # Group by project
    by_project = {}
    for entry in entries:
        if entry.project_id:
            if entry.project_id not in by_project:
                by_project[entry.project_id] = {
                    "project_id": entry.project_id,
                    "project_name": entry.project.name if entry.project else "Unknown",
                    "hours": 0,
                    "entries": 0,
                }
            by_project[entry.project_id]["hours"] += entry.duration_hours or 0
            by_project[entry.project_id]["entries"] += 1

    return jsonify(
        {
            "summary": {
                "start_date": start_dt.isoformat(),
                "end_date": end_dt.isoformat(),
                "total_hours": round(total_hours, 2),
                "billable_hours": round(billable_hours, 2),
                "total_entries": total_entries,
                "by_project": list(by_project.values()),
            }
        }
    )


# ==================== Users ====================


@api_v1_bp.route("/reports/estimates-vs-actuals", methods=["GET"])
@require_api_token("read:reports")
def api_estimates_vs_actuals():
    """JSON estimates vs actuals report."""
    from app.services.estimate_actuals_service import EstimateActualsService

    project_id = request.args.get("project_id", type=int)
    data = EstimateActualsService().get_report(
        project_id=project_id,
        user_id=g.api_user.id,
        is_admin=g.api_user.is_admin,
    )
    return jsonify(data)


@api_v1_bp.route("/users/me/erase", methods=["POST"])
@require_api_token("read:users")
def erase_current_user_api():
    """GDPR erasure for the authenticated API user."""
    from app.services.user_gdpr_service import UserGdprService

    data = request.get_json(silent=True) or {}
    if not data.get("confirm"):
        return jsonify({"error": 'Confirmation required. Send JSON {"confirm": true}.'}), 400

    result = UserGdprService().anonymize_user(
        user_id=g.api_user.id,
        actor_id=g.api_user.id,
        reason=data.get("reason"),
    )
    if not result.get("success"):
        code = 400
        if result.get("error") == "not_found":
            code = 404
        return jsonify(result), code
    return jsonify(result), 200


# Also for the tokens that the mobile and desktop login hands out: those have no
# read:users, which would open the erase endpoint above as well.
@api_v1_bp.route("/users/me", methods=["GET"])
@require_api_token(("read:users", "read:time_entries"))
def get_current_user():
    """Get current authenticated user information
    ---
    tags:
      - Users
    security:
      - Bearer: []
    responses:
      200:
        description: Current user information
    """
    from app.models import Settings
    from app.utils.module_registry import ModuleRegistry

    user = g.api_user
    response = {"user": user.to_dict()}
    settings = Settings.get_settings()
    response["time_entry_requirements"] = {
        "require_task": getattr(settings, "time_entry_require_task", False),
        "require_description": getattr(settings, "time_entry_require_description", False),
        "description_min_length": getattr(settings, "time_entry_description_min_length", 20),
    }
    response["enabled_modules"] = [m.id for m in ModuleRegistry.get_enabled_modules(settings=settings, user=user)]
    # MCP / tooling helpers
    token_scopes = []
    api_token = getattr(g, "api_token", None)
    if api_token is not None and getattr(api_token, "scopes", None):
        token_scopes = [s.strip() for s in str(api_token.scopes).split(",") if s.strip()]
    response["is_admin"] = bool(user.is_admin)
    response["role_names"] = list(user.get_role_names() or [])
    response["token_scopes"] = token_scopes
    response["standard_hours_per_day"] = float(getattr(user, "standard_hours_per_day", 8.0) or 8.0)
    response["timezone"] = (user.to_dict() or {}).get("timezone")
    return jsonify(response)


@api_v1_bp.route("/users", methods=["GET"])
@require_api_token("admin:all")
def list_users():
    """List all users (admin only)
    ---
    tags:
      - Users
    parameters:
      - name: page
        in: query
        type: integer
      - name: per_page
        in: query
        type: integer
    security:
      - Bearer: []
    responses:
      200:
        description: List of users
    """
    query = User.query.filter_by(is_active=True).order_by(User.username)

    # Paginate
    result = paginate_query(query)
    items = result["items"]
    if not items:
        return jsonify({"users": [], "pagination": result["pagination"]})

    # Single aggregate query for total_hours to avoid N+1
    user_ids = [u.id for u in items]
    rows = (
        db.session.query(TimeEntry.user_id, db.func.sum(TimeEntry.duration_seconds))
        .filter(
            TimeEntry.user_id.in_(user_ids),
            TimeEntry.end_time.isnot(None),
        )
        .group_by(TimeEntry.user_id)
        .all()
    )
    total_hours_by_user = {uid: round((total_seconds or 0) / 3600, 2) for uid, total_seconds in rows}
    return jsonify(
        {
            "users": [u.to_dict(total_hours_override=total_hours_by_user.get(u.id)) for u in items],
            "pagination": result["pagination"],
        }
    )


# ==================== Webhooks ====================


@api_v1_bp.route("/webhooks", methods=["GET"])
@require_api_token("read:webhooks")
def list_webhooks():
    """List all webhooks
    ---
    tags:
      - Webhooks
    parameters:
      - name: page
        in: query
        type: integer
      - name: per_page
        in: query
        type: integer
      - name: is_active
        in: query
        type: boolean
    security:
      - Bearer: []
    responses:
      200:
        description: List of webhooks
    """
    query = Webhook.query

    # Filter by active status
    is_active = request.args.get("is_active")
    if is_active is not None:
        query = query.filter_by(is_active=is_active.lower() == "true")

    # Filter by user (non-admins can only see their own)
    if not g.api_user.is_admin:
        query = query.filter_by(user_id=g.api_user.id)

    query = query.order_by(Webhook.created_at.desc())

    # Paginate
    result = paginate_query(query)

    return jsonify({"webhooks": [w.to_dict() for w in result["items"]], "pagination": result["pagination"]})


@api_v1_bp.route("/webhooks", methods=["POST"])
@require_api_token("write:webhooks")
def create_webhook():
    """Create a new webhook
    ---
    tags:
      - Webhooks
    security:
      - Bearer: []
    responses:
      201:
        description: Webhook created successfully
      400:
        description: Invalid input
    """
    data = request.get_json() or {}

    # Validate required fields
    if not data.get("name"):
        return jsonify({"error": "name is required"}), 400
    if not data.get("url"):
        return jsonify({"error": "url is required"}), 400
    if not data.get("events") or not isinstance(data.get("events"), list):
        return jsonify({"error": "events must be a non-empty list"}), 400

    # Validate URL (scheme + SSRF protections)
    try:
        from app.utils.outbound_url import UnsafeOutboundURL, validate_outbound_url

        data["url"] = validate_outbound_url(data["url"])
    except UnsafeOutboundURL:
        return validation_error_response({"url": ["Invalid URL"]}, message="Invalid URL")
    except (KeyError, ValueError, AttributeError, TypeError):
        return validation_error_response({"url": ["Invalid URL format."]}, message="Invalid URL format")

    # Validate events
    from app.utils.webhook_service import WebhookService

    available_events = WebhookService.get_available_events()
    for event in data["events"]:
        if event != "*" and event not in available_events:
            return jsonify({"error": f"Invalid event type: {event}"}), 400

    # Create webhook
    webhook = Webhook(
        name=data["name"],
        description=data.get("description"),
        url=data["url"],
        events=data["events"],
        http_method=data.get("http_method", "POST"),
        content_type=data.get("content_type", "application/json"),
        headers=data.get("headers"),
        is_active=data.get("is_active", True),
        user_id=g.api_user.id,
        max_retries=data.get("max_retries", 3),
        retry_delay_seconds=data.get("retry_delay_seconds", 60),
        timeout_seconds=data.get("timeout_seconds", 30),
    )

    # Generate secret if requested
    if data.get("generate_secret", True):
        webhook.set_secret()

    db.session.add(webhook)
    db.session.commit()

    return jsonify({"webhook": webhook.to_dict(include_secret=True), "message": "Webhook created successfully"}), 201


@api_v1_bp.route("/webhooks/<int:webhook_id>", methods=["GET"])
@require_api_token("read:webhooks")
def get_webhook(webhook_id):
    """Get a specific webhook
    ---
    tags:
      - Webhooks
    parameters:
      - name: webhook_id
        in: path
        type: integer
        required: true
    security:
      - Bearer: []
    responses:
      200:
        description: Webhook details
      404:
        description: Webhook not found
    """
    from sqlalchemy.orm import joinedload

    webhook = Webhook.query.options(joinedload(Webhook.user)).filter_by(id=webhook_id).first_or_404()

    # Check permissions
    if not g.api_user.is_admin and webhook.user_id != g.api_user.id:
        return forbidden_response("Access denied")

    return jsonify({"webhook": webhook.to_dict()})


@api_v1_bp.route("/webhooks/<int:webhook_id>", methods=["PUT", "PATCH"])
@require_api_token("write:webhooks")
def update_webhook(webhook_id):
    """Update a webhook
    ---
    tags:
      - Webhooks
    parameters:
      - name: webhook_id
        in: path
        type: integer
        required: true
    security:
      - Bearer: []
    responses:
      200:
        description: Webhook updated successfully
      404:
        description: Webhook not found
    """
    from sqlalchemy.orm import joinedload

    webhook = Webhook.query.options(joinedload(Webhook.user)).filter_by(id=webhook_id).first_or_404()

    # Check permissions
    if not g.api_user.is_admin and webhook.user_id != g.api_user.id:
        return forbidden_response("Access denied")

    data = request.get_json() or {}

    # Update fields
    if "name" in data:
        webhook.name = data["name"]
    if "description" in data:
        webhook.description = data["description"]
    if "url" in data:
        # Validate URL (scheme + SSRF protections)
        try:
            from app.utils.outbound_url import UnsafeOutboundURL, validate_outbound_url

            data["url"] = validate_outbound_url(data["url"])
        except UnsafeOutboundURL:
            return validation_error_response({"url": ["Invalid URL"]}, message="Invalid URL")
        except (ValueError, AttributeError, TypeError):
            return validation_error_response({"url": ["Invalid URL format."]}, message="Invalid URL format")
        webhook.url = data["url"]
    if "events" in data:
        if not isinstance(data["events"], list):
            return jsonify({"error": "events must be a list"}), 400
        # Validate events
        from app.utils.webhook_service import WebhookService

        available_events = WebhookService.get_available_events()
        for event in data["events"]:
            if event != "*" and event not in available_events:
                return jsonify({"error": f"Invalid event type: {event}"}), 400
        webhook.events = data["events"]
    if "http_method" in data:
        if data["http_method"] not in ["POST", "PUT", "PATCH"]:
            return jsonify({"error": "http_method must be POST, PUT, or PATCH"}), 400
        webhook.http_method = data["http_method"]
    if "content_type" in data:
        webhook.content_type = data["content_type"]
    if "headers" in data:
        webhook.headers = data["headers"]
    if "is_active" in data:
        webhook.is_active = bool(data["is_active"])
    if "max_retries" in data:
        webhook.max_retries = int(data["max_retries"])
    if "retry_delay_seconds" in data:
        webhook.retry_delay_seconds = int(data["retry_delay_seconds"])
    if "timeout_seconds" in data:
        webhook.timeout_seconds = int(data["timeout_seconds"])
    if "generate_secret" in data and data["generate_secret"]:
        webhook.set_secret()

    db.session.commit()

    return jsonify({"webhook": webhook.to_dict(), "message": "Webhook updated successfully"})


@api_v1_bp.route("/webhooks/<int:webhook_id>", methods=["DELETE"])
@require_api_token("write:webhooks")
def delete_webhook(webhook_id):
    """Delete a webhook
    ---
    tags:
      - Webhooks
    parameters:
      - name: webhook_id
        in: path
        type: integer
        required: true
    security:
      - Bearer: []
    responses:
      200:
        description: Webhook deleted successfully
      404:
        description: Webhook not found
    """
    from sqlalchemy.orm import joinedload

    webhook = Webhook.query.options(joinedload(Webhook.user)).filter_by(id=webhook_id).first_or_404()

    # Check permissions
    if not g.api_user.is_admin and webhook.user_id != g.api_user.id:
        return forbidden_response("Access denied")

    db.session.delete(webhook)
    db.session.commit()

    return jsonify({"message": "Webhook deleted successfully"})


@api_v1_bp.route("/webhooks/<int:webhook_id>/deliveries", methods=["GET"])
@require_api_token("read:webhooks")
def list_webhook_deliveries(webhook_id):
    """List deliveries for a webhook
    ---
    tags:
      - Webhooks
    parameters:
      - name: webhook_id
        in: path
        type: integer
        required: true
      - name: status
        in: query
        type: string
        enum: [pending, success, failed, retrying]
      - name: page
        in: query
        type: integer
      - name: per_page
        in: query
        type: integer
    security:
      - Bearer: []
    responses:
      200:
        description: List of deliveries
    """
    from sqlalchemy.orm import joinedload

    webhook = Webhook.query.options(joinedload(Webhook.user)).filter_by(id=webhook_id).first_or_404()

    # Check permissions
    if not g.api_user.is_admin and webhook.user_id != g.api_user.id:
        return forbidden_response("Access denied")

    query = WebhookDelivery.query.filter_by(webhook_id=webhook_id)

    # Filter by status
    status = request.args.get("status")
    if status:
        query = query.filter_by(status=status)

    query = query.order_by(WebhookDelivery.started_at.desc())

    # Paginate
    result = paginate_query(query)

    return jsonify({"deliveries": [d.to_dict() for d in result["items"]], "pagination": result["pagination"]})


@api_v1_bp.route("/webhooks/events", methods=["GET"])
@require_api_token("read:webhooks")
def list_webhook_events():
    """Get list of available webhook event types
    ---
    tags:
      - Webhooks
    security:
      - Bearer: []
    responses:
      200:
        description: List of available event types
    """
    from app.utils.webhook_service import WebhookService

    events = WebhookService.get_available_events()

    return jsonify({"events": events})


# ==================== Inventory ====================


@api_v1_bp.route("/inventory/items", methods=["GET"])
@require_api_token("read:inventory")
@require_inventory_api("view_inventory")
def list_stock_items_api():
    """List stock items"""
    search = request.args.get("search", "").strip()
    category = request.args.get("category", "")
    active_only = request.args.get("active_only", "true").lower() == "true"

    query = StockItem.query

    if active_only:
        query = query.filter_by(is_active=True)

    if search:
        like = f"%{search}%"
        query = query.filter(or_(StockItem.sku.ilike(like), StockItem.name.ilike(like), StockItem.barcode.ilike(like)))

    if category:
        query = query.filter_by(category=category)

    result = paginate_query(query.order_by(StockItem.name))
    result["items"] = [item.to_dict() for item in result["items"]]

    return jsonify(result)


@api_v1_bp.route("/inventory/items/<int:item_id>", methods=["GET"])
@require_api_token("read:inventory")
@require_inventory_api("view_inventory")
def get_stock_item_api(item_id):
    """Get stock item details"""
    item = StockItem.query.get_or_404(item_id)
    return jsonify({"item": item.to_dict()})


@api_v1_bp.route("/inventory/items", methods=["POST"])
@require_api_token("write:inventory")
@require_inventory_api("manage_stock_items")
def create_stock_item_api():
    """Create a stock item"""
    from decimal import Decimal

    data = request.get_json() or {}

    required_fields = ["sku", "name"]
    missing = [f for f in required_fields if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400

    try:
        item = StockItem(
            sku=data["sku"],
            name=data["name"],
            description=data.get("description"),
            category=data.get("category"),
            unit=data.get("unit", "pcs"),
            default_price=Decimal(str(data["default_price"])) if data.get("default_price") else None,
            default_cost=Decimal(str(data["default_cost"])) if data.get("default_cost") else None,
            barcode=data.get("barcode"),
            is_trackable=data.get("is_trackable", True),
            currency_code=data.get("currency_code", "EUR"),
            is_active=data.get("is_active", True),
        )
        db.session.add(item)
        db.session.commit()
        return jsonify({"message": "Stock item created successfully", "item": item.to_dict()}), 201
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error creating stock item: {e}", exc_info=True)
        return client_error_response(status=400)


@api_v1_bp.route("/inventory/items/<int:item_id>", methods=["PUT", "PATCH"])
@require_api_token("write:inventory")
@require_inventory_api("manage_stock_items")
def update_stock_item_api(item_id):
    """Update a stock item"""
    from decimal import Decimal

    item = StockItem.query.get_or_404(item_id)
    data = request.get_json() or {}

    try:
        # Update fields
        if "name" in data:
            item.name = data["name"]
        if "description" in data:
            item.description = data.get("description")
        if "category" in data:
            item.category = data.get("category")
        if "unit" in data:
            item.unit = data["unit"]
        if "default_price" in data:
            item.default_price = Decimal(str(data["default_price"])) if data["default_price"] else None
        if "default_cost" in data:
            item.default_cost = Decimal(str(data["default_cost"])) if data["default_cost"] else None
        if "barcode" in data:
            item.barcode = data.get("barcode")
        if "is_trackable" in data:
            item.is_trackable = bool(data["is_trackable"])
        if "currency_code" in data:
            item.currency_code = data["currency_code"]
        if "is_active" in data:
            item.is_active = bool(data["is_active"])

        db.session.commit()
        return jsonify({"message": "Stock item updated successfully", "item": item.to_dict()})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error updating stock item: {e}", exc_info=True)
        return client_error_response(status=400)


@api_v1_bp.route("/inventory/items/<int:item_id>", methods=["DELETE"])
@require_api_token("write:inventory")
@require_inventory_api("manage_stock_items")
def delete_stock_item_api(item_id):
    """Delete (deactivate) a stock item"""
    item = StockItem.query.get_or_404(item_id)

    try:
        # Soft delete by deactivating
        item.is_active = False
        db.session.commit()
        return jsonify({"message": "Stock item deactivated successfully"})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error deactivating stock item: {e}", exc_info=True)
        return client_error_response(status=400)


@api_v1_bp.route("/inventory/items/<int:item_id>/availability", methods=["GET"])
@require_api_token("read:inventory")
@require_inventory_api("view_stock_levels")
def get_stock_availability_api(item_id):
    """Get stock availability for an item across warehouses"""
    item = StockItem.query.get_or_404(item_id)
    warehouse_id = request.args.get("warehouse_id", type=int)

    query = WarehouseStock.query.filter_by(stock_item_id=item_id)
    if warehouse_id:
        query = query.filter_by(warehouse_id=warehouse_id)

    stock_levels = query.all()

    availability = []
    for stock in stock_levels:
        availability.append(
            {
                "warehouse_id": stock.warehouse_id,
                "warehouse_code": stock.warehouse.code,
                "warehouse_name": stock.warehouse.name,
                "quantity_on_hand": float(stock.quantity_on_hand),
                "quantity_reserved": float(stock.quantity_reserved),
                "quantity_available": float(stock.quantity_available),
                "location": stock.location,
            }
        )

    return jsonify({"item_id": item_id, "item_sku": item.sku, "item_name": item.name, "availability": availability})


@api_v1_bp.route("/inventory/warehouses", methods=["GET"])
@require_api_token("read:inventory")
@require_inventory_api("view_inventory")
def list_warehouses_api():
    """List warehouses"""
    blocked = _require_module_enabled_for_api("inventory")
    if blocked:
        return blocked

    active_only = request.args.get("active_only", "true").lower() == "true"

    query = Warehouse.query
    if active_only:
        query = query.filter_by(is_active=True)

    result = paginate_query(query.order_by(Warehouse.code))
    result["items"] = [wh.to_dict() for wh in result["items"]]

    return jsonify(result)


@api_v1_bp.route("/inventory/warehouses/<int:warehouse_id>", methods=["GET"])
@require_api_token("read:inventory")
@require_inventory_api("view_inventory")
def get_warehouse_api(warehouse_id):
    """Get a single warehouse"""
    blocked = _require_module_enabled_for_api("inventory")
    if blocked:
        return blocked

    warehouse = Warehouse.query.get_or_404(warehouse_id)
    return jsonify({"warehouse": warehouse.to_dict()})


@api_v1_bp.route("/inventory/warehouses", methods=["POST"])
@require_api_token("write:inventory")
@require_inventory_api("manage_warehouses")
def create_warehouse_api():
    """Create a warehouse"""
    blocked = _require_module_enabled_for_api("inventory")
    if blocked:
        return blocked

    data = request.get_json() or {}
    required_fields = ["code", "name"]
    missing = [f for f in required_fields if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400

    code = str(data["code"]).strip().upper()
    if Warehouse.query.filter_by(code=code).first():
        return jsonify({"error": f"Warehouse with code '{code}' already exists"}), 400

    try:
        warehouse = Warehouse(
            name=str(data["name"]).strip(),
            code=code,
            created_by=g.api_user.id,
            address=data.get("address"),
            contact_person=data.get("contact_person"),
            contact_email=data.get("contact_email"),
            contact_phone=data.get("contact_phone"),
            is_active=bool(data.get("is_active", True)),
            notes=data.get("notes"),
        )
        db.session.add(warehouse)
        db.session.commit()
        return jsonify({"message": "Warehouse created successfully", "warehouse": warehouse.to_dict()}), 201
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error creating warehouse: {e}", exc_info=True)
        return client_error_response(status=400)


@api_v1_bp.route("/inventory/warehouses/<int:warehouse_id>", methods=["PUT", "PATCH"])
@require_api_token("write:inventory")
@require_inventory_api("manage_warehouses")
def update_warehouse_api(warehouse_id):
    """Update a warehouse"""
    blocked = _require_module_enabled_for_api("inventory")
    if blocked:
        return blocked

    warehouse = Warehouse.query.get_or_404(warehouse_id)
    data = request.get_json() or {}

    try:
        if "code" in data and data["code"]:
            new_code = str(data["code"]).strip().upper()
            if new_code != warehouse.code:
                existing = Warehouse.query.filter_by(code=new_code).first()
                if existing:
                    return jsonify({"error": f"Warehouse with code '{new_code}' already exists"}), 400
                warehouse.code = new_code
        if "name" in data and data["name"]:
            warehouse.name = str(data["name"]).strip()
        if "address" in data:
            warehouse.address = data.get("address")
        if "contact_person" in data:
            warehouse.contact_person = data.get("contact_person")
        if "contact_email" in data:
            warehouse.contact_email = data.get("contact_email")
        if "contact_phone" in data:
            warehouse.contact_phone = data.get("contact_phone")
        if "notes" in data:
            warehouse.notes = data.get("notes")
        if "is_active" in data:
            warehouse.is_active = bool(data["is_active"])
        warehouse.updated_at = datetime.utcnow()
        db.session.commit()
        return jsonify({"message": "Warehouse updated successfully", "warehouse": warehouse.to_dict()})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error updating warehouse: {e}", exc_info=True)
        return client_error_response(status=400)


@api_v1_bp.route("/inventory/warehouses/<int:warehouse_id>", methods=["DELETE"])
@require_api_token("write:inventory")
@require_inventory_api("manage_warehouses")
def delete_warehouse_api(warehouse_id):
    """Deactivate a warehouse (soft delete). Hard-delete only when empty and ?hard=true."""
    blocked = _require_module_enabled_for_api("inventory")
    if blocked:
        return blocked

    warehouse = Warehouse.query.get_or_404(warehouse_id)
    hard = request.args.get("hard", "false").lower() == "true"

    try:
        if hard:
            has_stock = WarehouseStock.query.filter_by(warehouse_id=warehouse_id).first()
            if has_stock:
                return (
                    jsonify(
                        {
                            "error": "Cannot delete warehouse with existing stock. Transfer or remove stock first, or omit hard=true to deactivate."
                        }
                    ),
                    400,
                )
            db.session.delete(warehouse)
            db.session.commit()
            return jsonify({"message": "Warehouse deleted successfully"})

        warehouse.is_active = False
        warehouse.updated_at = datetime.utcnow()
        db.session.commit()
        return jsonify({"message": "Warehouse deactivated successfully", "warehouse": warehouse.to_dict()})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error deleting warehouse: {e}", exc_info=True)
        return client_error_response(status=400)


@api_v1_bp.route("/inventory/stock-levels", methods=["GET"])
@require_api_token("read:inventory")
@require_inventory_api("view_stock_levels")
def get_stock_levels_api():
    """Get stock levels"""
    warehouse_id = request.args.get("warehouse_id", type=int)
    stock_item_id = request.args.get("stock_item_id", type=int)
    category = request.args.get("category", "")

    query = WarehouseStock.query.join(StockItem).join(Warehouse)

    if warehouse_id:
        query = query.filter_by(warehouse_id=warehouse_id)

    if stock_item_id:
        query = query.filter_by(stock_item_id=stock_item_id)

    if category:
        query = query.filter(StockItem.category == category)

    stock_levels = query.order_by(Warehouse.code, StockItem.name).all()

    levels = []
    for stock in stock_levels:
        levels.append(
            {
                "warehouse": stock.warehouse.to_dict(),
                "stock_item": stock.stock_item.to_dict(),
                "quantity_on_hand": float(stock.quantity_on_hand),
                "quantity_reserved": float(stock.quantity_reserved),
                "quantity_available": float(stock.quantity_available),
                "location": stock.location,
            }
        )

    return jsonify({"stock_levels": levels})


@api_v1_bp.route("/inventory/movements", methods=["GET"])
@require_api_token("read:inventory")
@require_inventory_api("view_stock_history")
def list_stock_movements_api():
    """List stock movements with optional filters and pagination."""
    blocked = _require_module_enabled_for_api("inventory")
    if blocked:
        return blocked

    item_id = request.args.get("item_id", type=int) or request.args.get("stock_item_id", type=int)
    warehouse_id = request.args.get("warehouse_id", type=int)
    movement_type = (request.args.get("movement_type") or "").strip()
    date_from_str = request.args.get("date_from")
    date_to_str = request.args.get("date_to")
    date_from, date_to = _parse_date_range(date_from_str, date_to_str)

    query = StockMovement.query

    if item_id:
        query = query.filter(StockMovement.stock_item_id == item_id)
    if warehouse_id:
        query = query.filter(StockMovement.warehouse_id == warehouse_id)
    if movement_type:
        query = query.filter(StockMovement.movement_type == movement_type)
    if date_from:
        query = query.filter(StockMovement.moved_at >= date_from)
    if date_to:
        query = query.filter(StockMovement.moved_at <= date_to)

    result = paginate_query(query.order_by(StockMovement.moved_at.desc()))
    result["items"] = [m.to_dict() for m in result["items"]]
    return jsonify(result)


@api_v1_bp.route("/inventory/movements", methods=["POST"])
@require_api_token("write:inventory")
@require_inventory_api("manage_stock_movements")
def create_stock_movement_api():
    """Create a stock movement with optional devaluation support for return/waste movements"""
    from decimal import Decimal, InvalidOperation

    from app.models import StockItem, WarehouseStock

    data = request.get_json() or {}

    movement_type = data.get("movement_type", "adjustment")
    stock_item_id = data.get("stock_item_id")
    warehouse_id = data.get("warehouse_id")
    quantity = data.get("quantity")
    reason = data.get("reason")
    notes = data.get("notes")
    reference_type = data.get("reference_type")
    reference_id = data.get("reference_id")
    unit_cost = data.get("unit_cost")

    # Devaluation parameters for return/waste movements
    devalue_enabled = data.get("devalue_enabled", False)
    devalue_method = data.get("devalue_method", "percent").strip().lower()
    devalue_percent = data.get("devalue_percent")
    devalue_unit_cost = data.get("devalue_unit_cost")

    if not stock_item_id or not warehouse_id or quantity is None:
        return jsonify({"error": "stock_item_id, warehouse_id, and quantity are required"}), 400

    try:
        quantity = Decimal(str(quantity))

        # Initialize variables
        lot_type = None
        unit_cost_override = None
        consume_from_lot_id = None

        # Get stock item for validation
        item = StockItem.query.get(stock_item_id)
        if not item:
            return jsonify({"error": "Stock item not found"}), 404

        # Handle manual devaluation movement type
        if movement_type == "devaluation":
            # Devaluation requires trackable items
            if not item.is_trackable:
                return jsonify({"error": "Stock item is not trackable. Devaluation requires trackable items."}), 400
            if quantity <= 0:
                return jsonify({"error": "Devaluation quantity must be positive"}), 400

            base_cost = item.default_cost or Decimal("0")
            if base_cost <= 0:
                return jsonify({"error": "Stock item must have a default cost to perform devaluation"}), 400

            # Calculate devaluation cost
            if devalue_method == "percent":
                if devalue_percent is None:
                    return jsonify({"error": "Devaluation percent is required when using percent method"}), 400
                try:
                    pct = Decimal(str(devalue_percent))
                except (ValueError, InvalidOperation):
                    return jsonify({"error": "Invalid devaluation percent value"}), 400
                if pct < 0 or pct > 100:
                    return jsonify({"error": "Devaluation percent must be between 0 and 100"}), 400
                unit_cost_override = (base_cost * (Decimal("100") - pct) / Decimal("100")).quantize(Decimal("0.01"))
            elif devalue_method == "fixed":
                if devalue_unit_cost is None:
                    return jsonify({"error": "New unit cost is required when using fixed cost method"}), 400
                try:
                    unit_cost_override = Decimal(str(devalue_unit_cost)).quantize(Decimal("0.01"))
                except (ValueError, InvalidOperation):
                    return jsonify({"error": "Invalid unit cost value"}), 400
                if unit_cost_override < 0:
                    return jsonify({"error": "Unit cost cannot be negative"}), 400
            else:
                return jsonify({"error": "Invalid devaluation method. Must be 'percent' or 'fixed'"}), 400

            # Check stock availability
            warehouse_stock = WarehouseStock.query.filter_by(
                warehouse_id=warehouse_id, stock_item_id=stock_item_id
            ).first()
            available_qty = warehouse_stock.quantity_on_hand if warehouse_stock else Decimal("0")
            if available_qty < quantity:
                return (
                    jsonify(
                        {
                            "error": f"Insufficient stock to devalue. Available: {float(available_qty)}, Requested: {float(quantity)}"
                        }
                    ),
                    400,
                )

            StockMovement.record_devaluation(
                stock_item_id=stock_item_id,
                warehouse_id=warehouse_id,
                quantity=quantity,
                moved_by=g.api_user.id,
                new_unit_cost=unit_cost_override,
                reason=reason or "Manual devaluation via API",
                notes=notes,
            )

            db.session.commit()
            return jsonify({"message": "Stock devaluation recorded successfully"}), 201

        # Handle return and waste movements with optional devaluation
        if movement_type in ["return", "waste"]:
            # Validate quantity
            if movement_type == "return" and quantity <= 0:
                return jsonify({"error": "Return movements must use a positive quantity"}), 400
            if movement_type == "waste" and quantity >= 0:
                return jsonify({"error": "Waste movements must use a negative quantity"}), 400

            # Process devaluation if enabled
            if devalue_enabled:
                if not item.is_trackable:
                    return jsonify({"error": "Stock item is not trackable. Devaluation requires trackable items."}), 400

                base_cost = item.default_cost or Decimal("0")
                if base_cost <= 0:
                    return jsonify({"error": "Stock item must have a default cost to perform devaluation"}), 400

                # Calculate devaluation cost
                if devalue_method == "percent":
                    if devalue_percent is None:
                        return jsonify({"error": "Devaluation percent is required when devaluation is enabled"}), 400
                    try:
                        pct = Decimal(str(devalue_percent))
                    except (ValueError, InvalidOperation):
                        return jsonify({"error": "Invalid devaluation percent value"}), 400
                    if pct < 0 or pct > 100:
                        return jsonify({"error": "Devaluation percent must be between 0 and 100"}), 400
                    unit_cost_override = (base_cost * (Decimal("100") - pct) / Decimal("100")).quantize(Decimal("0.01"))
                elif devalue_method == "fixed":
                    if devalue_unit_cost is None:
                        return jsonify({"error": "New unit cost is required when devaluation is enabled"}), 400
                    try:
                        unit_cost_override = Decimal(str(devalue_unit_cost)).quantize(Decimal("0.01"))
                    except (ValueError, InvalidOperation):
                        return jsonify({"error": "Invalid unit cost value"}), 400
                    if unit_cost_override < 0:
                        return jsonify({"error": "Unit cost cannot be negative"}), 400
                else:
                    return jsonify({"error": "Invalid devaluation method. Must be 'percent' or 'fixed'"}), 400

                # Validate devaluation cost is not greater than original
                if unit_cost_override > base_cost:
                    return (
                        jsonify(
                            {
                                "error": f"Devaluation cost ({float(unit_cost_override)}) cannot be greater than original cost ({float(base_cost)})"
                            }
                        ),
                        400,
                    )

                # Returns: book inbound directly into a devalued lot
                if movement_type == "return":
                    lot_type = "devalued"
                    # unit_cost_override is already set above

                # Waste: devalue existing stock first, then waste from the devalued lot
                elif movement_type == "waste":
                    qty_to_waste = abs(quantity)

                    # Check stock availability
                    warehouse_stock = WarehouseStock.query.filter_by(
                        warehouse_id=warehouse_id, stock_item_id=stock_item_id
                    ).first()
                    available_qty = warehouse_stock.quantity_on_hand if warehouse_stock else Decimal("0")
                    if available_qty < qty_to_waste:
                        return (
                            jsonify(
                                {
                                    "error": f"Insufficient stock to waste. Available: {float(available_qty)}, Requested: {float(qty_to_waste)}"
                                }
                            ),
                            400,
                        )

                    # Devalue the quantity first (creates a devalued lot)
                    try:
                        _deval_move, deval_lot = StockMovement.record_devaluation(
                            stock_item_id=stock_item_id,
                            warehouse_id=warehouse_id,
                            quantity=qty_to_waste,
                            moved_by=g.api_user.id,
                            new_unit_cost=unit_cost_override,
                            reason=reason or "Devaluation before waste via API",
                            notes=notes,
                        )
                        consume_from_lot_id = deval_lot.id
                    except Exception as e:
                        db.session.rollback()
                        return client_error_response(status=400)

        # Record the movement
        try:
            movement, updated_stock = StockMovement.record_movement(
                movement_type=movement_type,
                stock_item_id=stock_item_id,
                warehouse_id=warehouse_id,
                quantity=quantity,
                moved_by=g.api_user.id,
                reference_type=reference_type,
                reference_id=reference_id,
                unit_cost=(
                    unit_cost_override
                    if unit_cost_override is not None
                    else (Decimal(str(unit_cost)) if unit_cost else None)
                ),
                reason=reason,
                notes=notes,
                lot_type=lot_type,
                consume_from_lot_id=consume_from_lot_id,
                update_stock=True,
            )
        except Exception as e:
            db.session.rollback()
            return client_error_response(status=400)

        db.session.commit()

        message = "Stock movement recorded successfully"
        if movement_type == "return" and devalue_enabled:
            message = "Return movement recorded successfully with devaluation applied"
        elif movement_type == "waste" and devalue_enabled:
            message = "Waste movement recorded successfully with devaluation applied"

        return (
            jsonify(
                {
                    "message": message,
                    "movement": movement.to_dict(),
                    "updated_stock": updated_stock.to_dict() if updated_stock else None,
                }
            ),
            201,
        )
    except ValueError as e:
        db.session.rollback()
        return client_error_response(status=400)
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error recording stock movement via API: {e}", exc_info=True)
        return client_error_response(status=400)


# ==================== Inventory Transfers API ====================


@api_v1_bp.route("/inventory/transfers", methods=["GET"])
@require_api_token("read:inventory")
@require_inventory_api("view_stock_history")
def list_transfers_api():
    """List stock transfers (grouped by reference_id) with optional date filter and pagination."""
    blocked = _require_module_enabled_for_api("inventory")
    if blocked:
        return blocked

    date_from_str = request.args.get("date_from")
    date_to_str = request.args.get("date_to")
    date_from, date_to = _parse_date_range(date_from_str, date_to_str)

    page = request.args.get("page", 1, type=int)
    per_page = min(request.args.get("per_page", 50, type=int), 100)

    query = StockMovement.query.filter(
        StockMovement.movement_type == "transfer",
        StockMovement.reference_type == "transfer",
        StockMovement.reference_id.isnot(None),
    )
    if date_from:
        query = query.filter(StockMovement.moved_at >= date_from)
    if date_to:
        query = query.filter(StockMovement.moved_at <= date_to)

    # Subquery: distinct reference_ids ordered by latest moved_at
    ref_subq = (
        query.with_entities(StockMovement.reference_id, func.max(StockMovement.moved_at).label("max_at"))
        .group_by(StockMovement.reference_id)
        .order_by(func.max(StockMovement.moved_at).desc())
    )
    paginated = ref_subq.paginate(page=page, per_page=per_page, error_out=False)
    ref_ids = [row[0] for row in paginated.items]

    transfers = []
    for ref_id in ref_ids:
        movements = (
            StockMovement.query.filter(
                StockMovement.movement_type == "transfer",
                StockMovement.reference_type == "transfer",
                StockMovement.reference_id == ref_id,
            )
            .order_by(StockMovement.quantity.asc())
            .all()
        )
        if len(movements) != 2:
            continue
        out_m, in_m = (movements[0], movements[1]) if movements[0].quantity < 0 else (movements[1], movements[0])
        quantity = abs(float(out_m.quantity))
        transfers.append(
            {
                "reference_id": ref_id,
                "moved_at": (
                    (in_m.moved_at or out_m.moved_at).isoformat() if (in_m.moved_at or out_m.moved_at) else None
                ),
                "stock_item_id": out_m.stock_item_id,
                "from_warehouse_id": out_m.warehouse_id,
                "to_warehouse_id": in_m.warehouse_id,
                "quantity": quantity,
                "notes": out_m.notes or in_m.notes,
                "movement_ids": [out_m.id, in_m.id],
            }
        )

    return jsonify(
        {
            "transfers": transfers,
            "pagination": {
                "page": paginated.page,
                "per_page": paginated.per_page,
                "total": paginated.total,
                "pages": paginated.pages,
                "has_next": paginated.has_next,
                "has_prev": paginated.has_prev,
                "next_page": paginated.page + 1 if paginated.has_next else None,
                "prev_page": paginated.page - 1 if paginated.has_prev else None,
            },
        }
    )


@api_v1_bp.route("/inventory/transfers", methods=["POST"])
@require_api_token("write:inventory")
@require_inventory_api("transfer_stock")
def create_transfer_api():
    """Create a stock transfer between warehouses."""
    blocked = _require_module_enabled_for_api("inventory")
    if blocked:
        return blocked

    from decimal import Decimal, InvalidOperation

    data = request.get_json() or {}
    stock_item_id = data.get("stock_item_id")
    from_warehouse_id = data.get("from_warehouse_id")
    to_warehouse_id = data.get("to_warehouse_id")
    quantity = data.get("quantity")
    notes = (data.get("notes") or "").strip() or None

    missing = []
    if stock_item_id is None:
        missing.append("stock_item_id")
    if from_warehouse_id is None:
        missing.append("from_warehouse_id")
    if to_warehouse_id is None:
        missing.append("to_warehouse_id")
    if quantity is None:
        missing.append("quantity")
    if missing:
        return validation_error_response(
            {f: ["Required"] for f in missing}, "Missing required fields: " + ", ".join(missing)
        )

    try:
        quantity = Decimal(str(quantity))
    except (InvalidOperation, ValueError):
        return error_response("quantity must be a valid number", status_code=400)

    if quantity <= 0:
        return error_response("quantity must be positive", status_code=400)

    if int(from_warehouse_id) == int(to_warehouse_id):
        return error_response("Source and destination warehouses must be different", status_code=400)

    stock_item = StockItem.query.get(stock_item_id)
    if not stock_item:
        return not_found_response("Stock item", stock_item_id)

    from_wh = Warehouse.query.get(from_warehouse_id)
    to_wh = Warehouse.query.get(to_warehouse_id)
    if not from_wh:
        return not_found_response("Warehouse", from_warehouse_id)
    if not to_wh:
        return not_found_response("Warehouse", to_warehouse_id)

    source_stock = WarehouseStock.query.filter_by(
        warehouse_id=int(from_warehouse_id), stock_item_id=int(stock_item_id)
    ).first()
    if not source_stock or source_stock.quantity_available < quantity:
        return error_response("Insufficient stock available in source warehouse", status_code=400)

    transfer_ref_id = int(datetime.utcnow().timestamp() * 1000)
    reason = f"Transfer from {from_wh.code} to {to_wh.code}"

    try:
        out_movement, _ = StockMovement.record_movement(
            movement_type="transfer",
            stock_item_id=int(stock_item_id),
            warehouse_id=int(from_warehouse_id),
            quantity=-quantity,
            moved_by=g.api_user.id,
            reference_type="transfer",
            reference_id=transfer_ref_id,
            reason=reason,
            notes=notes,
            update_stock=True,
        )
        in_movement, _ = StockMovement.record_movement(
            movement_type="transfer",
            stock_item_id=int(stock_item_id),
            warehouse_id=int(to_warehouse_id),
            quantity=quantity,
            moved_by=g.api_user.id,
            reference_type="transfer",
            reference_id=transfer_ref_id,
            reason=reason,
            notes=notes,
            update_stock=True,
        )
        db.session.commit()
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error creating transfer via API: {e}", exc_info=True)
        return error_response(DEFAULT_CLIENT_ERROR, status_code=400)

    return (
        jsonify(
            {
                "message": "Stock transfer completed successfully",
                "reference_id": transfer_ref_id,
                "transfers": [
                    {"movement_id": out_movement.id, "movement": out_movement.to_dict()},
                    {"movement_id": in_movement.id, "movement": in_movement.to_dict()},
                ],
            }
        ),
        201,
    )


@api_v1_bp.route("/inventory/transfers/<int:reference_id>", methods=["GET"])
@require_api_token("read:inventory")
@require_inventory_api("view_stock_history")
def get_transfer_api(reference_id):
    """Get a single transfer by reference_id (returns the pair of movements)."""
    blocked = _require_module_enabled_for_api("inventory")
    if blocked:
        return blocked

    movements = (
        StockMovement.query.filter(
            StockMovement.movement_type == "transfer",
            StockMovement.reference_type == "transfer",
            StockMovement.reference_id == reference_id,
        )
        .order_by(StockMovement.quantity.asc())
        .all()
    )
    if len(movements) != 2:
        return not_found_response("Transfer", reference_id)

    out_m, in_m = (movements[0], movements[1]) if movements[0].quantity < 0 else (movements[1], movements[0])
    quantity = abs(float(out_m.quantity))

    transfer = {
        "reference_id": reference_id,
        "moved_at": (in_m.moved_at or out_m.moved_at).isoformat() if (in_m.moved_at or out_m.moved_at) else None,
        "stock_item_id": out_m.stock_item_id,
        "from_warehouse_id": out_m.warehouse_id,
        "to_warehouse_id": in_m.warehouse_id,
        "quantity": quantity,
        "notes": out_m.notes or in_m.notes,
        "movements": [out_m.to_dict(), in_m.to_dict()],
    }
    return jsonify({"transfer": transfer})


# ==================== Inventory Reports API ====================


@api_v1_bp.route("/inventory/reports/valuation", methods=["GET"])
@require_api_token("read:inventory")
@require_inventory_api("view_inventory_reports")
def get_inventory_valuation_report_api():
    """Get stock valuation report. Optional filters: warehouse_id, category, currency_code."""
    blocked = _require_module_enabled_for_api("inventory")
    if blocked:
        return blocked

    from app.services.inventory_report_service import InventoryReportService

    warehouse_id = request.args.get("warehouse_id", type=int)
    category = (request.args.get("category") or "").strip() or None
    currency_code = (request.args.get("currency_code") or "").strip() or None

    data = InventoryReportService().get_stock_valuation(
        warehouse_id=warehouse_id,
        category=category,
        currency_code=currency_code,
    )
    return jsonify(data)


@api_v1_bp.route("/inventory/reports/movement-history", methods=["GET"])
@require_api_token("read:inventory")
@require_inventory_api("view_inventory_reports")
def get_inventory_movement_history_report_api():
    """Get movement history report with optional filters and pagination."""
    blocked = _require_module_enabled_for_api("inventory")
    if blocked:
        return blocked

    from app.services.inventory_report_service import InventoryReportService

    date_from_str = request.args.get("date_from")
    date_to_str = request.args.get("date_to")
    date_from, date_to = _parse_date_range(date_from_str, date_to_str)
    stock_item_id = request.args.get("stock_item_id", type=int)
    warehouse_id = request.args.get("warehouse_id", type=int)
    movement_type = (request.args.get("movement_type") or "").strip() or None
    page = request.args.get("page", type=int)
    per_page = request.args.get("per_page", type=int)

    service = InventoryReportService()
    result = service.get_movement_history(
        start_date=date_from,
        end_date=date_to,
        item_id=stock_item_id,
        warehouse_id=warehouse_id,
        movement_type=movement_type,
        page=page,
        per_page=per_page,
    )
    return jsonify(result)


@api_v1_bp.route("/inventory/reports/turnover", methods=["GET"])
@require_api_token("read:inventory")
@require_inventory_api("view_inventory_reports")
def get_inventory_turnover_report_api():
    """Get inventory turnover report. Optional filters: start_date, end_date, item_id."""
    blocked = _require_module_enabled_for_api("inventory")
    if blocked:
        return blocked

    from app.services.inventory_report_service import InventoryReportService

    start_date_str = request.args.get("start_date")
    end_date_str = request.args.get("end_date")
    if not start_date_str:
        start_date_str = (datetime.utcnow() - timedelta(days=365)).strftime("%Y-%m-%d")
    if not end_date_str:
        end_date_str = datetime.utcnow().strftime("%Y-%m-%d")
    start_dt, end_dt = _parse_date_range(start_date_str, end_date_str)
    if not start_dt:
        start_dt = datetime.utcnow() - timedelta(days=365)
    if not end_dt:
        end_dt = datetime.utcnow()
    item_id = request.args.get("item_id", type=int)

    data = InventoryReportService().get_inventory_turnover(
        start_date=start_dt,
        end_date=end_dt,
        item_id=item_id,
    )
    return jsonify(data)


@api_v1_bp.route("/inventory/reports/low-stock", methods=["GET"])
@require_api_token("read:inventory")
@require_inventory_api("view_inventory_reports")
def get_inventory_low_stock_report_api():
    """Get low-stock report (items below reorder point). Optional filter: warehouse_id."""
    blocked = _require_module_enabled_for_api("inventory")
    if blocked:
        return blocked

    from app.services.inventory_report_service import InventoryReportService

    warehouse_id = request.args.get("warehouse_id", type=int)

    data = InventoryReportService().get_low_stock(warehouse_id=warehouse_id)
    return jsonify(data)


# ==================== Suppliers API ====================


@api_v1_bp.route("/inventory/suppliers", methods=["GET"])
@require_api_token("read:inventory")
@require_inventory_api("view_inventory")
def list_suppliers_api():
    """List suppliers"""
    from sqlalchemy import or_

    from app.models import Supplier

    search = request.args.get("search", "").strip()
    active_only = request.args.get("active_only", "true").lower() == "true"

    query = Supplier.query

    if active_only:
        query = query.filter_by(is_active=True)

    if search:
        like = f"%{search}%"
        query = query.filter(or_(Supplier.code.ilike(like), Supplier.name.ilike(like)))

    result = paginate_query(query.order_by(Supplier.name))
    result["items"] = [supplier.to_dict() for supplier in result["items"]]

    return jsonify(result)


@api_v1_bp.route("/inventory/suppliers/<int:supplier_id>", methods=["GET"])
@require_api_token("read:inventory")
@require_inventory_api("view_inventory")
def get_supplier_api(supplier_id):
    """Get supplier details"""
    from app.models import Supplier

    supplier = Supplier.query.get_or_404(supplier_id)
    return jsonify({"supplier": supplier.to_dict()})


@api_v1_bp.route("/inventory/suppliers", methods=["POST"])
@require_api_token("write:inventory")
@require_inventory_api("manage_suppliers")
def create_supplier_api():
    """Create a supplier"""
    from app.models import Supplier

    data = request.get_json() or {}

    required_fields = ["code", "name"]
    missing = [f for f in required_fields if not data.get(f)]
    if missing:
        return jsonify({"error": f"Missing required fields: {', '.join(missing)}"}), 400

    try:
        # Check for duplicate code
        existing = Supplier.query.filter_by(code=data["code"]).first()
        if existing:
            return jsonify({"error": f"Supplier with code '{data['code']}' already exists"}), 400

        supplier = Supplier(
            code=data["code"],
            name=data["name"],
            contact_person=data.get("contact_person"),
            email=data.get("email"),
            phone=data.get("phone"),
            address=data.get("address"),
            website=data.get("website"),
            notes=data.get("notes"),
            is_active=data.get("is_active", True),
        )
        db.session.add(supplier)
        db.session.commit()
        return jsonify({"message": "Supplier created successfully", "supplier": supplier.to_dict()}), 201
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error creating supplier: {e}", exc_info=True)
        return client_error_response(status=400)


@api_v1_bp.route("/inventory/suppliers/<int:supplier_id>", methods=["PUT", "PATCH"])
@require_api_token("write:inventory")
@require_inventory_api("manage_suppliers")
def update_supplier_api(supplier_id):
    """Update a supplier"""
    from app.models import Supplier

    supplier = Supplier.query.get_or_404(supplier_id)
    data = request.get_json() or {}

    try:
        # Check for duplicate code if changing
        if "code" in data and data["code"] != supplier.code:
            existing = Supplier.query.filter_by(code=data["code"]).first()
            if existing:
                return jsonify({"error": f"Supplier with code '{data['code']}' already exists"}), 400
            supplier.code = data["code"]

        if "name" in data:
            supplier.name = data["name"]
        if "contact_person" in data:
            supplier.contact_person = data.get("contact_person")
        if "email" in data:
            supplier.email = data.get("email")
        if "phone" in data:
            supplier.phone = data.get("phone")
        if "address" in data:
            supplier.address = data.get("address")
        if "website" in data:
            supplier.website = data.get("website")
        if "notes" in data:
            supplier.notes = data.get("notes")
        if "is_active" in data:
            supplier.is_active = bool(data["is_active"])

        db.session.commit()
        return jsonify({"message": "Supplier updated successfully", "supplier": supplier.to_dict()})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error updating supplier: {e}", exc_info=True)
        return client_error_response(status=400)


@api_v1_bp.route("/inventory/suppliers/<int:supplier_id>", methods=["DELETE"])
@require_api_token("write:inventory")
@require_inventory_api("manage_suppliers")
def delete_supplier_api(supplier_id):
    """Delete (deactivate) a supplier"""
    from app.models import Supplier

    supplier = Supplier.query.get_or_404(supplier_id)

    try:
        # Soft delete by deactivating
        supplier.is_active = False
        db.session.commit()
        return jsonify({"message": "Supplier deactivated successfully"})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error deactivating supplier: {e}", exc_info=True)
        return client_error_response(status=400)


@api_v1_bp.route("/inventory/suppliers/<int:supplier_id>/stock-items", methods=["GET"])
@require_api_token("read:inventory")
@require_inventory_api("view_inventory")
def get_supplier_stock_items_api(supplier_id):
    """Get stock items from a supplier"""
    from app.models import Supplier, SupplierStockItem

    supplier = Supplier.query.get_or_404(supplier_id)
    supplier_items = (
        SupplierStockItem.query.join(Supplier)
        .filter(Supplier.id == supplier_id, SupplierStockItem.is_active == True)
        .all()
    )

    items = []
    for si in supplier_items:
        item_dict = si.to_dict()
        item_dict["stock_item"] = si.stock_item.to_dict() if si.stock_item else None
        items.append(item_dict)

    return jsonify({"items": items})


# ==================== Purchase Orders API ====================


@api_v1_bp.route("/inventory/purchase-orders", methods=["GET"])
@require_api_token("read:inventory")
@require_inventory_api("view_inventory")
def list_purchase_orders_api():
    """List purchase orders"""
    from sqlalchemy import or_

    from app.models import PurchaseOrder

    status = request.args.get("status", "")
    supplier_id = request.args.get("supplier_id", type=int)

    query = PurchaseOrder.query

    if status:
        query = query.filter_by(status=status)

    if supplier_id:
        query = query.filter_by(supplier_id=supplier_id)

    result = paginate_query(query.order_by(PurchaseOrder.order_date.desc()))
    result["items"] = [po.to_dict() for po in result["items"]]

    return jsonify(result)


@api_v1_bp.route("/inventory/purchase-orders/<int:po_id>", methods=["GET"])
@require_api_token("read:inventory")
@require_inventory_api("view_inventory")
def get_purchase_order_api(po_id):
    """Get purchase order details"""
    from app.models import PurchaseOrder

    purchase_order = PurchaseOrder.query.get_or_404(po_id)
    return jsonify({"purchase_order": purchase_order.to_dict()})


@api_v1_bp.route("/inventory/purchase-orders", methods=["POST"])
@require_api_token("write:inventory")
@require_inventory_api("manage_purchase_orders")
def create_purchase_order_api():
    """Create a purchase order"""
    from app.models import PurchaseOrder, PurchaseOrderItem, Supplier

    data = request.get_json() or {}

    supplier_id = data.get("supplier_id")
    if not supplier_id:
        return jsonify({"error": "supplier_id is required"}), 400

    supplier = Supplier.query.get(supplier_id)
    if not supplier:
        return jsonify({"error": "supplier_id does not reference an existing supplier"}), 400

    items = data.get("items", [])
    normalized_items = []
    try:
        for item_data in items:
            description = item_data.get("description")
            if description is None or not str(description).strip():
                return jsonify({"error": "Each item requires a non-empty description"}), 400
            quantity_ordered = Decimal(str(item_data.get("quantity_ordered", 1)))
            unit_cost = Decimal(str(item_data.get("unit_cost", 0)))
            if quantity_ordered <= 0:
                return jsonify({"error": "quantity_ordered must be greater than zero"}), 400
            if unit_cost < 0:
                return jsonify({"error": "unit_cost must be zero or greater"}), 400
            normalized_items.append(
                {
                    "description": str(description).strip(),
                    "quantity_ordered": quantity_ordered,
                    "unit_cost": unit_cost,
                    "stock_item_id": item_data.get("stock_item_id"),
                    "supplier_stock_item_id": item_data.get("supplier_stock_item_id"),
                    "supplier_sku": item_data.get("supplier_sku"),
                    "warehouse_id": item_data.get("warehouse_id"),
                }
            )
    except (InvalidOperation, ValueError, TypeError):
        return jsonify({"error": "Invalid item quantity or unit cost"}), 400

    try:
        order_date = (
            datetime.strptime(data.get("order_date"), "%Y-%m-%d").date()
            if data.get("order_date")
            else datetime.now().date()
        )
        expected_delivery_date = (
            datetime.strptime(data.get("expected_delivery_date"), "%Y-%m-%d").date()
            if data.get("expected_delivery_date")
            else None
        )

        purchase_order = PurchaseOrder(
            po_number=f"PO-TMP-{uuid4().hex[:12].upper()}",
            supplier_id=supplier_id,
            order_date=order_date,
            created_by=g.api_user.id,
            expected_delivery_date=expected_delivery_date,
            notes=data.get("notes"),
            internal_notes=data.get("internal_notes"),
            currency_code=data.get("currency_code", "EUR"),
        )
        if data.get("project_id") is not None:
            project = Project.query.get(data["project_id"])
            if not project:
                return jsonify({"error": "project_id does not reference an existing project"}), 400
            purchase_order.project_id = project.id
        db.session.add(purchase_order)
        db.session.flush()
        purchase_order.po_number = f"PO-{order_date.strftime('%Y%m%d')}-{purchase_order.id:04d}"

        # Handle items
        for item_data in normalized_items:
            item = PurchaseOrderItem(
                purchase_order_id=purchase_order.id,
                description=item_data["description"],
                quantity_ordered=item_data["quantity_ordered"],
                unit_cost=item_data["unit_cost"],
                stock_item_id=item_data.get("stock_item_id"),
                supplier_stock_item_id=item_data.get("supplier_stock_item_id"),
                supplier_sku=item_data.get("supplier_sku"),
                warehouse_id=item_data.get("warehouse_id"),
                currency_code=purchase_order.currency_code,
            )
            db.session.add(item)

        purchase_order.calculate_totals()
        db.session.commit()

        return (
            jsonify({"message": "Purchase order created successfully", "purchase_order": purchase_order.to_dict()}),
            201,
        )
    except IntegrityError:
        db.session.rollback()
        current_app.logger.exception("Purchase order create conflict or integrity error")
        return jsonify({"error": "Could not create purchase order due to data conflict"}), 409
    except (InvalidOperation, ValueError, TypeError):
        db.session.rollback()
        return jsonify({"error": "Invalid purchase order payload"}), 400
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Database error while creating purchase order")
        return jsonify({"error": "Database error while creating purchase order"}), 500
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Unexpected error while creating purchase order")
        return jsonify({"error": "Unexpected server error while creating purchase order"}), 500


@api_v1_bp.route("/inventory/purchase-orders/<int:po_id>", methods=["PUT", "PATCH"])
@require_api_token("write:inventory")
@require_inventory_api("manage_purchase_orders")
def update_purchase_order_api(po_id):
    """Update a purchase order (only if status is 'draft')"""
    from datetime import datetime
    from decimal import Decimal

    from app.models import PurchaseOrder, PurchaseOrderItem

    purchase_order = PurchaseOrder.query.get_or_404(po_id)
    data = request.get_json() or {}

    # Only allow updates to draft purchase orders
    if purchase_order.status != "draft":
        return (
            jsonify(
                {
                    "error": f"Cannot update purchase order with status '{purchase_order.status}'. Only draft orders can be updated."
                }
            ),
            400,
        )

    try:
        # Update basic fields
        if "order_date" in data:
            purchase_order.order_date = datetime.strptime(data["order_date"], "%Y-%m-%d").date()
        if "expected_delivery_date" in data:
            purchase_order.expected_delivery_date = (
                datetime.strptime(data["expected_delivery_date"], "%Y-%m-%d").date()
                if data["expected_delivery_date"]
                else None
            )
        if "notes" in data:
            purchase_order.notes = data.get("notes")
        if "internal_notes" in data:
            purchase_order.internal_notes = data.get("internal_notes")
        if "currency_code" in data:
            purchase_order.currency_code = data["currency_code"]
        if "project_id" in data:
            project_id = data.get("project_id")
            if project_id is None or project_id == "":
                purchase_order.project_id = None
            else:
                project = Project.query.get(int(project_id))
                if not project:
                    return jsonify({"error": "project_id does not reference an existing project"}), 400
                purchase_order.project_id = project.id

        # Update items if provided
        if "items" in data:
            # Remove existing items
            for item in purchase_order.items:
                db.session.delete(item)

            # Add new items
            for item_data in data["items"]:
                item = PurchaseOrderItem(
                    purchase_order_id=purchase_order.id,
                    description=item_data.get("description", ""),
                    quantity_ordered=Decimal(str(item_data.get("quantity_ordered", 1))),
                    unit_cost=Decimal(str(item_data.get("unit_cost", 0))),
                    stock_item_id=item_data.get("stock_item_id"),
                    supplier_stock_item_id=item_data.get("supplier_stock_item_id"),
                    supplier_sku=item_data.get("supplier_sku"),
                    warehouse_id=item_data.get("warehouse_id"),
                    currency_code=purchase_order.currency_code,
                )
                db.session.add(item)

            purchase_order.calculate_totals()

        db.session.commit()
        return jsonify({"message": "Purchase order updated successfully", "purchase_order": purchase_order.to_dict()})
    except IntegrityError:
        db.session.rollback()
        current_app.logger.exception("Purchase order update conflict or integrity error")
        return jsonify({"error": "Could not update purchase order due to data conflict"}), 409
    except (InvalidOperation, ValueError, TypeError):
        db.session.rollback()
        return jsonify({"error": "Invalid purchase order payload"}), 400
    except SQLAlchemyError:
        db.session.rollback()
        current_app.logger.exception("Database error while updating purchase order")
        return jsonify({"error": "Database error while updating purchase order"}), 500
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error updating purchase order: {e}", exc_info=True)
        return jsonify({"error": "Unexpected server error while updating purchase order"}), 500


@api_v1_bp.route("/inventory/purchase-orders/<int:po_id>", methods=["DELETE"])
@require_api_token("write:inventory")
@require_inventory_api("manage_purchase_orders")
def delete_purchase_order_api(po_id):
    """Delete (cancel) a purchase order (only if status is 'draft')"""
    from app.models import PurchaseOrder

    purchase_order = PurchaseOrder.query.get_or_404(po_id)

    # Only allow deletion of draft purchase orders
    if purchase_order.status != "draft":
        return (
            jsonify(
                {
                    "error": f"Cannot delete purchase order with status '{purchase_order.status}'. Only draft orders can be deleted."
                }
            ),
            400,
        )

    try:
        # Delete associated items first
        for item in purchase_order.items:
            db.session.delete(item)

        # Delete the purchase order
        db.session.delete(purchase_order)
        db.session.commit()
        return jsonify({"message": "Purchase order deleted successfully"})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error deleting purchase order: {e}", exc_info=True)
        return client_error_response(status=400)


@api_v1_bp.route("/inventory/purchase-orders/<int:po_id>/receive", methods=["POST"])
@require_api_token("write:inventory")
@require_inventory_api("manage_purchase_orders")
def receive_purchase_order_api(po_id):
    """Receive a purchase order into a warehouse and optionally post project cost."""
    from datetime import datetime
    from decimal import Decimal

    blocked = _require_module_enabled_for_api("inventory")
    if blocked:
        return blocked

    purchase_order = PurchaseOrder.query.get_or_404(po_id)
    data = request.get_json() or {}

    try:
        warehouse_id = data.get("warehouse_id")
        if warehouse_id:
            warehouse = Warehouse.query.get(int(warehouse_id))
            if not warehouse or not warehouse.is_active:
                return jsonify({"error": "warehouse_id must reference an active warehouse"}), 400
            for item in purchase_order.items:
                item.warehouse_id = warehouse.id

        items_data = data.get("items", [])
        if items_data:
            for item_data in items_data:
                item_id = item_data.get("item_id")
                quantity_received = item_data.get("quantity_received")
                if item_id and quantity_received is not None:
                    item = purchase_order.items.filter_by(id=item_id).first()
                    if item:
                        item.quantity_received = Decimal(str(quantity_received))
                        if item_data.get("warehouse_id"):
                            item.warehouse_id = int(item_data["warehouse_id"])

        received_date_str = data.get("received_date")
        received_date = (
            datetime.strptime(received_date_str, "%Y-%m-%d").date() if received_date_str else datetime.now().date()
        )
        purchase_order.mark_as_received(received_date, project_cost_user_id=g.api_user.id)

        db.session.commit()

        return (
            jsonify({"message": "Purchase order received successfully", "purchase_order": purchase_order.to_dict()}),
            200,
        )
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error receiving purchase order: {e}", exc_info=True)
        return client_error_response(status=400)


@api_v1_bp.route("/inventory/purchase-orders/<int:po_id>/send", methods=["POST"])
@require_api_token("write:inventory")
@require_inventory_api("manage_purchase_orders")
def send_purchase_order_api(po_id):
    """Mark a draft purchase order as sent."""
    blocked = _require_module_enabled_for_api("inventory")
    if blocked:
        return blocked

    purchase_order = PurchaseOrder.query.get_or_404(po_id)
    if purchase_order.status != "draft":
        return jsonify({"error": f"Cannot send purchase order with status '{purchase_order.status}'"}), 400

    try:
        purchase_order.mark_as_sent()
        db.session.commit()
        return jsonify({"message": "Purchase order marked as sent", "purchase_order": purchase_order.to_dict()})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error sending purchase order: {e}", exc_info=True)
        return client_error_response(status=400)


@api_v1_bp.route("/inventory/purchase-orders/<int:po_id>/cancel", methods=["POST"])
@require_api_token("write:inventory")
@require_inventory_api("manage_purchase_orders")
def cancel_purchase_order_api(po_id):
    """Cancel a purchase order that has not been received."""
    blocked = _require_module_enabled_for_api("inventory")
    if blocked:
        return blocked

    purchase_order = PurchaseOrder.query.get_or_404(po_id)
    if purchase_order.status in ("received", "cancelled"):
        return jsonify({"error": f"Cannot cancel purchase order with status '{purchase_order.status}'"}), 400

    try:
        purchase_order.cancel()
        db.session.commit()
        return jsonify({"message": "Purchase order cancelled", "purchase_order": purchase_order.to_dict()})
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error cancelling purchase order: {e}", exc_info=True)
        return client_error_response(status=400)


@api_v1_bp.route("/inventory/purchase-orders/<int:po_id>/pdf", methods=["GET"])
@require_api_token("read:inventory")
@require_inventory_api("view_inventory")
def purchase_order_pdf_api(po_id):
    """Download purchase order PDF."""
    blocked = _require_module_enabled_for_api("inventory")
    if blocked:
        return blocked

    from app.models import Settings
    from app.utils.purchase_order_pdf import PurchaseOrderPDFGenerator

    purchase_order = PurchaseOrder.query.get_or_404(po_id)
    pdf_bytes = PurchaseOrderPDFGenerator(purchase_order, settings=Settings.get_settings()).generate_pdf()
    filename = f"{purchase_order.po_number or f'PO-{po_id}'}.pdf".replace("/", "-")
    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=filename,
    )


@api_v1_bp.route("/inventory/purchase-orders/<int:po_id>/email", methods=["POST"])
@require_api_token("write:inventory")
@require_inventory_api("manage_purchase_orders")
def email_purchase_order_api(po_id):
    """Email the purchase order PDF to the supplier (or override recipient)."""
    blocked = _require_module_enabled_for_api("inventory")
    if blocked:
        return blocked

    from app.models import Settings
    from app.utils.email import send_email
    from app.utils.purchase_order_pdf import PurchaseOrderPDFGenerator

    purchase_order = PurchaseOrder.query.get_or_404(po_id)
    data = request.get_json(silent=True) or {}
    supplier = purchase_order.supplier
    recipient = (data.get("recipient") or (supplier.email if supplier else None) or "").strip()
    if not recipient:
        return jsonify({"error": "Supplier has no email address; provide recipient in the request body"}), 400

    try:
        pdf_bytes = PurchaseOrderPDFGenerator(purchase_order, settings=Settings.get_settings()).generate_pdf()
        filename = f"{purchase_order.po_number or f'PO-{po_id}'}.pdf".replace("/", "-")
        subject = f"Purchase Order {purchase_order.po_number}"
        text_body = f"Please find attached purchase order {purchase_order.po_number}."
        send_email(
            subject=subject,
            recipients=[recipient],
            text_body=text_body,
            html_body=f"<p>{text_body}</p>",
            attachments=[(filename, "application/pdf", pdf_bytes)],
        )
        return jsonify({"message": "Purchase order emailed successfully", "recipient": recipient})
    except Exception as e:
        current_app.logger.error(f"Error emailing purchase order: {e}", exc_info=True)
        return client_error_response(status=400)


# ==================== Stock Reservations ====================


@api_v1_bp.route("/inventory/reservations", methods=["GET"])
@require_api_token("read:inventory")
@require_inventory_api("view_inventory")
def list_reservations_api():
    """List stock reservations with optional status filter."""
    blocked = _require_module_enabled_for_api("inventory")
    if blocked:
        return blocked

    StockReservation.expire_overdue(commit=True)

    status = request.args.get("status", "reserved")
    reservation_type = request.args.get("reservation_type", "").strip()
    stock_item_id = request.args.get("stock_item_id", type=int)
    warehouse_id = request.args.get("warehouse_id", type=int)

    query = StockReservation.query
    if status and status != "all":
        query = query.filter_by(status=status)
    if reservation_type:
        query = query.filter_by(reservation_type=reservation_type)
    if stock_item_id:
        query = query.filter_by(stock_item_id=stock_item_id)
    if warehouse_id:
        query = query.filter_by(warehouse_id=warehouse_id)

    result = paginate_query(query.order_by(StockReservation.reserved_at.desc()))
    result["items"] = [r.to_dict() for r in result["items"]]
    return jsonify(result)


@api_v1_bp.route("/inventory/reservations/<int:reservation_id>", methods=["GET"])
@require_api_token("read:inventory")
@require_inventory_api("view_inventory")
def get_reservation_api(reservation_id):
    """Get a single stock reservation."""
    blocked = _require_module_enabled_for_api("inventory")
    if blocked:
        return blocked

    reservation = StockReservation.query.get_or_404(reservation_id)
    return jsonify({"reservation": reservation.to_dict()})


@api_v1_bp.route("/inventory/reservations/<int:reservation_id>/fulfill", methods=["POST"])
@require_api_token("write:inventory")
@require_inventory_api("manage_stock_reservations")
def fulfill_reservation_api(reservation_id):
    """Fulfill a reserved stock reservation."""
    blocked = _require_module_enabled_for_api("inventory")
    if blocked:
        return blocked

    reservation = StockReservation.query.get_or_404(reservation_id)
    try:
        reservation.fulfill()
        db.session.commit()
        return jsonify({"message": "Reservation fulfilled", "reservation": reservation.to_dict()})
    except ValueError as e:
        db.session.rollback()
        current_app.logger.info("Reservation fulfill rejected: %s", e)
        return jsonify({"error": "Reservation cannot be fulfilled in its current state"}), 400
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error fulfilling reservation: {e}", exc_info=True)
        return client_error_response(status=400)


@api_v1_bp.route("/inventory/reservations/<int:reservation_id>/cancel", methods=["POST"])
@require_api_token("write:inventory")
@require_inventory_api("manage_stock_reservations")
def cancel_reservation_api(reservation_id):
    """Cancel a stock reservation and release reserved quantity."""
    blocked = _require_module_enabled_for_api("inventory")
    if blocked:
        return blocked

    reservation = StockReservation.query.get_or_404(reservation_id)
    try:
        reservation.cancel()
        db.session.commit()
        return jsonify({"message": "Reservation cancelled", "reservation": reservation.to_dict()})
    except ValueError as e:
        db.session.rollback()
        current_app.logger.info("Reservation cancel rejected: %s", e)
        return jsonify({"error": "Reservation cannot be cancelled in its current state"}), 400
    except Exception as e:
        db.session.rollback()
        current_app.logger.error(f"Error cancelling reservation: {e}", exc_info=True)
        return client_error_response(status=400)


# ==================== Search ====================


@api_v1_bp.route("/search", methods=["GET"])
@require_api_token("read:projects")
def search():
    """Global search endpoint across projects, tasks, clients, and time entries
    ---
    tags:
      - Search
    parameters:
      - name: q
        in: query
        type: string
        required: true
        description: Search query (minimum 2 characters)
      - name: limit
        in: query
        type: integer
        default: 10
        description: Maximum number of results per category (max 50)
      - name: types
        in: query
        type: string
        description: Comma-separated list of types to search (project, task, client, entry)
    security:
      - Bearer: []
    responses:
      200:
        description: Search results
        schema:
          type: object
          properties:
            results:
              type: array
              items:
                type: object
                properties:
                  type:
                    type: string
                    enum: [project, task, client, entry]
                  category:
                    type: string
                  id:
                    type: integer
                  title:
                    type: string
                  description:
                    type: string
                  url:
                    type: string
                  badge:
                    type: string
            query:
              type: string
            count:
              type: integer
            partial:
              type: boolean
            errors:
              type: object
              description: Domain key to error message (projects, tasks, clients, entries)
      400:
        description: Invalid query (too short)
    """
    query = request.args.get("q", "").strip()
    limit = min(request.args.get("limit", 10, type=int), 50)  # Cap at 50
    types_filter = request.args.get("types", "").strip().lower()

    if not query or len(query) < 2:
        return (
            jsonify(
                {
                    "error": "Query must be at least 2 characters",
                    "results": [],
                    "partial": False,
                    "errors": {},
                }
            ),
            400,
        )

    results, errors = run_global_search(
        g.api_user,
        query,
        limit=limit,
        types_filter=types_filter,
    )

    return jsonify(
        {
            "results": results,
            "query": query,
            "count": len(results),
            "partial": bool(errors),
            "errors": errors,
        }
    )


# ==================== Timesheet Governance ====================


def _is_api_approver(user) -> bool:
    if user.is_admin:
        return True
    try:
        from app.services.workforce_governance_service import WorkforceGovernanceService

        policy = WorkforceGovernanceService().get_or_create_default_policy()
        return user.id in policy.get_approver_ids()
    except Exception as e:
        safe_log(current_app.logger, "debug", "Policy approver check failed: %s", e)
        return False


@api_v1_bp.route("/timesheet-periods", methods=["GET"])
@require_api_token("read:time_entries")
def list_timesheet_periods():
    from app.services.workforce_governance_service import WorkforceGovernanceService

    service = WorkforceGovernanceService()
    user_id = request.args.get("user_id", type=int)
    if not g.api_user.is_admin:
        user_id = g.api_user.id

    status = request.args.get("status")
    start = _parse_date(request.args.get("start_date"))
    end = _parse_date(request.args.get("end_date"))

    periods = service.list_periods(user_id=user_id, status=status, period_start=start, period_end=end)
    return jsonify({"timesheet_periods": [p.to_dict() for p in periods]})


@api_v1_bp.route("/timesheet-periods", methods=["POST"])
@require_api_token("write:time_entries")
def create_or_get_timesheet_period():
    from app.services.workforce_governance_service import WorkforceGovernanceService

    data = request.get_json() or {}
    ref = _parse_date(data.get("reference_date")) or date.today()
    period_type = (data.get("period_type") or "weekly").strip().lower()

    user_id = data.get("user_id") if g.api_user.is_admin else g.api_user.id
    user_id = int(user_id)

    period = WorkforceGovernanceService().get_or_create_period_for_date(
        user_id=user_id, reference=ref, period_type=period_type
    )
    return jsonify({"timesheet_period": period.to_dict()}), 201


@api_v1_bp.route("/timesheet-periods/<int:period_id>/submit", methods=["POST"])
@require_api_token("write:time_entries")
def submit_timesheet_period(period_id):
    from app.services.workforce_governance_service import WorkforceGovernanceService

    result = WorkforceGovernanceService().submit_period(period_id=period_id, actor_id=g.api_user.id)
    if not result.get("success"):
        return jsonify({"error": result.get("message", "Could not submit period")}), 400
    return jsonify({"message": "Timesheet period submitted", "timesheet_period": result["period"].to_dict()})


@api_v1_bp.route("/timesheet-periods/<int:period_id>/approve", methods=["POST"])
@require_api_token("write:time_entries")
def approve_timesheet_period(period_id):
    from app.services.workforce_governance_service import WorkforceGovernanceService

    if not _is_api_approver(g.api_user):
        return forbidden_response("Access denied")

    data = request.get_json() or {}
    result = WorkforceGovernanceService().approve_period(
        period_id=period_id, approver_id=g.api_user.id, comment=data.get("comment")
    )
    if not result.get("success"):
        return jsonify({"error": result.get("message", "Could not approve period")}), 400
    return jsonify({"message": "Timesheet period approved", "timesheet_period": result["period"].to_dict()})


@api_v1_bp.route("/timesheet-periods/<int:period_id>/reject", methods=["POST"])
@require_api_token("write:time_entries")
def reject_timesheet_period(period_id):
    from app.services.workforce_governance_service import WorkforceGovernanceService

    if not _is_api_approver(g.api_user):
        return forbidden_response("Access denied")

    data = request.get_json() or {}
    reason = (data.get("reason") or "").strip()
    if not reason:
        return jsonify({"error": "reason is required"}), 400

    result = WorkforceGovernanceService().reject_period(period_id=period_id, approver_id=g.api_user.id, reason=reason)
    if not result.get("success"):
        return jsonify({"error": result.get("message", "Could not reject period")}), 400
    return jsonify({"message": "Timesheet period rejected", "timesheet_period": result["period"].to_dict()})


@api_v1_bp.route("/timesheet-periods/<int:period_id>/close", methods=["POST"])
@require_api_token("write:time_entries")
def close_timesheet_period(period_id):
    from app.services.workforce_governance_service import WorkforceGovernanceService

    if not g.api_user.is_admin:
        return jsonify({"error": "Only admins can close periods"}), 403

    data = request.get_json() or {}
    result = WorkforceGovernanceService().close_period(
        period_id=period_id, closer_id=g.api_user.id, reason=data.get("reason")
    )
    if not result.get("success"):
        return jsonify({"error": result.get("message", "Could not close period")}), 400
    return jsonify({"message": "Timesheet period closed", "timesheet_period": result["period"].to_dict()})


@api_v1_bp.route("/timesheet-periods/<int:period_id>", methods=["DELETE"])
@require_api_token("write:time_entries")
def delete_timesheet_period_api(period_id):
    from app.services.workforce_governance_service import WorkforceGovernanceService

    result = WorkforceGovernanceService().delete_period(period_id=period_id, actor_id=g.api_user.id)
    if not result.get("success"):
        return jsonify({"error": result.get("message", "Could not delete period")}), 400
    return jsonify({"message": "Timesheet period deleted"})


@api_v1_bp.route("/timesheet-policy", methods=["GET"])
@require_api_token("read:time_entries")
def get_timesheet_policy():
    from app.services.workforce_governance_service import WorkforceGovernanceService

    if not _is_api_approver(g.api_user):
        return forbidden_response("Access denied")
    policy = WorkforceGovernanceService().get_or_create_default_policy()
    return jsonify({"timesheet_policy": policy.to_dict()})


@api_v1_bp.route("/timesheet-policy", methods=["PUT", "PATCH"])
@require_api_token("write:time_entries")
def update_timesheet_policy():
    from app.services.workforce_governance_service import WorkforceGovernanceService

    if not g.api_user.is_admin:
        return forbidden_response("Access denied")

    service = WorkforceGovernanceService()
    policy = service.get_or_create_default_policy()
    data = request.get_json() or {}

    if "default_period_type" in data:
        policy.default_period_type = (data.get("default_period_type") or "weekly").strip().lower()
    if "auto_lock_days" in data:
        policy.auto_lock_days = data.get("auto_lock_days")
    if "approver_user_ids" in data:
        ids = data.get("approver_user_ids") or []
        if isinstance(ids, list):
            policy.approver_user_ids = ",".join(str(int(x)) for x in ids if str(x).strip())
    if "enable_multi_level_approval" in data:
        policy.enable_multi_level_approval = bool(data.get("enable_multi_level_approval"))
    if "require_rejection_comment" in data:
        policy.require_rejection_comment = bool(data.get("require_rejection_comment"))
    if "enable_admin_override" in data:
        policy.enable_admin_override = bool(data.get("enable_admin_override"))

    db.session.commit()
    return jsonify({"message": "Timesheet policy updated", "timesheet_policy": policy.to_dict()})


# ==================== Time Off ====================


@api_v1_bp.route("/time-off/leave-types", methods=["GET"])
@require_api_token("read:reports")
def list_leave_types_api():
    from app.services.workforce_governance_service import WorkforceGovernanceService

    enabled_only = request.args.get("enabled_only", "true").lower() == "true"
    items = WorkforceGovernanceService().list_leave_types(enabled_only=enabled_only)
    return jsonify({"leave_types": [i.to_dict() for i in items]})


@api_v1_bp.route("/time-off/leave-types", methods=["POST"])
@require_api_token("write:reports")
def create_leave_type_api():
    from app.models.time_off import LeaveType

    if not g.api_user.is_admin:
        return forbidden_response("Access denied")

    data = request.get_json() or {}
    name = (data.get("name") or "").strip()
    code = (data.get("code") or "").strip().lower()
    if not name or not code:
        return jsonify({"error": "name and code are required"}), 400

    leave_type = LeaveType(
        name=name,
        code=code,
        is_paid=bool(data.get("is_paid", True)),
        annual_allowance_hours=data.get("annual_allowance_hours"),
        accrual_hours_per_month=data.get("accrual_hours_per_month"),
        enabled=bool(data.get("enabled", True)),
    )
    db.session.add(leave_type)
    db.session.commit()
    return jsonify({"message": "Leave type created", "leave_type": leave_type.to_dict()}), 201


@api_v1_bp.route("/time-off/leave-types/<int:leave_type_id>", methods=["DELETE"])
@require_api_token("write:reports")
def delete_leave_type_api(leave_type_id):
    from app.services.workforce_governance_service import WorkforceGovernanceService

    if not g.api_user.is_admin:
        return forbidden_response("Access denied")
    result = WorkforceGovernanceService().delete_leave_type(leave_type_id)
    if not result.get("success"):
        return jsonify({"error": result.get("message", "Could not delete leave type")}), 400
    return jsonify({"message": "Leave type deleted"})


@api_v1_bp.route("/time-off/requests", methods=["GET"])
@require_api_token("read:time_entries")
def list_time_off_requests_api():
    from app.models.time_off import TimeOffRequest

    q = TimeOffRequest.query
    if not g.api_user.is_admin:
        q = q.filter(TimeOffRequest.user_id == g.api_user.id)
    else:
        user_id = request.args.get("user_id", type=int)
        if user_id:
            q = q.filter(TimeOffRequest.user_id == user_id)

    status = request.args.get("status")
    if status:
        q = q.filter(TimeOffRequest.status == status)

    start = _parse_date(request.args.get("start_date"))
    end = _parse_date(request.args.get("end_date"))
    if start:
        q = q.filter(TimeOffRequest.end_date >= start)
    if end:
        q = q.filter(TimeOffRequest.start_date <= end)

    items = q.order_by(TimeOffRequest.start_date.desc()).all()
    return jsonify({"time_off_requests": [i.to_dict() for i in items]})


@api_v1_bp.route("/time-off/requests", methods=["POST"])
@require_api_token("write:time_entries")
def create_time_off_request_api():
    from app.services.workforce_governance_service import WorkforceGovernanceService

    data = request.get_json() or {}
    leave_type_id = data.get("leave_type_id")
    start = _parse_date(data.get("start_date"))
    end = _parse_date(data.get("end_date"))
    if not leave_type_id or not start or not end:
        return jsonify({"error": "leave_type_id, start_date and end_date are required"}), 400

    requested_hours = data.get("requested_hours")
    if requested_hours is not None:
        try:
            from decimal import Decimal

            requested_hours = Decimal(str(requested_hours))
        except Exception:
            return jsonify({"error": "requested_hours must be numeric"}), 400

    result = WorkforceGovernanceService().create_leave_request(
        user_id=g.api_user.id,
        leave_type_id=int(leave_type_id),
        start_date=start,
        end_date=end,
        requested_hours=requested_hours,
        comment=data.get("comment"),
        submit_now=bool(data.get("submit", True)),
    )
    if not result.get("success"):
        return jsonify({"error": result.get("message", "Could not create request")}), 400
    return jsonify({"message": "Time-off request created", "time_off_request": result["request"].to_dict()}), 201


@api_v1_bp.route("/time-off/requests/<int:request_id>/approve", methods=["POST"])
@require_api_token("write:time_entries")
def approve_time_off_request_api(request_id):
    from app.services.workforce_governance_service import WorkforceGovernanceService

    if not _is_api_approver(g.api_user):
        return forbidden_response("Access denied")

    data = request.get_json() or {}
    result = WorkforceGovernanceService().review_leave_request(
        request_id=request_id, reviewer_id=g.api_user.id, approve=True, comment=data.get("comment")
    )
    if not result.get("success"):
        return jsonify({"error": result.get("message", "Could not approve request")}), 400
    return jsonify({"message": "Time-off request approved", "time_off_request": result["request"].to_dict()})


@api_v1_bp.route("/time-off/requests/<int:request_id>/reject", methods=["POST"])
@require_api_token("write:time_entries")
def reject_time_off_request_api(request_id):
    from app.services.workforce_governance_service import WorkforceGovernanceService

    if not _is_api_approver(g.api_user):
        return forbidden_response("Access denied")

    data = request.get_json() or {}
    result = WorkforceGovernanceService().review_leave_request(
        request_id=request_id, reviewer_id=g.api_user.id, approve=False, comment=data.get("comment")
    )
    if not result.get("success"):
        return jsonify({"error": result.get("message", "Could not reject request")}), 400
    return jsonify({"message": "Time-off request rejected", "time_off_request": result["request"].to_dict()})


@api_v1_bp.route("/time-off/requests/<int:request_id>", methods=["DELETE"])
@require_api_token("write:time_entries")
def delete_time_off_request_api(request_id):
    from app.services.workforce_governance_service import WorkforceGovernanceService

    result = WorkforceGovernanceService().delete_leave_request(
        request_id=request_id,
        actor_id=g.api_user.id,
        actor_can_approve=_is_api_approver(g.api_user),
    )
    if not result.get("success"):
        return jsonify({"error": result.get("message", "Could not delete request")}), 400
    return jsonify({"message": "Time-off request deleted"})


@api_v1_bp.route("/time-off/requests/<int:request_id>/pdf", methods=["GET"])
@require_api_token("read:time_entries")
def export_time_off_pdf_api(request_id):
    from app.models.time_off import TimeOffRequest
    from app.utils.time_off_pdf import build_time_off_pdf

    req = TimeOffRequest.query.get_or_404(request_id)
    if req.user_id != g.api_user.id and not g.api_user.is_admin and not _is_api_approver(g.api_user):
        return jsonify({"error": "Access denied"}), 403

    try:
        pdf_bytes = build_time_off_pdf(req)
    except Exception as e:
        return client_error_response(status=500)

    return send_file(
        io.BytesIO(pdf_bytes),
        mimetype="application/pdf",
        as_attachment=True,
        download_name=f"time_off_request_{request_id}.pdf",
    )


@api_v1_bp.route("/time-off/balances", methods=["GET"])
@require_api_token("read:time_entries")
def time_off_balances_api():
    from app.services.workforce_governance_service import WorkforceGovernanceService

    user_id = request.args.get("user_id", type=int)
    if not user_id or not g.api_user.is_admin:
        user_id = g.api_user.id
    balances = WorkforceGovernanceService().get_leave_balance(user_id=user_id)
    return jsonify({"balances": balances})


@api_v1_bp.route("/time-off/holidays", methods=["GET"])
@require_api_token("read:reports")
def list_holidays_api():
    from app.models.time_off import CompanyHoliday

    q = CompanyHoliday.query
    start = _parse_date(request.args.get("start_date"))
    end = _parse_date(request.args.get("end_date"))
    if start:
        q = q.filter(CompanyHoliday.end_date >= start)
    if end:
        q = q.filter(CompanyHoliday.start_date <= end)
    items = q.order_by(CompanyHoliday.start_date.asc()).all()
    return jsonify({"holidays": [i.to_dict() for i in items]})


@api_v1_bp.route("/time-off/holidays", methods=["POST"])
@require_api_token("write:reports")
def create_holiday_api():
    from app.models.time_off import CompanyHoliday

    if not g.api_user.is_admin:
        return forbidden_response("Access denied")

    data = request.get_json() or {}
    name = (data.get("name") or "").strip()
    start = _parse_date(data.get("start_date"))
    end = _parse_date(data.get("end_date"))
    if not name or not start or not end:
        return jsonify({"error": "name, start_date and end_date are required"}), 400

    holiday = CompanyHoliday(
        name=name, start_date=start, end_date=end, region=data.get("region"), enabled=bool(data.get("enabled", True))
    )
    db.session.add(holiday)
    db.session.commit()
    return jsonify({"message": "Holiday created", "holiday": holiday.to_dict()}), 201


@api_v1_bp.route("/time-off/holidays/<int:holiday_id>", methods=["DELETE"])
@require_api_token("write:reports")
def delete_holiday_api(holiday_id):
    from app.services.workforce_governance_service import WorkforceGovernanceService

    if not g.api_user.is_admin:
        return forbidden_response("Access denied")
    result = WorkforceGovernanceService().delete_holiday(holiday_id)
    if not result.get("success"):
        return jsonify({"error": result.get("message", "Could not delete holiday")}), 400
    return jsonify({"message": "Holiday deleted"})


# ==================== Payroll Export ====================
# Handler lives in app.routes.api_v1_exports (imported via blueprint_registry).


# ==================== Capacity and Compliance ====================


@api_v1_bp.route("/reports/capacity", methods=["GET"])
@require_api_token("read:reports")
def capacity_report_api():
    from app.services.workforce_governance_service import WorkforceGovernanceService

    start = _parse_date(request.args.get("start_date"))
    end = _parse_date(request.args.get("end_date"))
    if not start or not end:
        return jsonify({"error": "start_date and end_date are required"}), 400

    team_user_ids = request.args.get("user_ids")
    parsed_user_ids = None
    if team_user_ids:
        parsed_user_ids = []
        for raw in team_user_ids.split(","):
            raw = raw.strip()
            if raw:
                try:
                    parsed_user_ids.append(int(raw))
                except ValueError:
                    pass

    if not g.api_user.is_admin:
        parsed_user_ids = [g.api_user.id]

    rows = WorkforceGovernanceService().capacity_report(start_date=start, end_date=end, team_user_ids=parsed_user_ids)
    return jsonify({"capacity": rows, "start_date": start.isoformat(), "end_date": end.isoformat()})


@api_v1_bp.route("/reports/compliance/locked-periods", methods=["GET"])
@require_api_token("read:reports")
def compliance_locked_periods_api():
    from app.services.workforce_governance_service import WorkforceGovernanceService

    if not _is_api_approver(g.api_user):
        return forbidden_response("Access denied")

    start = _parse_date(request.args.get("start_date"))
    end = _parse_date(request.args.get("end_date"))
    rows = WorkforceGovernanceService().locked_periods_report(start_date=start, end_date=end)
    return jsonify({"locked_periods": rows})


@api_v1_bp.route("/reports/compliance/audit-events", methods=["GET"])
@require_api_token("read:reports")
def compliance_audit_events_api():
    from app.services.workforce_governance_service import WorkforceGovernanceService

    if not _is_api_approver(g.api_user):
        return forbidden_response("Access denied")

    start = _parse_date(request.args.get("start_date"))
    end = _parse_date(request.args.get("end_date"))
    user_id = request.args.get("user_id", type=int)

    rows = WorkforceGovernanceService().compliance_audit_events(start_date=start, end_date=end, user_id=user_id)
    return jsonify({"audit_events": rows})


# ==================== GPS Mileage Tracking ====================


@api_v1_bp.route("/mileage/gps/start", methods=["POST"])
@require_api_token("write:expenses")
def mileage_gps_start_api():
    from app.services.gps_tracking_service import GPSTrackingService

    data = request.get_json() or {}
    result = GPSTrackingService().start_tracking(
        user_id=g.api_user.id,
        latitude=data.get("latitude"),
        longitude=data.get("longitude"),
        location=data.get("location"),
    )
    if not result.get("success"):
        return jsonify({"error": result.get("message", "Could not start GPS tracking")}), 400
    return jsonify(result), 201


@api_v1_bp.route("/mileage/gps/<int:track_id>/point", methods=["POST"])
@require_api_token("write:expenses")
def mileage_gps_add_point_api(track_id):
    from app.services.gps_tracking_service import GPSTrackingService

    data = request.get_json() or {}
    latitude = data.get("latitude")
    longitude = data.get("longitude")
    if latitude is None or longitude is None:
        return jsonify({"error": "latitude and longitude are required"}), 400

    result = GPSTrackingService().add_track_point(
        track_id=track_id,
        latitude=latitude,
        longitude=longitude,
        user_id=g.api_user.id,
        is_admin=bool(g.api_user.is_admin),
    )
    if not result.get("success"):
        status_code = result.get("status_code", 400)
        return jsonify({"error": result.get("message", "Could not add GPS point")}), status_code
    return jsonify(result)


@api_v1_bp.route("/mileage/gps/<int:track_id>/stop", methods=["POST"])
@require_api_token("write:expenses")
def mileage_gps_stop_api(track_id):
    from app.services.gps_tracking_service import GPSTrackingService

    data = request.get_json() or {}
    result = GPSTrackingService().stop_tracking(
        track_id=track_id,
        latitude=data.get("latitude"),
        longitude=data.get("longitude"),
        location=data.get("location"),
        user_id=g.api_user.id,
        is_admin=bool(g.api_user.is_admin),
    )
    if not result.get("success"):
        status_code = result.get("status_code", 400)
        return jsonify({"error": result.get("message", "Could not stop GPS tracking")}), status_code
    return jsonify(result)


@api_v1_bp.route("/mileage/gps/<int:track_id>/expense", methods=["POST"])
@require_api_token("write:expenses")
def mileage_gps_create_expense_api(track_id):
    from app.services.gps_tracking_service import GPSTrackingService

    data = request.get_json() or {}
    result = GPSTrackingService().create_expense_from_track(
        track_id=track_id,
        project_id=data.get("project_id"),
        rate_per_km=data.get("rate_per_km"),
        user_id=g.api_user.id,
        is_admin=bool(g.api_user.is_admin),
    )
    if not result.get("success"):
        status_code = result.get("status_code", 400)
        return jsonify({"error": result.get("message", "Could not create expense from GPS track")}), status_code
    return jsonify(result)


@api_v1_bp.route("/mileage/gps", methods=["GET"])
@require_api_token("read:expenses")
def mileage_gps_list_api():
    from app.services.gps_tracking_service import GPSTrackingService

    start = parse_datetime(request.args.get("start_date")) if request.args.get("start_date") else None
    end = parse_datetime(request.args.get("end_date")) if request.args.get("end_date") else None

    user_id = request.args.get("user_id", type=int)
    if not user_id or not g.api_user.is_admin:
        user_id = g.api_user.id

    tracks = GPSTrackingService().get_user_tracks(user_id=user_id, start_date=start, end_date=end)
    return jsonify({"tracks": tracks})


# ==================== Focus / Pomodoro Sessions ====================


@api_v1_bp.route("/focus-sessions/active", methods=["GET"])
@require_api_token("read:time_entries")
def api_v1_focus_active():
    from app.services.pomodoro_service import PomodoroService

    session = PomodoroService().get_active_session(g.api_user.id)
    return jsonify({"session": session.to_dict() if session else None})


@api_v1_bp.route("/focus-sessions/start", methods=["POST"])
@require_api_token("write:time_entries")
def api_v1_focus_start():
    from app.services.pomodoro_service import PomodoroService

    data = request.get_json() or {}
    user = g.api_user
    result = PomodoroService().start_session(
        user_id=user.id,
        project_id=data.get("project_id"),
        task_id=data.get("task_id"),
        pomodoro_length=int(data.get("pomodoro_length") or getattr(user, "pomodoro_length", None) or 25),
        short_break_length=int(data.get("short_break_length") or getattr(user, "pomodoro_short_break", None) or 5),
        long_break_length=int(data.get("long_break_length") or getattr(user, "pomodoro_long_break", None) or 15),
        long_break_interval=int(
            data.get("long_break_interval") or getattr(user, "pomodoro_long_break_interval", None) or 4
        ),
    )
    if not result.get("success"):
        return jsonify(result), 409
    return jsonify(result), 201


@api_v1_bp.route("/focus-sessions/<int:session_id>/cycle", methods=["POST"])
@require_api_token("write:time_entries")
def api_v1_focus_cycle(session_id):
    from app.services.pomodoro_service import PomodoroService

    fs = FocusSession.query.get_or_404(session_id)
    if fs.user_id != g.api_user.id and not g.api_user.is_admin:
        return jsonify({"error": "Access denied"}), 403
    if fs.ended_at:
        return jsonify({"error": "Session already ended"}), 400
    return jsonify(PomodoroService().complete_cycle(session_id))


@api_v1_bp.route("/focus-sessions/<int:session_id>/interrupt", methods=["POST"])
@require_api_token("write:time_entries")
def api_v1_focus_interrupt(session_id):
    from app.services.pomodoro_service import PomodoroService

    data = request.get_json() or {}
    fs = FocusSession.query.get_or_404(session_id)
    if fs.user_id != g.api_user.id and not g.api_user.is_admin:
        return jsonify({"error": "Access denied"}), 403
    if fs.ended_at:
        return jsonify({"error": "Session already ended"}), 400
    return jsonify(PomodoroService().log_interruption(session_id, reason=data.get("reason")))


@api_v1_bp.route("/focus-sessions/finish", methods=["POST"])
@require_api_token("write:time_entries")
def api_v1_focus_finish():
    from app.services.pomodoro_service import PomodoroService

    data = request.get_json() or {}
    session_id = data.get("session_id")
    if not session_id:
        return jsonify({"error": "session_id is required"}), 400
    fs = FocusSession.query.get_or_404(session_id)
    if fs.user_id != g.api_user.id and not g.api_user.is_admin:
        return jsonify({"error": "Access denied"}), 403
    return jsonify(PomodoroService().end_session(session_id, notes=(data.get("notes") or "").strip() or None))


@api_v1_bp.route("/focus-sessions/summary", methods=["GET"])
@require_api_token("read:time_entries")
def api_v1_focus_summary():
    from app.services.pomodoro_service import PomodoroService

    days = int(request.args.get("days", 7))
    return jsonify(PomodoroService().get_session_stats(g.api_user.id, days=days))


# ==================== Gamification ====================


@api_v1_bp.route("/gamification/me", methods=["GET"])
@require_api_token("read:users")
def api_v1_gamification_me():
    """Return badges and points for the authenticated API user."""
    blocked = _require_module_enabled_for_api("gamification")
    if blocked:
        return blocked

    from app.routes.gamification import ensure_default_gamification_data
    from app.services.gamification_service import GamificationService

    ensure_default_gamification_data()
    svc = GamificationService()
    return jsonify(
        {
            "badges": svc.get_user_badges(g.api_user.id),
            "points": svc.get_user_points(g.api_user.id),
        }
    )


@api_v1_bp.route("/gamification/badges", methods=["GET"])
@require_api_token("read:users")
def api_v1_gamification_badges():
    """List active badge definitions."""
    blocked = _require_module_enabled_for_api("gamification")
    if blocked:
        return blocked

    from app.models.gamification import Badge
    from app.routes.gamification import ensure_default_gamification_data

    ensure_default_gamification_data()
    badges = Badge.query.filter_by(is_active=True).order_by(Badge.points.asc()).all()
    return jsonify({"badges": [b.to_dict() for b in badges]})


@api_v1_bp.route("/gamification/leaderboard", methods=["GET"])
@require_api_token("read:users")
def api_v1_gamification_leaderboard():
    """Return leaderboard entries for an active board."""
    blocked = _require_module_enabled_for_api("gamification")
    if blocked:
        return blocked

    from app.models.gamification import Leaderboard
    from app.routes.gamification import ensure_default_gamification_data
    from app.services.gamification_service import GamificationService

    ensure_default_gamification_data()
    board_id = request.args.get("board_id", type=int)
    board = Leaderboard.query.get(board_id) if board_id else Leaderboard.query.filter_by(is_active=True).first()
    if not board:
        return jsonify({"leaderboard": None, "entries": []})

    svc = GamificationService()
    try:
        svc.calculate_leaderboard(board.id)
    except Exception:
        pass
    limit = min(request.args.get("limit", 50, type=int) or 50, 100)
    return jsonify({"leaderboard": board.to_dict(), "entries": svc.get_leaderboard(board.id, limit=limit)})


# ==================== Error Handlers ====================


@api_v1_bp.errorhandler(404)
def not_found(error):
    """Handle 404 errors"""
    return jsonify({"error": "Resource not found"}), 404


@api_v1_bp.errorhandler(500)
def internal_error(error):
    """Handle 500 errors"""
    db.session.rollback()
    return jsonify({"error": "Internal server error"}), 500
