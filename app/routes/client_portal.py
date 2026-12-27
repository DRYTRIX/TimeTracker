"""Client Portal Routes

Provides a simplified interface for clients to view their projects,
invoices, and time entries. Uses separate authentication from regular users.
"""

from datetime import date, datetime, timedelta

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    send_from_directory,
    session,
    url_for,
)
from flask_babel import gettext as _
from sqlalchemy.exc import SQLAlchemyError

from app import db
from app.models import (
    DEFAULT_WIDGET_ORDER,
    VALID_WIDGET_IDS,
    Client,
    ClientAttachment,
    ClientPortalDashboardPreference,
    Comment,
    Contact,
    Invoice,
    Issue,
    Project,
    ProjectAttachment,
    Quote,
    User,
)
from app.models.client_time_approval import ClientTimeApproval
from app.services.checkout_service import CheckoutService
from app.services.client_approval_service import ClientApprovalService
from app.services.client_notification_service import ClientNotificationService
from app.services.payment_gateway_service import PaymentGatewayService
from app.utils.backup import is_database_restore_in_progress
from app.utils.db import safe_commit
from app.utils.invoice_currency import sum_by_currency
from app.utils.safe_redirect import safe_redirect, safe_redirect_target
from app.utils.spreadsheet_safe import csv_writer

client_portal_bp = Blueprint("client_portal", __name__)


def _display_currency(invoices):
    """Resolve a display currency code from invoice data."""
    for invoice in invoices or []:
        if getattr(invoice, "currency_code", None):
            return invoice.currency_code
    return "EUR"


def _resolve_portal_contact(client):
    """Return an active contact for portal actions, creating a fallback when needed."""
    active_contacts = Contact.get_active_contacts(client.id)
    if active_contacts:
        return Contact.get_primary_contact(client.id) or active_contacts[0]

    creator = User.query.filter_by(is_active=True).order_by(User.id).first()
    if not creator:
        return None

    name_parts = (client.name or "Portal").strip().split(None, 1)
    first_name = name_parts[0] if name_parts else "Portal"
    last_name = name_parts[1] if len(name_parts) > 1 else "Contact"

    contact = Contact(
        client_id=client.id,
        first_name=first_name,
        last_name=last_name,
        created_by=creator.id,
        is_primary=True,
        role="portal",
        notes="Auto-created for client portal access",
    )
    db.session.add(contact)
    if not safe_commit("client_portal_contact_fallback", {"client_id": client.id}):
        db.session.rollback()
        return None
    return contact


# Custom error handlers for client portal
@client_portal_bp.errorhandler(403)
def handle_forbidden(error):
    """Handle 403 Forbidden errors in client portal with nice error page"""
    # Check if user is logged in as regular user (not client portal)
    from flask_login import current_user

    if current_user.is_authenticated:
        # User is logged in but accessing client portal - redirect to login
        # This clears their session and lets them log in as client portal user
        flash(_("Please log in to access the client portal."), "error")
        return redirect(url_for("client_portal.login", next=request.url))

    current_client = get_current_client()

    # If not authenticated, redirect to login instead of showing error
    if not current_client:
        flash(_("Please log in to access the client portal."), "error")
        return redirect(url_for("client_portal.login", next=request.url))

    # User is authenticated but doesn't have access - show error page
    return (
        render_template(
            "client_portal/error.html",
            error_info={
                "title": _("Access Denied"),
                "subtitle": _("403 Forbidden"),
                "message": _(
                    "You don't have permission to access this resource. Client portal access may not be enabled for your account."
                ),
                "details": [
                    _("Your account may not have client portal access enabled"),
                    _("Your account may be inactive"),
                    _("You may not be assigned to a client"),
                ],
                "show_back": True,
            },
        ),
        403,
    )


@client_portal_bp.errorhandler(404)
def handle_not_found(error):
    """Handle 404 Not Found errors in client portal with nice error page"""
    current_client = get_current_client()

    return (
        render_template(
            "client_portal/error.html",
            error_info={
                "title": _("Page Not Found"),
                "subtitle": _("404 Not Found"),
                "message": _("The page you're looking for doesn't exist or has been moved."),
                "show_back": True,
            },
        ),
        404,
    )


@client_portal_bp.errorhandler(500)
def handle_internal_error(error):
    """Handle 500 Internal Server errors in client portal with nice error page"""
    current_app.logger.exception("Internal server error in client portal")
    current_client = get_current_client()

    return (
        render_template(
            "client_portal/error.html",
            error_info={
                "title": _("Server Error"),
                "subtitle": _("500 Internal Server Error"),
                "message": _(
                    "An unexpected error occurred. Please try again later or contact support if the problem persists."
                ),
                "show_back": True,
            },
        ),
        500,
    )


def get_current_client():
    """Get the currently logged-in client from session (either Client or User portal access)"""
    from flask import has_app_context

    if has_app_context() and is_database_restore_in_progress(current_app._get_current_object()):
        return None

    try:
        client_id = session.get("client_portal_id")
        if client_id:
            return Client.query.get(client_id)

        user_id = session.get("_user_id")
        if user_id:
            user = User.query.get(user_id)
            if user and user.is_active and user.is_client_portal_user and user.client and user.client.is_active:
                return user.client
    except SQLAlchemyError:
        try:
            db.session.rollback()
        except Exception:
            pass
        return None

    return None


# Make get_current_client available to templates
@client_portal_bp.app_context_processor
def inject_get_current_client():
    """Make get_current_client available in templates and inject portal data"""
    client = get_current_client()
    pending_approvals_count = 0
    unread_notifications_count = 0

    if client:
        try:
            # Get pending approvals count with error handling
            approval_service = ClientApprovalService()
            pending_approvals = approval_service.get_pending_approvals_for_client(client.id)
            pending_approvals_count = len(pending_approvals) if pending_approvals else 0
        except Exception as e:
            current_app.logger.error(f"Error getting pending approvals count: {e}", exc_info=True)
            pending_approvals_count = 0

        try:
            # Get unread notifications count with error handling
            notification_service = ClientNotificationService()
            unread_notifications_count = notification_service.get_unread_count(client.id)
        except Exception as e:
            current_app.logger.error(f"Error getting unread notifications count: {e}", exc_info=True)
            unread_notifications_count = 0

    return dict(
        get_current_client=get_current_client,
        pending_approvals_count=pending_approvals_count,
        unread_notifications_count=unread_notifications_count,
    )


def check_client_portal_access():
    """Helper function to check if client has portal access - returns 403 for users without access, redirects to login if not authenticated

    Returns:
        Client: The Client object if access is granted
        Response: A redirect response if authentication is needed
        None: If 403 is raised (abort is called)
    """
    # Custom domain: prefer g.portal_client set by before_request (white-label host)
    domain_client = getattr(g, "portal_client", None) or getattr(g, "portal_domain_client", None)
    if domain_client is None:
        try:
            from app.utils.portal_domain import resolve_portal_client_for_host

            domain_client = resolve_portal_client_for_host()
            if domain_client is not None:
                g.portal_client = domain_client
                g.portal_domain_client = domain_client
        except Exception:
            domain_client = None

    if domain_client is not None:
        session_client_id = session.get("client_portal_id")
        if session_client_id and int(session_client_id) == domain_client.id:
            return domain_client
        g.portal_domain_client = domain_client

    # Check for Client portal authentication
    client_id = session.get("client_portal_id")
    if client_id:
        client = Client.query.get(client_id)
        if not client:
            flash(_("Please log in to access the client portal."), "error")
            return redirect(url_for("client_portal.login", next=request.url))

        if not client.has_portal_access:
            flash(_("Client portal access is not enabled for your account."), "error")
            session.pop("client_portal_id", None)  # Clear invalid session
            return redirect(url_for("client_portal.login"))

        if not client.is_active:
            flash(_("Your client account is inactive."), "error")
            session.pop("client_portal_id", None)  # Clear invalid session
            return redirect(url_for("client_portal.login"))

        return client

    # Check for User portal authentication
    user_id = session.get("_user_id")
    if user_id:
        try:
            # Convert to int if it's a string (session stores it as string)
            if isinstance(user_id, str):
                user_id = int(user_id)
            # Query with options to ensure we get fresh data and load relationships
            from sqlalchemy.orm import joinedload

            user = User.query.options(joinedload(User.client)).get(user_id)
        except (ValueError, TypeError):
            # Invalid user_id format
            flash(_("Please log in to access the client portal."), "error")
            return redirect(url_for("client_portal.login", next=request.url))
        except Exception:
            # If there's a session error, try to rollback and retry
            try:
                db.session.rollback()
                user = User.query.options(joinedload(User.client)).get(user_id)
            except Exception:
                db.session.rollback()
                flash(_("Please log in to access the client portal."), "error")
                return redirect(url_for("client_portal.login", next=request.url))

        if not user:
            flash(_("Please log in to access the client portal."), "error")
            return redirect(url_for("client_portal.login", next=request.url))

        # Check portal access directly to ensure we have the latest values
        if not (user.client_portal_enabled and user.client_id is not None):
            # User is logged in but doesn't have portal access - return 403
            abort(403)

        if not user.is_active:
            abort(403)

        # Ensure client relationship is loaded - query directly if not loaded
        if not user.client and user.client_id:
            # Query the client directly if relationship not loaded
            client = Client.query.get(user.client_id)
            if not client or not client.is_active:
                abort(403)
            return client

        if not user.client:
            abort(403)

        if not user.client.is_active:
            abort(403)

        return user.client

    # No authentication at all - redirect to login
    flash(_("Please log in to access the client portal."), "error")
    return redirect(url_for("client_portal.login", next=request.url))


def get_portal_data(client):
    """Get portal data for a client, handling both Client and User authentication"""
    # Check if this is a User accessing via client portal
    user_id = session.get("_user_id")
    if user_id:
        try:
            # Convert to int if it's a string
            if isinstance(user_id, str):
                user_id = int(user_id)
            db.session.rollback()
            user = User.query.get(user_id)
            if user and user.is_client_portal_user and user.client_id == client.id:
                # Use User's get_client_portal_data method
                return user.get_client_portal_data()
        except Exception:
            db.session.rollback()
            # Fall through to Client method

    # Otherwise use Client's get_portal_data method
    return client.get_portal_data()


def get_dashboard_preferences(client_id, user_id=None):
    """Get dashboard widget preferences for a client (and optional user). Returns None for default layout."""
    q = ClientPortalDashboardPreference.query.filter_by(client_id=client_id)
    if user_id is not None:
        try:
            uid = int(user_id) if isinstance(user_id, str) else user_id
            q = q.filter_by(user_id=uid)
        except (TypeError, ValueError):
            q = q.filter_by(user_id=None)
    else:
        q = q.filter_by(user_id=None)
    return q.first()


def get_effective_widget_layout(client_id, user_id=None):
    """Return (widget_ids, widget_order) for the dashboard. Uses saved preferences or default."""
    prefs = get_dashboard_preferences(client_id, user_id)
    if prefs and prefs.widget_ids:
        order = prefs.widget_order if prefs.widget_order is not None else prefs.widget_ids
        return list(prefs.widget_ids), list(order)
    return list(DEFAULT_WIDGET_ORDER), list(DEFAULT_WIDGET_ORDER)


@client_portal_bp.route("/client-portal/login", methods=["GET", "POST"])
def login():
    """Client portal login page"""
    domain_client = getattr(g, "portal_client", None) or getattr(g, "portal_domain_client", None)

    if request.method == "GET":
        # If already logged in, redirect to dashboard
        if get_current_client():
            return redirect(url_for("client_portal.dashboard"))
        return render_template(
            "client_portal/login.html",
            portal_client=domain_client,
            prefill_username=domain_client.portal_username if domain_client else "",
        )

    # POST - handle login
    username = request.form.get("username", "").strip()
    password = request.form.get("password", "")

    if not username or not password:
        flash(_("Username and password are required."), "error")
        return render_template(
            "client_portal/login.html",
            portal_client=domain_client,
            prefill_username=username or (domain_client.portal_username if domain_client else ""),
        )

    # Authenticate client
    client = Client.authenticate_portal(username, password)

    if not client:
        flash(_("Invalid username or password."), "error")
        return render_template(
            "client_portal/login.html",
            portal_client=domain_client,
            prefill_username=username,
        )

    # On a white-label host, only allow the mapped client to sign in
    if domain_client is not None and client.id != domain_client.id:
        flash(_("This portal is reserved for %(name)s.", name=domain_client.name), "error")
        return render_template(
            "client_portal/login.html",
            portal_client=domain_client,
            prefill_username=domain_client.portal_username or "",
        )

    # Log in the client
    from flask_login import logout_user

    logout_user()
    session.pop("_user_id", None)
    session.pop("user_id", None)
    session["client_portal_id"] = client.id
    session.permanent = True

    flash(_("Welcome, %(client_name)s!", client_name=client.name), "success")

    # Redirect to intended page or dashboard
    next_page = request.form.get("next") or request.args.get("next")
    return safe_redirect(
        next_page,
        allowed_prefixes=("/client-portal",),
        fallback=url_for("client_portal.dashboard"),
    )


@client_portal_bp.route("/client-portal/logout")
def logout():
    """Client portal logout"""
    from flask_login import logout_user

    session.pop("client_portal_id", None)
    session.pop("_user_id", None)
    session.pop("user_id", None)
    logout_user()
    flash(_("You have been logged out."), "info")
    return redirect(url_for("client_portal.login"))


@client_portal_bp.route("/client-portal/set-password", methods=["GET", "POST"])
def set_password():
    """Set or reset password using token from email"""
    token = request.args.get("token")

    if not token:
        flash(_("Invalid or missing password setup token."), "error")
        return redirect(url_for("client_portal.login"))

    # Find client by token
    client = Client.find_by_password_token(token)

    if not client:
        flash(_("Invalid or expired password setup token. Please request a new one."), "error")
        return redirect(url_for("client_portal.login"))

    if request.method == "POST":
        password = request.form.get("password", "").strip()
        password_confirm = request.form.get("password_confirm", "").strip()

        # Validate password
        if not password:
            flash(_("Password is required."), "error")
            return render_template("client_portal/set_password.html", client=client, token=token)

        if len(password) < 8:
            flash(_("Password must be at least 8 characters long."), "error")
            return render_template("client_portal/set_password.html", client=client, token=token)

        if password != password_confirm:
            flash(_("Passwords do not match."), "error")
            return render_template("client_portal/set_password.html", client=client, token=token)

        # Set password
        client.set_portal_password(password)
        client.clear_password_setup_token()

        if not safe_commit("client_set_password", {"client_id": client.id}):
            flash(_("Could not set password due to a database error."), "error")
            return render_template("client_portal/set_password.html", client=client, token=token)

        flash(_("Password set successfully! You can now log in to the portal."), "success")
        return redirect(url_for("client_portal.login"))

    return render_template("client_portal/set_password.html", client=client, token=token)


@client_portal_bp.route("/client-portal/")
def client_portal_base():
    """Handle base client portal URL with trailing slash"""
    result = check_client_portal_access()
    if not isinstance(result, Client):  # It's a redirect response
        return result
    return redirect(url_for("client_portal.dashboard"))


@client_portal_bp.route("/client-portal")
@client_portal_bp.route("/client-portal/dashboard")
def dashboard():
    """Client portal dashboard showing overview of projects, invoices, and time entries"""
    result = check_client_portal_access()
    if not isinstance(result, Client):  # It's a redirect response
        return result
    client = result
    portal_data = get_portal_data(client)

    if not portal_data:
        flash(_("Unable to load client portal data."), "error")
        return redirect(url_for("client_portal.login"))

    # Calculate statistics
    total_projects = len(portal_data["projects"])
    total_invoices = len(portal_data["invoices"])
    total_time_entries = len(portal_data["time_entries"])

    # Calculate total hours
    total_hours = sum(entry.duration_hours for entry in portal_data["time_entries"])

    # Outstanding amount per currency: amounts in different currencies are never added together
    unpaid_by_currency = sum_by_currency(
        portal_data["invoices"],
        {"unpaid": lambda inv: inv.outstanding_amount if inv.payment_status != "fully_paid" else 0},
    )
    if len(unpaid_by_currency) == 1:
        display_currency = next(iter(unpaid_by_currency))
    else:
        display_currency = _display_currency(portal_data["invoices"])

    # Get recent activity (last 30 days)
    thirty_days_ago = datetime.utcnow() - timedelta(days=30)
    recent_time_entries = [entry for entry in portal_data["time_entries"] if entry.start_time >= thirty_days_ago]

    # Group time entries by project
    project_hours = {}
    for entry in portal_data["time_entries"]:
        if not entry.project:
            continue
        project_id = entry.project.id
        if project_id not in project_hours:
            project_hours[project_id] = {"project": entry.project, "hours": 0.0}
        project_hours[project_id]["hours"] += entry.duration_hours

    # Get pending approvals count
    approval_service = ClientApprovalService()
    pending_approvals = approval_service.get_pending_approvals_for_client(client.id)
    pending_approvals_count = len(pending_approvals)

    # Get unread notifications count
    notification_service = ClientNotificationService()
    unread_notifications_count = notification_service.get_unread_count(client.id)

    # Dashboard widget layout (customizable)
    user_id = session.get("_user_id")
    widget_ids, widget_order = get_effective_widget_layout(client.id, user_id)

    return render_template(
        "client_portal/dashboard.html",
        client=client,
        projects=portal_data["projects"],
        invoices=portal_data["invoices"],
        time_entries=portal_data["time_entries"],
        total_projects=total_projects,
        total_invoices=total_invoices,
        total_time_entries=total_time_entries,
        total_hours=round(total_hours, 2),
        unpaid_by_currency=unpaid_by_currency,
        recent_time_entries=recent_time_entries,
        project_hours=list(project_hours.values()),
        pending_approvals_count=pending_approvals_count,
        unread_notifications_count=unread_notifications_count,
        widget_ids=widget_ids,
        widget_order=widget_order,
        display_currency=display_currency,
    )


@client_portal_bp.route("/client-portal/dashboard/preferences", methods=["GET"])
def dashboard_preferences_get():
    """Return current dashboard widget preferences (JSON)."""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result
    user_id = session.get("_user_id")
    widget_ids, widget_order = get_effective_widget_layout(client.id, user_id)
    return jsonify({"widget_ids": widget_ids, "widget_order": widget_order})


@client_portal_bp.route("/client-portal/dashboard/preferences", methods=["POST"])
def dashboard_preferences_post():
    """Save dashboard widget preferences. Body: { widget_ids: [], widget_order?: [] }."""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result
    user_id = session.get("_user_id")
    try:
        uid = int(user_id) if (user_id is not None and isinstance(user_id, str)) else user_id
    except (TypeError, ValueError):
        uid = None

    data = request.get_json(silent=True) or {}
    widget_ids = data.get("widget_ids")
    widget_order = data.get("widget_order")

    if not isinstance(widget_ids, list):
        return jsonify({"error": _("widget_ids must be a list")}), 400
    invalid = [w for w in widget_ids if w not in VALID_WIDGET_IDS]
    if invalid:
        return jsonify({"error": _("Invalid widget id(s): %(ids)s", ids=", ".join(invalid))}), 400
    if widget_order is not None and not isinstance(widget_order, list):
        return jsonify({"error": _("widget_order must be a list")}), 400
    if widget_order is not None:
        invalid_order = [w for w in widget_order if w not in VALID_WIDGET_IDS]
        if invalid_order:
            return jsonify({"error": _("Invalid widget id(s) in order: %(ids)s", ids=", ".join(invalid_order))}), 400

    prefs = get_dashboard_preferences(client.id, uid)
    if prefs is None:
        prefs = ClientPortalDashboardPreference(
            client_id=client.id,
            user_id=uid,
            widget_ids=widget_ids,
            widget_order=widget_order or widget_ids,
        )
        db.session.add(prefs)
    else:
        prefs.widget_ids = widget_ids
        prefs.widget_order = widget_order if widget_order is not None else widget_ids
        prefs.updated_at = datetime.utcnow()
    db.session.commit()
    order = prefs.widget_order if prefs.widget_order is not None else prefs.widget_ids
    return jsonify({"widget_ids": prefs.widget_ids, "widget_order": list(order)})


@client_portal_bp.route("/client-portal/projects")
def projects():
    """List all projects for the client"""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result
    portal_data = get_portal_data(client)

    if not portal_data:
        flash(_("Unable to load client portal data."), "error")
        return redirect(url_for("client_portal.dashboard"))

    # Calculate hours per project
    project_stats = []
    for project in portal_data["projects"]:
        project_entries = [entry for entry in portal_data["time_entries"] if entry.project_id == project.id]
        total_hours = sum(entry.duration_hours for entry in project_entries)

        project_stats.append(
            {"project": project, "total_hours": round(total_hours, 2), "entry_count": len(project_entries)}
        )

    return render_template("client_portal/projects.html", client=client, project_stats=project_stats)


@client_portal_bp.route("/client-portal/invoices")
def invoices():
    """List all invoices for the client"""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result
    portal_data = get_portal_data(client)

    if not portal_data:
        flash(_("Unable to load client portal data."), "error")
        return redirect(url_for("client_portal.dashboard"))

    # Filter invoices by status if requested
    status_filter = request.args.get("status", "all")
    filtered_invoices = portal_data["invoices"]

    if status_filter == "paid":
        filtered_invoices = [inv for inv in filtered_invoices if inv.payment_status == "fully_paid"]
    elif status_filter == "unpaid":
        filtered_invoices = [inv for inv in filtered_invoices if inv.payment_status in ["unpaid", "partially_paid"]]
    elif status_filter == "overdue":
        filtered_invoices = [inv for inv in filtered_invoices if inv.is_overdue]

    return render_template(
        "client_portal/invoices.html", client=client, invoices=filtered_invoices, status_filter=status_filter
    )


@client_portal_bp.route("/client-portal/invoices/<int:invoice_id>")
def view_invoice(invoice_id):
    """View a specific invoice"""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result

    # Verify invoice belongs to this client
    invoice = Invoice.query.get_or_404(invoice_id)
    if invoice.client_id != client.id:
        flash(_("Invoice not found."), "error")
        abort(404)

    return render_template("client_portal/invoice_detail.html", client=client, invoice=invoice)


@client_portal_bp.route("/client-portal/quotes")
def quotes():
    """List all quotes visible to the client"""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result

    # Get quotes visible to client
    quotes_list = (
        Quote.query.filter_by(client_id=client.id, visible_to_client=True).order_by(Quote.created_at.desc()).all()
    )

    return render_template("client_portal/quotes.html", client=client, quotes=quotes_list)


@client_portal_bp.route("/client-portal/quotes/<int:quote_id>")
def view_quote(quote_id):
    """View a specific quote"""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result

    # Verify quote belongs to this client and is visible
    quote = Quote.query.get_or_404(quote_id)
    if quote.client_id != client.id or not quote.visible_to_client:
        flash(_("Quote not found."), "error")
        abort(404)

    return render_template("client_portal/quote_detail.html", client=client, quote=quote)


@client_portal_bp.route("/client-portal/time-entries")
def time_entries():
    """List time entries for the client's projects"""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result
    portal_data = get_portal_data(client)

    if not portal_data:
        flash(_("Unable to load client portal data."), "error")
        return redirect(url_for("client_portal.dashboard"))

    # Filter by project if requested
    project_id = request.args.get("project_id", type=int)
    filtered_entries = portal_data["time_entries"]

    if project_id:
        filtered_entries = [entry for entry in filtered_entries if entry.project_id == project_id]

    # Filter by date range if requested
    date_from = request.args.get("date_from")
    date_to = request.args.get("date_to")

    if date_from:
        try:
            date_from_dt = datetime.strptime(date_from, "%Y-%m-%d")
            filtered_entries = [entry for entry in filtered_entries if entry.start_time.date() >= date_from_dt.date()]
        except ValueError:
            pass

    if date_to:
        try:
            date_to_dt = datetime.strptime(date_to, "%Y-%m-%d")
            filtered_entries = [entry for entry in filtered_entries if entry.start_time.date() <= date_to_dt.date()]
        except ValueError:
            pass

    return render_template(
        "client_portal/time_entries.html",
        client=client,
        projects=portal_data["projects"],
        time_entries=filtered_entries,
        selected_project_id=project_id,
        date_from=date_from,
        date_to=date_to,
    )


@client_portal_bp.route("/client-portal/issues")
def issues():
    """List all issues reported by the client"""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result

    # Check if issue reporting is enabled
    if not client.portal_issues_enabled:
        flash(_("Issue reporting is not available."), "error")
        return redirect(url_for("client_portal.dashboard"))

    # Get all issues for this client
    issues_list = Issue.get_issues_by_client(client.id)

    # Filter by status if requested
    status_filter = request.args.get("status", "all")
    if status_filter != "all":
        issues_list = [issue for issue in issues_list if issue.status == status_filter]

    # Get projects for filter dropdown
    portal_data = get_portal_data(client)
    projects = portal_data["projects"] if portal_data else []

    return render_template(
        "client_portal/issues.html",
        client=client,
        issues=issues_list,
        status_filter=status_filter,
        projects=projects,
    )


@client_portal_bp.route("/client-portal/issues/new", methods=["GET", "POST"])
def new_issue():
    """Create a new issue report"""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result

    # Check if issue reporting is enabled
    if not client.portal_issues_enabled:
        flash(_("Issue reporting is not available."), "error")
        return redirect(url_for("client_portal.dashboard"))

    # Get projects for dropdown
    portal_data = get_portal_data(client)
    projects = portal_data["projects"] if portal_data else []

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        project_id = request.form.get("project_id", type=int)
        priority = request.form.get("priority", "medium")
        submitter_name = request.form.get("submitter_name", "").strip()
        submitter_email = request.form.get("submitter_email", "").strip()

        # Validate
        if not title:
            flash(_("Title is required."), "error")
            return render_template(
                "client_portal/new_issue.html",
                client=client,
                projects=projects,
                title=title,
                description=description,
                project_id=project_id,
                priority=priority,
                submitter_name=submitter_name,
                submitter_email=submitter_email,
            )

        # Validate project belongs to client
        if project_id:
            project = Project.query.get(project_id)
            if not project or project.client_id != client.id:
                flash(_("Invalid project selected."), "error")
                return render_template(
                    "client_portal/new_issue.html",
                    client=client,
                    projects=projects,
                    title=title,
                    description=description,
                    project_id=project_id,
                    priority=priority,
                    submitter_name=submitter_name,
                    submitter_email=submitter_email,
                )

        # Create issue
        issue = Issue(
            client_id=client.id,
            title=title,
            description=description if description else None,
            project_id=project_id,
            priority=priority,
            status="open",
            submitted_by_client=True,
            client_submitter_name=submitter_name if submitter_name else None,
            client_submitter_email=submitter_email if submitter_email else None,
        )

        db.session.add(issue)

        if not safe_commit("client_create_issue", {"client_id": client.id, "issue_id": issue.id}):
            flash(_("Could not create issue due to a database error."), "error")
            return render_template(
                "client_portal/new_issue.html",
                client=client,
                projects=projects,
                title=title,
                description=description,
                project_id=project_id,
                priority=priority,
                submitter_name=submitter_name,
                submitter_email=submitter_email,
            )

        flash(_("Issue reported successfully. We will review it shortly."), "success")
        return redirect(url_for("client_portal.issues"))

    return render_template("client_portal/new_issue.html", client=client, projects=projects)


@client_portal_bp.route("/client-portal/issues/<int:issue_id>")
def view_issue(issue_id):
    """View a specific issue"""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result

    # Check if issue reporting is enabled
    if not client.portal_issues_enabled:
        flash(_("Issue reporting is not available."), "error")
        return redirect(url_for("client_portal.dashboard"))

    # Verify issue belongs to this client
    issue = Issue.query.get_or_404(issue_id)
    if issue.client_id != client.id:
        flash(_("Issue not found."), "error")
        abort(404)

    return render_template("client_portal/issue_detail.html", client=client, issue=issue)


# ==================== Time Entry Approvals ====================


@client_portal_bp.route("/client-portal/approvals")
def time_entry_approvals():
    """List pending time entry approvals for the client"""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result

    approval_service = ClientApprovalService()
    from app.models.client_time_approval import ClientApprovalStatus

    # Get pending approvals
    pending_approvals = approval_service.get_pending_approvals_for_client(client.id)

    # Get all approvals (pending, approved, rejected)
    all_approvals = (
        db.session.query(ClientTimeApproval)
        .filter_by(client_id=client.id)
        .order_by(ClientTimeApproval.requested_at.desc())
        .limit(100)
        .all()
    )

    # Get status filter
    status_filter = request.args.get("status", "pending")
    if status_filter == "pending":
        approvals = pending_approvals
    elif status_filter == "approved":
        approvals = [a for a in all_approvals if a.status == ClientApprovalStatus.APPROVED]
    elif status_filter == "rejected":
        approvals = [a for a in all_approvals if a.status == ClientApprovalStatus.REJECTED]
    else:
        approvals = all_approvals

    return render_template(
        "client_portal/approvals.html",
        client=client,
        approvals=approvals,
        pending_count=len(pending_approvals),
        status_filter=status_filter,
    )


@client_portal_bp.route("/client-portal/approvals/<int:approval_id>")
def view_approval(approval_id):
    """View a specific time entry approval"""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result

    from app.models.client_time_approval import ClientTimeApproval

    approval = ClientTimeApproval.query.get_or_404(approval_id)

    # Verify approval belongs to this client
    if approval.client_id != client.id:
        flash(_("Approval not found."), "error")
        abort(404)

    return render_template("client_portal/approval_detail.html", client=client, approval=approval)


@client_portal_bp.route("/client-portal/approvals/<int:approval_id>/approve", methods=["POST"])
def approve_time_entry(approval_id):
    """Approve a time entry"""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result

    from app.models.client_time_approval import ClientTimeApproval

    approval = ClientTimeApproval.query.get_or_404(approval_id)

    # Verify approval belongs to this client
    if approval.client_id != client.id:
        flash(_("Approval not found."), "error")
        abort(404)

    # Get contact ID (use primary contact or auto-created portal fallback)
    contact = _resolve_portal_contact(client)
    if not contact:
        flash(_("No contact found for approval."), "error")
        return redirect(url_for("client_portal.time_entry_approvals"))

    comment = request.form.get("comment", "").strip()

    approval_service = ClientApprovalService()
    result = approval_service.approve(approval_id, contact.id, comment)

    if result["success"]:
        flash(_("Time entry approved successfully."), "success")
    else:
        flash(_("Error approving time entry: %(error)s", error=result.get("message", "Unknown error")), "error")

    return redirect(url_for("client_portal.view_approval", approval_id=approval_id))


@client_portal_bp.route("/client-portal/approvals/<int:approval_id>/reject", methods=["POST"])
def reject_time_entry(approval_id):
    """Reject a time entry"""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result

    from app.models.client_time_approval import ClientTimeApproval

    approval = ClientTimeApproval.query.get_or_404(approval_id)

    # Verify approval belongs to this client
    if approval.client_id != client.id:
        flash(_("Approval not found."), "error")
        abort(404)

    reason = request.form.get("reason", "").strip()
    if not reason:
        flash(_("Rejection reason is required."), "error")
        return redirect(url_for("client_portal.view_approval", approval_id=approval_id))

    # Get contact ID
    contact = _resolve_portal_contact(client)
    if not contact:
        flash(_("No contact found for approval."), "error")
        return redirect(url_for("client_portal.time_entry_approvals"))

    approval_service = ClientApprovalService()
    result = approval_service.reject(approval_id, contact.id, reason)

    if result["success"]:
        flash(_("Time entry rejected."), "info")
    else:
        flash(_("Error rejecting time entry: %(error)s", error=result.get("message", "Unknown error")), "error")

    return redirect(url_for("client_portal.view_approval", approval_id=approval_id))


# ==================== Quote Approval ====================


@client_portal_bp.route("/client-portal/quotes/<int:quote_id>/accept", methods=["POST"])
def accept_quote(quote_id):
    """Accept a quote"""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result

    quote = Quote.query.get_or_404(quote_id)
    if quote.client_id != client.id or not quote.visible_to_client:
        flash(_("Quote not found."), "error")
        abort(404)

    if quote.status not in ["draft", "sent"]:
        flash(_("This quote cannot be accepted."), "error")
        return redirect(url_for("client_portal.view_quote", quote_id=quote_id))

    # Update quote status
    quote.status = "accepted"
    quote.accepted_at = datetime.utcnow()
    quote.accepted_by = None  # Client acceptance, not user

    # Notify admin users
    from app.models import User as UserModel
    from app.utils.email import send_template_email

    admins = [u for u in UserModel.query.filter_by(is_active=True).all() if u.is_admin]
    for admin in admins:
        if admin.email:
            try:
                send_template_email(
                    to=admin.email,
                    subject=f"Quote {quote.quote_number} Accepted by Client",
                    template="email/quote_accepted.html",
                    quote=quote,
                    client=client,
                    user=admin,
                )
            except Exception as e:
                current_app.logger.error(f"Error sending quote acceptance email: {e}")

    db.session.commit()
    flash(_("Quote accepted successfully. We will contact you shortly."), "success")
    return redirect(url_for("client_portal.view_quote", quote_id=quote_id))


@client_portal_bp.route("/client-portal/quotes/<int:quote_id>/sign", methods=["POST"])
def sign_quote(quote_id):
    """Sign and accept a quote from the client portal."""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result

    quote = Quote.query.get_or_404(quote_id)
    if quote.client_id != client.id or not quote.visible_to_client:
        flash(_("Quote not found."), "error")
        abort(404)

    if quote.status not in ["draft", "sent"] or quote.is_expired:
        flash(_("This quote cannot be signed."), "error")
        return redirect(url_for("client_portal.view_quote", quote_id=quote_id))

    signature_data = (request.form.get("signature_data") or "").strip()
    if not signature_data.startswith("data:image/png;base64,"):
        flash(_("A signature is required to accept this quote."), "error")
        return redirect(url_for("client_portal.view_quote", quote_id=quote_id))

    try:
        quote.apply_signature(
            signature_data=signature_data,
            signed_by_name=request.form.get("signed_by_name") or client.name,
            signed_by_email=request.form.get("signed_by_email") or client.email,
            signed_ip=request.remote_addr,
        )
        from app.utils.db import safe_commit

        if not safe_commit("portal_sign_quote", {"quote_id": quote.id}):
            flash(_("Could not save signature."), "error")
            return redirect(url_for("client_portal.view_quote", quote_id=quote_id))
        flash(_("Quote signed and accepted."), "success")
        from app.models import User as UserModel
        from app.utils.email import send_template_email

        try:
            admins = UserModel.query.filter_by(role="admin", is_active=True).all()
            for admin in admins:
                if admin.email:
                    send_template_email(
                        to=admin.email,
                        subject=f"Quote {quote.quote_number} Signed by Client",
                        template="email/quote_accepted.html",
                        quote=quote,
                    )
        except Exception as e:
            current_app.logger.error(f"Error sending quote signature email: {e}")
    except ValueError:
        flash(_("Could not sign quote. Please try again."), "error")
    return redirect(url_for("client_portal.view_quote", quote_id=quote_id))


@client_portal_bp.route("/client-portal/quotes/<int:quote_id>/reject", methods=["POST"])
def reject_quote(quote_id):
    """Reject a quote"""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result

    quote = Quote.query.get_or_404(quote_id)
    if quote.client_id != client.id or not quote.visible_to_client:
        flash(_("Quote not found."), "error")
        abort(404)

    if quote.status not in ["draft", "sent"]:
        flash(_("This quote cannot be rejected."), "error")
        return redirect(url_for("client_portal.view_quote", quote_id=quote_id))

    reason = request.form.get("reason", "").strip()

    # Update quote status
    quote.status = "rejected"
    quote.rejected_at = datetime.utcnow()
    quote.rejection_reason = reason

    from app.utils.inventory_reservations import cancel_quote_stock_reservations

    cancel_quote_stock_reservations(quote.id)

    # Notify admin users
    from app.models import User as UserModel
    from app.utils.email import send_template_email

    admins = [u for u in UserModel.query.filter_by(is_active=True).all() if u.is_admin]
    for admin in admins:
        if admin.email:
            try:
                send_template_email(
                    to=admin.email,
                    subject=f"Quote {quote.quote_number} Rejected by Client",
                    template="email/quote_rejected.html",
                    quote=quote,
                    client=client,
                    reason=reason,
                    user=admin,
                )
            except Exception as e:
                current_app.logger.error(f"Error sending quote rejection email: {e}")

    db.session.commit()
    flash(_("Quote rejected. We appreciate your feedback."), "info")
    return redirect(url_for("client_portal.quotes"))


# ==================== Invoice Payment ====================


@client_portal_bp.route("/client-portal/invoices/<int:invoice_id>/pay")
def pay_invoice(invoice_id):
    """Pay an invoice via payment gateway"""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result

    invoice = Invoice.query.get_or_404(invoice_id)
    if invoice.client_id != client.id:
        flash(_("Invoice not found."), "error")
        abort(404)

    # Check if invoice is already paid
    if invoice.payment_status == "fully_paid":
        flash(_("This invoice is already paid."), "info")
        return redirect(url_for("client_portal.view_invoice", invoice_id=invoice_id))

    # Get active payment gateway
    payment_service = PaymentGatewayService()
    gateway = payment_service.get_active_gateway()

    if not gateway:
        flash(_("Online payment is not currently available. Please contact us for payment instructions."), "warning")
        return redirect(url_for("client_portal.view_invoice", invoice_id=invoice_id))

    return redirect(url_for("client_portal.checkout_invoice", invoice_id=invoice_id))


@client_portal_bp.route("/client-portal/invoices/<int:invoice_id>/checkout")
def checkout_invoice(invoice_id):
    """Start client-portal checkout for an invoice"""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result

    invoice = Invoice.query.get_or_404(invoice_id)
    if invoice.client_id != client.id:
        flash(_("Invoice not found."), "error")
        abort(404)

    if invoice.payment_status == "fully_paid":
        flash(_("This invoice is already paid."), "info")
        return redirect(url_for("client_portal.view_invoice", invoice_id=invoice_id))

    checkout = CheckoutService()
    gateway = checkout.get_checkout_gateway()
    if not gateway:
        flash(_("Online payment is not currently available. Please contact us for payment instructions."), "warning")
        return redirect(url_for("client_portal.view_invoice", invoice_id=invoice_id))

    pay_result = checkout.start_checkout(
        invoice,
        success_endpoint="client_portal.payment_success",
        cancel_endpoint="client_portal.view_invoice",
    )
    if pay_result.get("success"):
        return redirect(pay_result["url"])
    flash(pay_result.get("message") or _("Payment could not be started."), "error")
    return redirect(url_for("client_portal.view_invoice", invoice_id=invoice_id))


@client_portal_bp.route("/client-portal/payment/success")
def payment_success():
    """Client portal payment return URL"""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result

    invoice_id = request.args.get("invoice_id", type=int)
    if not invoice_id:
        flash(_("Invalid payment return."), "error")
        return redirect(url_for("client_portal.invoices"))

    invoice = Invoice.query.get_or_404(invoice_id)
    if invoice.client_id != result.id:
        abort(404)

    checkout = CheckoutService()
    gateway = checkout.get_checkout_gateway()
    token = request.args.get("token")
    if gateway and gateway.provider == "paypal" and token:
        capture_result = checkout.capture_paypal_return(gateway, token, invoice_id)
        if not capture_result.get("success"):
            flash(_("Payment capture failed. Please contact support."), "error")
            return redirect(url_for("client_portal.view_invoice", invoice_id=invoice_id))

    db.session.refresh(invoice)
    if invoice.payment_status == "fully_paid":
        flash(_("Thank you! Your payment has been received."), "success")
    else:
        flash(
            _("Your payment is being processed. We will confirm once it is complete."),
            "info",
        )
    return redirect(url_for("client_portal.view_invoice", invoice_id=invoice_id))


@client_portal_bp.route("/client-portal/invoices/<int:invoice_id>/pdf")
def invoice_pdf(invoice_id):
    """Download PDF for an invoice via the client portal."""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result

    invoice = Invoice.query.get_or_404(invoice_id)
    if invoice.client_id != client.id:
        flash(_("Invoice not found."), "error")
        abort(404)

    import io

    from flask import current_app, send_file

    from app.models import Settings

    try:
        from app.utils.pdf_generator import InvoicePDFGenerator

        settings = Settings.get_settings()
        pdf_generator = InvoicePDFGenerator(invoice, settings=settings, page_size="A4")
        pdf_bytes = pdf_generator.generate_pdf()
    except Exception:
        try:
            from app.utils.pdf_generator_fallback import InvoicePDFGeneratorFallback

            settings = Settings.get_settings()
            pdf_generator = InvoicePDFGeneratorFallback(invoice, settings=settings)
            pdf_bytes = pdf_generator.generate_pdf()
        except Exception as exc:
            current_app.logger.error("Client portal PDF generation failed for invoice %s: %s", invoice_id, exc)
            flash(_("PDF generation failed. Please try again later."), "error")
            return redirect(url_for("client_portal.view_invoice", invoice_id=invoice_id))

    # The receipts and bills the invoice is set to attach follow it in the same PDF
    from app.utils.invoice_receipts import attach_invoice_files

    pdf_bytes, _attached = attach_invoice_files(pdf_bytes, invoice, "client portal")

    filename = f"{invoice.invoice_number or invoice_id}.pdf"
    return send_file(io.BytesIO(pdf_bytes), mimetype="application/pdf", as_attachment=True, download_name=filename)


# ==================== Project Comments ====================


@client_portal_bp.route("/client-portal/projects/<int:project_id>/comments", methods=["GET", "POST"])
def project_comments(project_id):
    """View and add comments to a project"""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result

    project = Project.query.get_or_404(project_id)
    if project.client_id != client.id:
        flash(_("Project not found."), "error")
        abort(404)

    if request.method == "POST":
        comment_text = request.form.get("comment", "").strip()
        if not comment_text:
            flash(_("Comment cannot be empty."), "error")
            return redirect(url_for("client_portal.project_comments", project_id=project_id))

        # Get contact for comment author (or auto-created portal fallback)
        contact = _resolve_portal_contact(client)
        if not contact:
            flash(_("Unable to post comment. Please contact support."), "error")
            return redirect(url_for("client_portal.project_comments", project_id=project_id))

        # Create comment with client contact
        comment = Comment(
            content=comment_text,
            client_contact_id=contact.id,
            project_id=project_id,
            is_internal=False,  # Client comments are visible
        )
        db.session.add(comment)
        db.session.commit()

        flash(_("Comment added successfully."), "success")
        return redirect(url_for("client_portal.project_comments", project_id=project_id))

    # Get all comments for this project (only non-internal or client comments)
    comments = (
        Comment.query.filter(
            Comment.project_id == project_id, db.or_(Comment.is_internal == False, Comment.is_client_comment == True)
        )
        .order_by(Comment.created_at.desc())
        .all()
    )

    return render_template("client_portal/project_comments.html", client=client, project=project, comments=comments)


# ==================== Notifications ====================


@client_portal_bp.route("/client-portal/notifications")
def notifications():
    """View notifications for the client"""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result

    from app.models.client_notification import ClientNotification
    from app.services.client_notification_service import ClientNotificationService

    service = ClientNotificationService()

    # Get filter
    filter_type = request.args.get("filter", "all")
    unread_only = filter_type == "unread"

    notifications_list = service.get_notifications(client.id, limit=100, unread_only=unread_only)
    unread_count = service.get_unread_count(client.id)

    return render_template(
        "client_portal/notifications.html",
        client=client,
        notifications=notifications_list,
        unread_count=unread_count,
        filter_type=filter_type,
    )


@client_portal_bp.route("/client-portal/notifications/<int:notification_id>/read", methods=["POST"])
def mark_notification_read(notification_id):
    """Mark a notification as read"""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result

    from app.services.client_notification_service import ClientNotificationService

    service = ClientNotificationService()

    success = service.mark_as_read(notification_id, client.id)
    if success:
        flash(_("Notification marked as read."), "success")
    else:
        flash(_("Notification not found."), "error")
    return redirect(url_for("client_portal.notifications"))


@client_portal_bp.route("/client-portal/notifications/mark-all-read", methods=["POST"])
def mark_all_notifications_read():
    """Mark all notifications as read"""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result

    from app.services.client_notification_service import ClientNotificationService

    service = ClientNotificationService()

    count = service.mark_all_as_read(client.id)
    flash(_("Marked %(count)d notifications as read.", count=count), "success")
    return redirect(url_for("client_portal.notifications"))


# ==================== Documents ====================


@client_portal_bp.route("/client-portal/documents")
def documents():
    """View documents/files for the client"""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result

    # Get client attachments
    attachments = (
        ClientAttachment.query.filter_by(client_id=client.id, is_visible_to_client=True)
        .order_by(ClientAttachment.uploaded_at.desc())
        .all()
    )

    # Get project attachments
    from app.models import Project, ProjectAttachment

    project_ids = [p.id for p in Project.query.filter_by(client_id=client.id).all()]
    project_attachments = []
    if project_ids:
        project_attachments = (
            ProjectAttachment.query.filter(
                ProjectAttachment.project_id.in_(project_ids), ProjectAttachment.is_visible_to_client == True
            )
            .order_by(ProjectAttachment.uploaded_at.desc())
            .all()
        )

    # Prefetch projects once (avoid N+1 Project.query.get in the loop)
    projects_by_id = {}
    if project_attachments:
        needed_ids = {att.project_id for att in project_attachments if att.project_id}
        if needed_ids:
            projects_by_id = {p.id: p for p in Project.query.filter(Project.id.in_(needed_ids)).all()}
    for att in project_attachments:
        if att.project_id:
            att.project = projects_by_id.get(att.project_id)
        att.portal_attachment_type = "project"

    for att in attachments:
        att.portal_attachment_type = "client"

    # Combine and sort
    all_attachments = list(attachments) + list(project_attachments)
    # Sort by uploaded_at, handling None values
    all_attachments.sort(
        key=lambda x: (
            x.uploaded_at
            if x.uploaded_at
            else datetime.min.replace(tzinfo=None) if hasattr(datetime.min, "tzinfo") else datetime.min
        ),
        reverse=True,
    )

    return render_template("client_portal/documents.html", client=client, attachments=all_attachments)


@client_portal_bp.route("/client-portal/documents/<int:attachment_id>/download")
def download_attachment(attachment_id):
    """Download a client or project attachment"""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result

    import os

    attachment_type = request.args.get("type", "client")
    if attachment_type not in ("client", "project"):
        flash(_("Invalid attachment type."), "error")
        return redirect(url_for("client_portal.documents"))

    from app.utils.paths import PathEscapeError, resolve_stored_upload_path, safe_path_under

    def _portal_attachment_path(stored: str) -> str:
        if stored.startswith("uploads/"):
            return safe_path_under(
                os.path.join(current_app.root_path, "static", "uploads"),
                os.path.basename(stored),
            )
        # Paths under app/static (e.g. uploads/... stored without leading convention)
        return resolve_stored_upload_path(current_app.root_path, stored, under="static")

    if attachment_type == "client":
        attachment = ClientAttachment.query.get(attachment_id)
        if attachment and attachment.client_id == client.id and attachment.is_visible_to_client:
            try:
                file_path = _portal_attachment_path(attachment.file_path)
            except PathEscapeError:
                flash(_("Attachment not found or access denied."), "error")
                return redirect(url_for("client_portal.documents"))
            if os.path.isfile(file_path):
                return send_file(file_path, as_attachment=True, download_name=attachment.original_filename)
    else:
        attachment = ProjectAttachment.query.get(attachment_id)
        if attachment:
            project = Project.query.get(attachment.project_id)
            if project and project.client_id == client.id and attachment.is_visible_to_client:
                try:
                    file_path = _portal_attachment_path(attachment.file_path)
                except PathEscapeError:
                    flash(_("Attachment not found or access denied."), "error")
                    return redirect(url_for("client_portal.documents"))
                if os.path.isfile(file_path):
                    return send_file(file_path, as_attachment=True, download_name=attachment.original_filename)

    flash(_("Attachment not found or access denied."), "error")
    return redirect(url_for("client_portal.documents"))


# ==================== Reports ====================


def _report_days_from_request():
    """Parse and clamp days query param (1-365). Default 30."""
    days = request.args.get("days", 30, type=int)
    if days is None:
        days = 30
    return max(1, min(365, days))


@client_portal_bp.route("/client-portal/reports")
def reports():
    """View client-specific reports (first version: project progress, invoice/payment, task/status, time by date)."""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result

    portal_data = get_portal_data(client)
    if not portal_data:
        flash(_("Unable to load report data."), "error")
        return redirect(url_for("client_portal.dashboard"))

    from app.services.client_report_service import build_report_data

    date_range_days = _report_days_from_request()
    report_data = build_report_data(client, portal_data, date_range_days=date_range_days)

    # CSV export via same route
    if request.args.get("format") == "csv":
        return _reports_csv_response(client, report_data, date_range_days)

    return render_template(
        "client_portal/reports.html",
        client=client,
        total_hours=report_data["total_hours"],
        project_hours=report_data["project_hours"],
        invoice_summary=report_data["invoice_summary"],
        task_summary=report_data["task_summary"],
        time_by_date=report_data["time_by_date"],
        recent_entries=report_data["recent_entries"],
        date_range_days=date_range_days,
        report_currency=report_data["invoice_summary"].get("currency", "EUR"),
    )


def _reports_csv_response(client, report_data, date_range_days):
    """Build CSV download from report_data (same access as reports())."""
    import csv
    import io

    from flask import Response

    output = io.StringIO()
    writer = csv_writer(output)
    writer.writerow([_("Client Report"), client.name, _("Last %(days)s days") % {"days": date_range_days}])
    writer.writerow([])
    writer.writerow([_("Summary")])
    writer.writerow([_("Total Hours"), report_data["total_hours"]])
    inv = report_data["invoice_summary"]
    for label, key in ((_("Total Invoiced"), "total"), (_("Paid"), "paid"), (_("Outstanding"), "unpaid")):
        if len(inv["by_currency"]) > 1:
            # One row per currency, with its code: the amounts are never added together
            for code, row in inv["by_currency"].items():
                writer.writerow([label, row[key], code])
        else:
            writer.writerow([label, inv[key]])
    writer.writerow([])
    writer.writerow([_("Hours by Project")])
    writer.writerow([_("Project"), _("Hours"), _("Billable Hours")])
    for ph in report_data["project_hours"]:
        p = ph.get("project")
        name = p.name if p else ""
        writer.writerow([name, ph.get("hours", 0), ph.get("billable_hours", 0)])
    writer.writerow([])
    writer.writerow([_("Time by Date")])
    writer.writerow([_("Date"), _("Hours")])
    for row in report_data["time_by_date"]:
        writer.writerow([row.get("date", ""), row.get("hours", 0)])
    output.seek(0)
    filename = f"client-report-{date.today().isoformat()}.csv"
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


# ==================== Activity Feed ====================


@client_portal_bp.route("/client-portal/activity")
def activity_feed():
    """View project activity feed (client-visible events only)."""
    result = check_client_portal_access()
    if not isinstance(result, Client):
        return result
    client = result

    from app.services.client_activity_feed_service import get_client_activity_feed

    feed_items = get_client_activity_feed(client.id, limit=50)
    return render_template(
        "client_portal/activity_feed.html",
        client=client,
        feed_items=feed_items,
    )


@client_portal_bp.route("/client-portal/survey/<token>", methods=["GET", "POST"])
def survey_response(token):
    """Public token-based NPS survey form (no portal login required)."""
    from app.models.client_survey import ClientSurvey
    from app.utils.db import safe_commit

    survey = ClientSurvey.query.filter_by(token=token).first_or_404()
    client = Client.query.get(survey.client_id)

    if request.method == "POST" and not survey.is_completed and not survey.is_expired:
        try:
            score = int(request.form.get("nps_score"))
            survey.submit(score, comment=request.form.get("comment"))
            if not safe_commit("submit_client_survey", {"survey_id": survey.id}):
                flash(_("Could not save your feedback. Please try again."), "error")
            else:
                flash(_("Thank you for your feedback!"), "success")
        except (TypeError, ValueError):
            flash(_("Invalid score."), "error")

    # Minimal render without requiring portal session — use survey template
    # which extends portal base; inject a fake session-free path by setting client.
    return render_template("client_portal/survey.html", survey=survey, client=client or Client(name="Client"))


@client_portal_bp.route("/client-portal/messages")
def portal_messages():
    """Client portal communication hub."""
    client = check_client_portal_access()
    if not isinstance(client, Client):
        return client

    from app.services.client_message_service import ClientMessageService

    service = ClientMessageService()
    messages = service.list_messages(client.id)
    service.mark_thread_read(client.id, for_sender_type="client")
    return render_template("client_portal/messages.html", client=client, messages=messages)


@client_portal_bp.route("/client-portal/messages", methods=["POST"])
def portal_send_message():
    """Client sends a message to the team."""
    client = check_client_portal_access()
    if not isinstance(client, Client):
        return client

    from app.services.client_message_service import ClientMessageService

    body = request.form.get("body") or (request.get_json(silent=True) or {}).get("body")
    service = ClientMessageService()
    msg = service.send(
        client.id,
        sender_type="client",
        body=body or "",
        sender_id=client.id,
        sender_name=client.name,
    )
    if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
        if not msg:
            return jsonify({"success": False, "error": "empty"}), 400
        return jsonify({"success": True, "message": msg.to_dict()})
    if not msg:
        flash(_("Message cannot be empty."), "error")
    else:
        flash(_("Message sent."), "success")
    return redirect(url_for("client_portal.portal_messages"))


@client_portal_bp.route("/client-portal/messages/poll")
def portal_poll_messages():
    """JSON poll for new portal messages."""
    client = check_client_portal_access()
    if not isinstance(client, Client):
        return client

    from app.services.client_message_service import ClientMessageService

    after_id = request.args.get("after_id", type=int)
    service = ClientMessageService()
    messages = service.list_messages(client.id, after_id=after_id)
    return jsonify({"messages": [m.to_dict() for m in messages]})


@client_portal_bp.route("/client-portal/messages/stream")
def portal_messages_stream():
    """Server-Sent Events stream for live message updates."""
    client = check_client_portal_access()
    if not isinstance(client, Client):
        return client

    import json
    import time

    from app.services.client_message_service import ClientMessageService

    def generate():
        service = ClientMessageService()
        last_id = request.args.get("after_id", type=int) or 0
        for _tick in range(60):
            messages = service.list_messages(client.id, after_id=last_id, limit=50)
            if messages:
                last_id = messages[-1].id
                payload = json.dumps({"messages": [m.to_dict() for m in messages]})
                yield f"data: {payload}\n\n"
            else:
                yield ": keepalive\n\n"
            time.sleep(2)

    return current_app.response_class(generate(), mimetype="text/event-stream")
