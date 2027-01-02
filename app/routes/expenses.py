import csv
import io
import json
import os
from datetime import date, datetime, timedelta
from decimal import Decimal

from flask import (
    Blueprint,
    current_app,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    send_file,
    send_from_directory,
    url_for,
)
from flask_babel import gettext as _
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

from app import db, log_event, track_event
from app.models import Client, Expense, Project, User
from app.utils.db import safe_commit
from app.utils.error_handling import DEFAULT_CLIENT_ERROR, client_error_payload, client_error_response, safe_file_remove
from app.utils.invoice_currency import currency_form_context, posted_currency
from app.utils.module_helpers import module_enabled
from app.utils.ocr import get_suggested_expense_data, is_ocr_available, scan_receipt
from app.utils.scope_filter import client_options, project_options
from app.utils.spreadsheet_safe import csv_writer

expenses_bp = Blueprint("expenses", __name__)

# File upload configuration
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "pdf"}
UPLOAD_FOLDER = "uploads/receipts"


def _can_approve_expenses(user):
    return bool(user and (user.is_admin or user.has_permission("view_all_time_entries")))


def _notify_expense_approvers(expense):
    try:
        from app.utils.notification_service import NotificationService

        admins = User.query.filter(User.is_active.is_(True), User.role == "admin").all()
        extra = [u for u in User.query.filter_by(is_active=True).all() if u.is_admin]
        seen = set()
        service = NotificationService()
        for admin in list(admins) + extra:
            if admin.id in seen or admin.id == expense.user_id:
                continue
            seen.add(admin.id)
            service.send_notification(
                user_id=admin.id,
                title="Expense pending approval",
                message=f"{expense.title} ({expense.amount} {expense.currency_code}) needs review",
                type="info",
                priority="normal",
            )
    except Exception:
        current_app.logger.debug("Could not notify expense approvers", exc_info=True)


def _expense_next_redirect(expense_id):
    if request.form.get("next") == "approvals":
        return redirect(url_for("expenses.expense_approvals"))
    return redirect(url_for("expenses.view_expense", expense_id=expense_id))


def allowed_file(filename):
    """Check if file extension is allowed"""
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def get_receipt_upload_folder():
    """Get the upload folder path for expense receipts and ensure it exists."""
    # Get base upload folder and normalize to absolute path
    base_folder = current_app.config.get("UPLOAD_FOLDER", "/data/uploads")
    base_folder = os.path.abspath(base_folder)  # Ensure absolute path

    # Store receipts in receipts subdirectory to persist between container updates
    upload_folder = os.path.join(base_folder, "receipts")

    try:
        # Create directory and parent directories if they don't exist
        # os.makedirs creates parent directories by default
        os.makedirs(upload_folder, mode=0o700, exist_ok=True)

        # Verify directory exists
        if not os.path.exists(upload_folder):
            raise OSError(f"Failed to create directory {upload_folder}")

        # Verify directory is writable
        if not os.access(upload_folder, os.W_OK):
            current_app.logger.warning(
                f"Upload directory {upload_folder} exists but is not writable. " f"Please check permissions."
            )
            # Tighten permissions (only works if we have permission to do so)
            try:
                os.chmod(upload_folder, 0o700)
            except OSError:
                current_app.logger.debug("Could not chmod expense upload folder", exc_info=True)

        return upload_folder
    except OSError as e:
        current_app.logger.error(
            f"Failed to create upload directory {upload_folder}: {e}. "
            f"Please ensure the parent directory exists and has proper permissions."
        )
        raise  # Re-raise to allow callers to handle the error


@expenses_bp.route("/expenses")
@login_required
@module_enabled("expenses")
def list_expenses():
    """List all expenses with filters"""
    # Track page view
    from app import track_page_view
    from app.utils.client_lock import enforce_locked_client_id

    track_page_view("expenses_list")

    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 25, type=int)

    # Filter parameters
    status = request.args.get("status", "").strip()
    category = request.args.get("category", "").strip()
    project_id = request.args.get("project_id", type=int)
    client_id = request.args.get("client_id", type=int)
    client_id = enforce_locked_client_id(client_id)
    user_id = request.args.get("user_id", type=int)
    start_date = request.args.get("start_date", "").strip()
    end_date = request.args.get("end_date", "").strip()
    search = request.args.get("search", "").strip()
    billable = request.args.get("billable", "").strip()
    reimbursable = request.args.get("reimbursable", "").strip()

    # Build query
    query = Expense.query

    # Non-admin users can only see their own expenses or expenses they approved
    if not current_user.is_admin:
        query = query.filter(db.or_(Expense.user_id == current_user.id, Expense.approved_by == current_user.id))

    # Apply filters
    if status:
        query = query.filter(Expense.status == status)

    if category:
        query = query.filter(Expense.category == category)

    if project_id:
        query = query.filter(Expense.project_id == project_id)

    if client_id:
        query = query.filter(Expense.client_id == client_id)

    if user_id and current_user.is_admin:
        query = query.filter(Expense.user_id == user_id)

    if start_date:
        try:
            start = datetime.strptime(start_date, "%Y-%m-%d").date()
            query = query.filter(Expense.expense_date >= start)
        except ValueError:
            current_app.logger.debug("Invalid expense date filter ignored", exc_info=True)

    if end_date:
        try:
            end = datetime.strptime(end_date, "%Y-%m-%d").date()
            query = query.filter(Expense.expense_date <= end)
        except ValueError:
            current_app.logger.debug("Invalid expense date filter ignored", exc_info=True)

    if search:
        like = f"%{search}%"
        query = query.filter(
            db.or_(
                Expense.title.ilike(like),
                Expense.description.ilike(like),
                Expense.vendor.ilike(like),
                Expense.notes.ilike(like),
            )
        )

    if billable == "true":
        query = query.filter(Expense.billable == True)
    elif billable == "false":
        query = query.filter(Expense.billable == False)

    if reimbursable == "true":
        query = query.filter(Expense.reimbursable == True)
    elif reimbursable == "false":
        query = query.filter(Expense.reimbursable == False)

    # Paginate
    expenses_pagination = query.order_by(Expense.expense_date.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )

    # Get filter options
    projects = project_options(current_user)
    clients = client_options(current_user)
    only_one_client = len(clients) == 1
    single_client = clients[0] if only_one_client else None
    categories = Expense.get_expense_categories()

    # Get users for admin filter
    users = []
    if current_user.is_admin:
        users = User.query.filter_by(is_active=True).order_by(User.username).all()

    # Calculate totals for current filters (without pagination)
    total_amount = 0
    total_count = query.count()

    if total_count > 0:
        total_query = db.session.query(db.func.sum(Expense.amount + db.func.coalesce(Expense.tax_amount, 0)))

        # Apply same filters
        if status:
            total_query = total_query.filter(Expense.status == status)
        if category:
            total_query = total_query.filter(Expense.category == category)
        if project_id:
            total_query = total_query.filter(Expense.project_id == project_id)
        if client_id:
            total_query = total_query.filter(Expense.client_id == client_id)
        if user_id and current_user.is_admin:
            total_query = total_query.filter(Expense.user_id == user_id)
        if start_date:
            try:
                start = datetime.strptime(start_date, "%Y-%m-%d").date()
                total_query = total_query.filter(Expense.expense_date >= start)
            except ValueError:
                current_app.logger.debug("Invalid expense date filter ignored", exc_info=True)
        if end_date:
            try:
                end = datetime.strptime(end_date, "%Y-%m-%d").date()
                total_query = total_query.filter(Expense.expense_date <= end)
            except ValueError:
                current_app.logger.debug("Invalid expense date filter ignored", exc_info=True)

        # Non-admin users restriction
        if not current_user.is_admin:
            total_query = total_query.filter(
                db.or_(Expense.user_id == current_user.id, Expense.approved_by == current_user.id)
            )

        total_amount = total_query.scalar() or 0

    return render_template(
        "expenses/list.html",
        expenses=expenses_pagination.items,
        pagination=expenses_pagination,
        projects=projects,
        clients=clients,
        only_one_client=only_one_client,
        single_client=single_client,
        categories=categories,
        users=users,
        total_amount=float(total_amount),
        total_count=total_count,
        # Pass back filter values
        status=status,
        category=category,
        project_id=project_id,
        client_id=client_id,
        user_id=user_id,
        start_date=start_date,
        end_date=end_date,
        search=search,
        billable=billable,
        reimbursable=reimbursable,
    )


@expenses_bp.route("/expenses/create", methods=["GET", "POST"])
@login_required
def create_expense():
    """Create a new expense"""
    if request.method == "GET":
        # Get data for form
        projects = project_options(current_user)
        clients = client_options(current_user)
        only_one_client = len(clients) == 1
        single_client = clients[0] if only_one_client else None
        categories = Expense.get_expense_categories()
        payment_methods = Expense.get_payment_methods()

        return render_template(
            "expenses/form.html",
            expense=None,
            projects=projects,
            clients=clients,
            only_one_client=only_one_client,
            single_client=single_client,
            categories=categories,
            payment_methods=payment_methods,
            **currency_form_context(),
        )

    try:
        from app.utils.client_lock import enforce_locked_client_id, get_locked_client_id

        # Get form data
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "").strip()
        amount = request.form.get("amount", "0").strip()
        currency_code = posted_currency(request.form)
        tax_amount = request.form.get("tax_amount", "0").strip()
        expense_date = request.form.get("expense_date", "").strip()

        # Validate required fields
        if not title:
            flash(_("Title is required"), "error")
            return redirect(url_for("expenses.create_expense"))

        if not category:
            flash(_("Category is required"), "error")
            return redirect(url_for("expenses.create_expense"))

        if not amount:
            flash(_("Amount is required"), "error")
            return redirect(url_for("expenses.create_expense"))

        if not expense_date:
            flash(_("Expense date is required"), "error")
            return redirect(url_for("expenses.create_expense"))

        # Parse date
        try:
            expense_date_obj = datetime.strptime(expense_date, "%Y-%m-%d").date()
        except ValueError:
            flash(_("Invalid date format"), "error")
            return redirect(url_for("expenses.create_expense"))

        # Parse amounts
        try:
            amount_decimal = Decimal(amount)
            tax_amount_decimal = Decimal(tax_amount) if tax_amount else Decimal("0")
        except (ValueError, Decimal.InvalidOperation):
            flash(_("Invalid amount format"), "error")
            return redirect(url_for("expenses.create_expense"))

        # Optional fields
        project_id = request.form.get("project_id", type=int)
        client_id = enforce_locked_client_id(request.form.get("client_id", type=int))
        payment_method = request.form.get("payment_method", "").strip()
        payment_date = request.form.get("payment_date", "").strip()
        vendor = request.form.get("vendor", "").strip()
        receipt_number = request.form.get("receipt_number", "").strip()
        notes = request.form.get("notes", "").strip()
        tags = request.form.get("tags", "").strip()
        billable = request.form.get("billable") == "on"
        reimbursable = request.form.get("reimbursable") == "on"

        # If a locked client is configured, ensure selected project matches it.
        locked_id = get_locked_client_id()
        if locked_id and project_id:
            project = Project.query.get(project_id)
            if project and getattr(project, "client_id", None) and int(project.client_id) != int(locked_id):
                flash(_("Selected project does not match the locked client."), "error")
                return redirect(url_for("expenses.create_expense"))

        from app.utils.time_entry_access import deny_if_cannot_assign_time_entry

        denied = deny_if_cannot_assign_time_entry(
            current_user.id, project_id=project_id, client_id=client_id, is_admin=current_user.is_admin
        )
        if denied:
            flash(_("You do not have access to the selected project or client."), "error")
            return redirect(url_for("expenses.create_expense"))

        # Parse payment date if provided
        payment_date_obj = None
        if payment_date:
            try:
                payment_date_obj = datetime.strptime(payment_date, "%Y-%m-%d").date()
            except ValueError:
                current_app.logger.debug("Invalid expense date filter ignored", exc_info=True)

        # Handle file upload
        receipt_path = None
        if "receipt_file" in request.files:
            file = request.files["receipt_file"]
            if file and file.filename and allowed_file(file.filename):
                try:
                    filename = secure_filename(file.filename)
                    if not filename:
                        raise ValueError("Invalid filename after sanitization")

                    # Add timestamp to filename to avoid collisions
                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    filename = f"{timestamp}_{filename}"

                    # Ensure upload directory exists and get absolute path
                    # get_receipt_upload_folder() already creates the directory and handles errors
                    upload_dir = get_receipt_upload_folder()

                    file_path = os.path.join(upload_dir, filename)
                    file.save(file_path)

                    # Store relative path for database: "uploads/receipts/filename"
                    # This matches what serve_receipt() expects
                    receipt_path = os.path.join(UPLOAD_FOLDER, filename).replace("\\", "/")

                    current_app.logger.info(f"Receipt file saved: {file_path}, stored path: {receipt_path}")
                except OSError as e:
                    current_app.logger.error(f"Error saving receipt file: {e}", exc_info=True)
                    flash(_("Error saving receipt file. Please check directory permissions."), "error")
                except Exception as e:
                    current_app.logger.error(f"Unexpected error during file upload: {e}", exc_info=True)
                    flash(_("Error uploading receipt file."), "error")

        # Create expense
        expense = Expense(
            user_id=current_user.id,
            title=title,
            category=category,
            amount=amount_decimal,
            expense_date=expense_date_obj,
            description=description,
            currency_code=currency_code,
            tax_amount=tax_amount_decimal,
            project_id=project_id,
            client_id=client_id,
            payment_method=payment_method,
            payment_date=payment_date_obj,
            vendor=vendor,
            receipt_number=receipt_number,
            receipt_path=receipt_path,
            notes=notes,
            tags=tags,
            billable=billable,
            reimbursable=reimbursable,
        )

        db.session.add(expense)

        if safe_commit(db):
            flash(_("Expense created successfully"), "success")
            log_event("expense_created", user_id=current_user.id, expense_id=expense.id)
            _notify_expense_approvers(expense)
            track_event(
                current_user.id,
                "expense.created",
                {
                    "expense_id": expense.id,
                    "category": category,
                    "amount": float(amount_decimal),
                    "billable": billable,
                    "reimbursable": reimbursable,
                },
            )
            return redirect(url_for("expenses.view_expense", expense_id=expense.id))
        else:
            flash(_("Error creating expense"), "error")
            return redirect(url_for("expenses.create_expense"))

    except Exception as e:
        current_app.logger.error(f"Error creating expense: {e}")
        flash(_("Error creating expense"), "error")
        return redirect(url_for("expenses.create_expense"))


@expenses_bp.route("/expenses/<int:expense_id>")
@login_required
def view_expense(expense_id):
    """View expense details"""
    expense = Expense.query.get_or_404(expense_id)

    # Check permission
    if not current_user.is_admin and expense.user_id != current_user.id and expense.approved_by != current_user.id:
        flash(_("You do not have permission to view this expense"), "error")
        return redirect(url_for("expenses.list_expenses"))

    # Track page view
    from app import track_page_view

    track_page_view("expense_detail", properties={"expense_id": expense_id})

    return render_template("expenses/view.html", expense=expense)


# Route to serve uploaded receipt files
@expenses_bp.route("/uploads/receipts/<path:filename>")
@login_required
def serve_receipt(filename):
    """Serve expense receipt files. Only accessible to users who can view the expense."""
    try:
        # Security: Extract just the filename to prevent path traversal
        filename = os.path.basename(filename)

        # Find the expense that owns this receipt
        # Receipt paths are stored as "uploads/receipts/filename.jpg" (normalized with forward slashes)
        receipt_path_query = os.path.join(UPLOAD_FOLDER, filename).replace("\\", "/")
        expense = Expense.query.filter_by(receipt_path=receipt_path_query).first()

        # If not found with exact match, try to find by filename only (backward compatibility)
        if not expense:
            # Try finding by just the filename part
            expenses = Expense.query.filter(Expense.receipt_path.like(f"%/{filename}")).all()
            if expenses:
                expense = expenses[0]
            else:
                # Last resort: try matching just the filename at the end
                expenses = Expense.query.filter(Expense.receipt_path.like(f"%{filename}")).all()
                if expenses:
                    expense = expenses[0]

        if not expense:
            current_app.logger.warning(f"Receipt file not found in database: {filename}")
            return "Receipt not found", 404

        # Check permission - user must be able to view the expense
        if not current_user.is_admin and expense.user_id != current_user.id and expense.approved_by != current_user.id:
            current_app.logger.warning(
                f"User {current_user.id} attempted to access receipt for expense {expense.id} without permission"
            )
            return "Permission denied", 403

        # Serve the file from the actual upload folder
        from werkzeug.utils import secure_filename

        from app.utils.paths import PathEscapeError, safe_path_under

        upload_folder = get_receipt_upload_folder()
        safe_name = secure_filename(filename)
        if not safe_name:
            return "Receipt not found", 404
        try:
            file_path = safe_path_under(upload_folder, safe_name)
        except PathEscapeError:
            return "Receipt not found", 404

        if not os.path.exists(file_path):
            current_app.logger.error(
                f"Receipt file not found on disk: {file_path} (expense.receipt_path: {expense.receipt_path})"
            )
            return "Receipt file not found", 404

        return send_from_directory(upload_folder, safe_name)
    except Exception as e:
        current_app.logger.error(f"Error serving receipt {filename}: {str(e)}", exc_info=True)
        return "Error serving receipt", 500


@expenses_bp.route("/expenses/<int:expense_id>/edit", methods=["GET", "POST"])
@login_required
def edit_expense(expense_id):
    """Edit an existing expense"""
    expense = Expense.query.get_or_404(expense_id)

    # Check permission - only owner can edit (unless admin)
    if not current_user.is_admin and expense.user_id != current_user.id:
        flash(_("You do not have permission to edit this expense"), "error")
        return redirect(url_for("expenses.view_expense", expense_id=expense_id))

    # Cannot edit approved or reimbursed expenses without admin privileges
    if not current_user.is_admin and expense.status in ["approved", "reimbursed"]:
        flash(_("Cannot edit approved or reimbursed expenses"), "error")
        return redirect(url_for("expenses.view_expense", expense_id=expense_id))

    if request.method == "GET":
        projects = project_options(current_user, include_id=expense.project_id)
        clients = client_options(current_user, include_id=expense.client_id)
        only_one_client = len(clients) == 1
        single_client = clients[0] if only_one_client else None
        categories = Expense.get_expense_categories()
        payment_methods = Expense.get_payment_methods()

        return render_template(
            "expenses/form.html",
            expense=expense,
            projects=projects,
            clients=clients,
            only_one_client=only_one_client,
            single_client=single_client,
            categories=categories,
            payment_methods=payment_methods,
            **currency_form_context(expense),
        )

    try:
        from app.utils.client_lock import enforce_locked_client_id

        # Get form data
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "").strip()
        amount = request.form.get("amount", "0").strip()
        currency_code = posted_currency(request.form, expense)
        tax_amount = request.form.get("tax_amount", "0").strip()
        expense_date = request.form.get("expense_date", "").strip()

        # Validate required fields
        if not title or not category or not amount or not expense_date:
            flash(_("Please fill in all required fields"), "error")
            return redirect(url_for("expenses.edit_expense", expense_id=expense_id))

        # Parse date
        try:
            expense_date_obj = datetime.strptime(expense_date, "%Y-%m-%d").date()
        except ValueError:
            flash(_("Invalid date format"), "error")
            return redirect(url_for("expenses.edit_expense", expense_id=expense_id))

        # Parse amounts
        try:
            amount_decimal = Decimal(amount)
            tax_amount_decimal = Decimal(tax_amount) if tax_amount else Decimal("0")
        except (ValueError, Decimal.InvalidOperation):
            flash(_("Invalid amount format"), "error")
            return redirect(url_for("expenses.edit_expense", expense_id=expense_id))

        # An issued invoice bills this expense: its amount, date, project and billable flag stay
        from app.services.invoice_costs_service import InvoiceCostsService

        locked = InvoiceCostsService().edit_lock(
            expense,
            amount=amount_decimal,
            tax_amount=tax_amount_decimal,
            date=expense_date_obj,
            project_id=request.form.get("project_id", type=int),
            billable=request.form.get("billable") == "on",
            currency_code=currency_code,
        )
        if locked:
            flash(
                _(
                    "This expense is on invoice %(number)s, which was issued: its amount, currency, date, project and "
                    "billable flag cannot change, and it cannot be deleted or rejected. Cancel the invoice first.",
                    number=locked.invoice_number,
                ),
                "error",
            )
            return redirect(url_for("expenses.view_expense", expense_id=expense_id))

        # Update expense fields
        expense.title = title
        expense.description = description
        expense.category = category
        expense.amount = amount_decimal
        expense.currency_code = currency_code
        expense.tax_amount = tax_amount_decimal
        expense.expense_date = expense_date_obj

        # Optional fields
        next_project_id = request.form.get("project_id", type=int)
        next_client_id = enforce_locked_client_id(request.form.get("client_id", type=int))
        from app.utils.time_entry_access import deny_if_cannot_assign_time_entry

        denied = deny_if_cannot_assign_time_entry(
            current_user.id,
            # Saving the record with the target it already has is always fine.
            project_id=next_project_id if next_project_id != expense.project_id else None,
            client_id=next_client_id if next_client_id != expense.client_id else None,
            is_admin=current_user.is_admin,
        )
        if denied:
            flash(_("You do not have access to the selected project or client."), "error")
            return redirect(url_for("expenses.edit_expense", expense_id=expense_id))
        expense.project_id = next_project_id
        expense.client_id = next_client_id
        expense.payment_method = request.form.get("payment_method", "").strip()
        expense.vendor = request.form.get("vendor", "").strip()
        expense.receipt_number = request.form.get("receipt_number", "").strip()
        expense.notes = request.form.get("notes", "").strip()
        expense.tags = request.form.get("tags", "").strip()
        expense.billable = request.form.get("billable") == "on"
        expense.reimbursable = request.form.get("reimbursable") == "on"

        # Parse payment date if provided
        payment_date = request.form.get("payment_date", "").strip()
        if payment_date:
            try:
                expense.payment_date = datetime.strptime(payment_date, "%Y-%m-%d").date()
            except ValueError:
                expense.payment_date = None
        else:
            expense.payment_date = None

        # Handle file upload
        if "receipt_file" in request.files:
            file = request.files["receipt_file"]
            if file and file.filename and allowed_file(file.filename):
                try:
                    filename = secure_filename(file.filename)
                    if not filename:
                        raise ValueError("Invalid filename after sanitization")

                    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    filename = f"{timestamp}_{filename}"

                    # Ensure upload directory exists and get absolute path
                    # get_receipt_upload_folder() already creates the directory and handles errors
                    upload_dir = get_receipt_upload_folder()

                    file_path = os.path.join(upload_dir, filename)
                    file.save(file_path)

                    # Delete old receipt if exists
                    if expense.receipt_path:
                        # Extract filename from receipt_path (which is like "uploads/receipts/filename.jpg")
                        old_filename = os.path.basename(expense.receipt_path)
                        old_file_path = os.path.join(upload_dir, old_filename)
                        if os.path.exists(old_file_path):
                            try:
                                os.remove(old_file_path)
                                current_app.logger.info(f"Deleted old receipt file: {old_file_path}")
                            except Exception as e:
                                current_app.logger.warning(f"Failed to delete old receipt file {old_file_path}: {e}")

                    # Store relative path for database: "uploads/receipts/filename"
                    expense.receipt_path = os.path.join(UPLOAD_FOLDER, filename).replace("\\", "/")
                    current_app.logger.info(f"Receipt file saved: {file_path}, stored path: {expense.receipt_path}")
                except OSError as e:
                    current_app.logger.error(f"Error saving receipt file: {e}", exc_info=True)
                    flash(_("Error saving receipt file. Please check directory permissions."), "error")
                except Exception as e:
                    current_app.logger.error(f"Unexpected error during file upload: {e}", exc_info=True)
                    flash(_("Error uploading receipt file."), "error")

        expense.updated_at = datetime.utcnow()
        InvoiceCostsService().record_changed(expense)

        if safe_commit(db):
            flash(_("Expense updated successfully"), "success")
            log_event("expense_updated", user_id=current_user.id, expense_id=expense.id)
            track_event(current_user.id, "expense.updated", {"expense_id": expense.id})
            return redirect(url_for("expenses.view_expense", expense_id=expense.id))
        else:
            flash(_("Error updating expense"), "error")
            return redirect(url_for("expenses.edit_expense", expense_id=expense_id))

    except Exception as e:
        current_app.logger.error(f"Error updating expense: {e}")
        flash(_("Error updating expense"), "error")
        return redirect(url_for("expenses.edit_expense", expense_id=expense_id))


@expenses_bp.route("/expenses/<int:expense_id>/delete", methods=["POST"])
@login_required
def delete_expense(expense_id):
    """Delete an expense"""
    expense = Expense.query.get_or_404(expense_id)

    # Check permission
    if not current_user.is_admin and expense.user_id != current_user.id:
        flash(_("You do not have permission to delete this expense"), "error")
        return redirect(url_for("expenses.view_expense", expense_id=expense_id))

    # Cannot delete approved or invoiced expenses without admin privileges
    if not current_user.is_admin and (expense.status == "approved" or expense.invoiced):
        flash(_("Cannot delete approved or invoiced expenses"), "error")
        return redirect(url_for("expenses.view_expense", expense_id=expense_id))

    # Not even an admin deletes an expense an issued invoice bills
    from app.services.invoice_costs_service import InvoiceCostsService

    locked = InvoiceCostsService().edit_lock(expense, delete=True)
    if locked:
        flash(
            _(
                "This expense is on invoice %(number)s, which was issued: its amount, currency, date, project and "
                "billable flag cannot change, and it cannot be deleted or rejected. Cancel the invoice first.",
                number=locked.invoice_number,
            ),
            "error",
        )
        return redirect(url_for("expenses.view_expense", expense_id=expense_id))

    try:
        # Delete receipt file if exists
        if expense.receipt_path:
            try:
                upload_dir = get_receipt_upload_folder()
                filename = os.path.basename(expense.receipt_path)
                file_path = os.path.join(upload_dir, filename)
                safe_file_remove(file_path, current_app.logger)
            except Exception as e:
                current_app.logger.warning("Could not access upload directory to delete receipt file: %s", e)

        db.session.delete(expense)

        if safe_commit(db):
            flash(_("Expense deleted successfully"), "success")
            log_event("expense_deleted", user_id=current_user.id, expense_id=expense_id)
            track_event(current_user.id, "expense.deleted", {"expense_id": expense_id})
        else:
            flash(_("Error deleting expense"), "error")

    except Exception as e:
        current_app.logger.error(f"Error deleting expense: {e}")
        flash(_("Error deleting expense"), "error")

    return redirect(url_for("expenses.list_expenses"))


@expenses_bp.route("/expenses/bulk-delete", methods=["POST"])
@login_required
def bulk_delete_expenses():
    """Delete multiple expenses at once"""
    expense_ids = request.form.getlist("expense_ids[]")

    if not expense_ids:
        flash(_("No expenses selected for deletion"), "warning")
        return redirect(url_for("expenses.list_expenses"))

    deleted_count = 0
    skipped_count = 0
    errors = []

    for expense_id_str in expense_ids:
        try:
            expense_id = int(expense_id_str)
            expense = Expense.query.get(expense_id)

            if not expense:
                continue

            # Check permissions
            if not current_user.is_admin and expense.user_id != current_user.id:
                skipped_count += 1
                errors.append(f"'{expense.title or expense_id_str}': No permission")
                continue

            # Cannot delete approved or invoiced expenses without admin privileges
            if not current_user.is_admin and (expense.status == "approved" or expense.invoiced):
                skipped_count += 1
                errors.append(f"'{expense.title or expense_id_str}': Approved or invoiced")
                continue

            # Not even an admin deletes an expense an issued invoice bills
            from app.services.invoice_costs_service import InvoiceCostsService

            if InvoiceCostsService().edit_lock(expense, delete=True):
                skipped_count += 1
                errors.append(f"'{expense.title or expense_id_str}': On an issued invoice")
                continue

            # Delete receipt file if exists
            if expense.receipt_path:
                try:
                    upload_dir = get_receipt_upload_folder()
                    filename = os.path.basename(expense.receipt_path)
                    file_path = os.path.join(upload_dir, filename)
                    safe_file_remove(file_path, current_app.logger)
                except Exception as e:
                    current_app.logger.warning("Could not access upload directory to delete receipt file: %s", e)

            expense_title = expense.title or str(expense_id)
            db.session.delete(expense)
            deleted_count += 1

        except Exception as e:
            skipped_count += 1
            errors.append(f"ID {expense_id_str}: {str(e)}")

    # Commit all deletions
    if deleted_count > 0:
        if not safe_commit(db):
            flash(_("Could not delete expenses due to a database error. Please check server logs."), "error")
            return redirect(url_for("expenses.list_expenses"))

    # Show appropriate messages
    if deleted_count > 0:
        flash(_("Successfully deleted %(count)d expense(s)", count=deleted_count), "success")

    if skipped_count > 0:
        flash(
            _("Skipped %(count)d expense(s): %(errors)s", count=skipped_count, errors="; ".join(errors[:3])), "warning"
        )

    return redirect(url_for("expenses.list_expenses"))


@expenses_bp.route("/expenses/approvals")
@login_required
@module_enabled("expenses")
def expense_approvals():
    if not _can_approve_expenses(current_user):
        flash(_("Only administrators can review expense approvals"), "error")
        return redirect(url_for("expenses.list_expenses"))

    user_id = request.args.get("user_id", type=int)
    category = request.args.get("category", "").strip()
    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")
    query = Expense.query.filter_by(status="pending")
    if user_id:
        query = query.filter_by(user_id=user_id)
    if category:
        query = query.filter_by(category=category)
    if start_date:
        try:
            query = query.filter(Expense.expense_date >= datetime.strptime(start_date, "%Y-%m-%d").date())
        except ValueError:
            start_date = None
    if end_date:
        try:
            query = query.filter(Expense.expense_date <= datetime.strptime(end_date, "%Y-%m-%d").date())
        except ValueError:
            end_date = None
    expenses = query.order_by(Expense.expense_date.desc()).all()
    users = User.query.filter_by(is_active=True).order_by(User.username).all()
    return render_template(
        "expenses/approvals.html",
        expenses=expenses,
        users=users,
        categories=Expense.get_expense_categories(),
        selected_user=user_id,
        selected_category=category,
        start_date=start_date,
        end_date=end_date,
    )


@expenses_bp.route("/expenses/bulk-approve", methods=["POST"])
@login_required
@module_enabled("expenses")
def bulk_approve_expenses():
    if not _can_approve_expenses(current_user):
        flash(_("Only administrators can approve expenses"), "error")
        return redirect(url_for("expenses.list_expenses"))
    expense_ids = request.form.getlist("expense_ids[]")
    updated = 0
    for expense_id_str in expense_ids:
        try:
            expense = Expense.query.get(int(expense_id_str))
        except (TypeError, ValueError):
            continue
        if expense and expense.status == "pending":
            expense.approve(current_user.id)
            updated += 1
    if updated and not safe_commit(db):
        flash(_("Could not approve expenses"), "error")
        return redirect(url_for("expenses.expense_approvals"))
    flash(_("%(count)d expense(s) approved", count=updated), "success")
    return redirect(url_for("expenses.expense_approvals"))


@expenses_bp.route("/expenses/bulk-status", methods=["POST"])
@login_required
def bulk_update_status():
    """Update status for multiple expenses at once"""
    expense_ids = request.form.getlist("expense_ids[]")
    new_status = request.form.get("status", "").strip()

    if not expense_ids:
        flash(_("No expenses selected"), "warning")
        return redirect(url_for("expenses.list_expenses"))

    # Validate status
    valid_statuses = ["pending", "approved", "rejected", "reimbursed"]
    if not new_status or new_status not in valid_statuses:
        flash(_("Invalid status value"), "error")
        return redirect(url_for("expenses.list_expenses"))

    # Same rule as the single-item approve / reject / reimburse routes: owning a record
    # does not include deciding on it.
    if not _can_approve_expenses(current_user):
        flash(_("Only administrators can change the status of expenses"), "error")
        return redirect(url_for("expenses.list_expenses"))

    updated_count = 0
    skipped_count = 0
    update_errors = []

    for expense_id_str in expense_ids:
        try:
            expense_id = int(expense_id_str)
            expense = Expense.query.get(expense_id)

            if not expense:
                continue

            # An expense an issued invoice bills is not rejected: it would stay on the invoice
            from app.services.invoice_costs_service import InvoiceCostsService

            if new_status == "rejected" and InvoiceCostsService().edit_lock(expense, delete=True):
                skipped_count += 1
                update_errors.append(f"'{expense.title or expense_id_str}': On an issued invoice")
                continue

            expense.status = new_status
            updated_count += 1

        except Exception as e:
            skipped_count += 1
            current_app.logger.warning("Bulk update failed for expense id %s: %s", expense_id_str, e)
            update_errors.append(f"ID {expense_id_str}: {str(e)}")

    if updated_count > 0:
        if not safe_commit(db):
            flash(_("Could not update expenses due to a database error"), "error")
            return redirect(url_for("expenses.list_expenses"))

        flash(
            _("Successfully updated %(count)d expense(s) to %(status)s", count=updated_count, status=new_status),
            "success",
        )

    if skipped_count > 0:
        if update_errors:
            summary = "; ".join(update_errors[:3])
            if len(update_errors) > 3:
                summary += " (" + str(len(update_errors) - 3) + " more)"
            flash(_("Skipped %(count)d expense(s): %(summary)s", count=skipped_count, summary=summary), "warning")
        else:
            flash(_("Skipped %(count)d expense(s) (no permission)", count=skipped_count), "warning")

    return redirect(url_for("expenses.list_expenses"))


@expenses_bp.route("/expenses/<int:expense_id>/approve", methods=["POST"])
@login_required
def approve_expense(expense_id):
    """Approve an expense"""
    if not _can_approve_expenses(current_user):
        flash(_("Only administrators can approve expenses"), "error")
        return redirect(url_for("expenses.view_expense", expense_id=expense_id))

    expense = Expense.query.get_or_404(expense_id)

    if expense.status != "pending":
        flash(_("Only pending expenses can be approved"), "error")
        return redirect(url_for("expenses.view_expense", expense_id=expense_id))

    try:
        notes = request.form.get("approval_notes", "").strip()
        expense.approve(current_user.id, notes)

        if safe_commit(db):
            flash(_("Expense approved successfully"), "success")
            log_event("expense_approved", user_id=current_user.id, expense_id=expense_id)
            track_event(current_user.id, "expense.approved", {"expense_id": expense_id})
            try:
                from app.utils.integration_sync_hooks import trigger_expense_sync

                trigger_expense_sync(expense)
            except Exception as sync_error:
                current_app.logger.warning(
                    "Expense approved but integration sync failed for expense %s: %s",
                    expense_id,
                    sync_error,
                    exc_info=True,
                )
        else:
            flash(_("Error approving expense"), "error")

    except Exception as e:
        current_app.logger.error(f"Error approving expense: {e}")
        flash(_("Error approving expense"), "error")

    return _expense_next_redirect(expense_id)


@expenses_bp.route("/expenses/<int:expense_id>/reject", methods=["POST"])
@login_required
def reject_expense(expense_id):
    """Reject an expense"""
    if not _can_approve_expenses(current_user):
        flash(_("Only administrators can reject expenses"), "error")
        return redirect(url_for("expenses.view_expense", expense_id=expense_id))

    expense = Expense.query.get_or_404(expense_id)

    if expense.status != "pending":
        flash(_("Only pending expenses can be rejected"), "error")
        return redirect(url_for("expenses.view_expense", expense_id=expense_id))

    # An expense an issued invoice bills is not rejected: it would stay on the invoice
    from app.services.invoice_costs_service import InvoiceCostsService

    locked = InvoiceCostsService().edit_lock(expense, delete=True)
    if locked:
        flash(
            _(
                "This expense is on invoice %(number)s, which was issued: its amount, currency, date, project and "
                "billable flag cannot change, and it cannot be deleted or rejected. Cancel the invoice first.",
                number=locked.invoice_number,
            ),
            "error",
        )
        return redirect(url_for("expenses.view_expense", expense_id=expense_id))

    try:
        reason = request.form.get("rejection_reason", "").strip()
        if not reason:
            flash(_("Rejection reason is required"), "error")
            return redirect(url_for("expenses.view_expense", expense_id=expense_id))

        expense.reject(current_user.id, reason)

        if safe_commit(db):
            flash(_("Expense rejected"), "success")
            log_event("expense_rejected", user_id=current_user.id, expense_id=expense_id)
            track_event(current_user.id, "expense.rejected", {"expense_id": expense_id})
        else:
            flash(_("Error rejecting expense"), "error")

    except Exception as e:
        current_app.logger.error(f"Error rejecting expense: {e}")
        flash(_("Error rejecting expense"), "error")

    return _expense_next_redirect(expense_id)


@expenses_bp.route("/expenses/<int:expense_id>/reimburse", methods=["POST"])
@login_required
def mark_reimbursed(expense_id):
    """Mark an expense as reimbursed"""
    if not current_user.is_admin:
        flash(_("Only administrators can mark expenses as reimbursed"), "error")
        return redirect(url_for("expenses.view_expense", expense_id=expense_id))

    expense = Expense.query.get_or_404(expense_id)

    if expense.status != "approved":
        flash(_("Only approved expenses can be marked as reimbursed"), "error")
        return redirect(url_for("expenses.view_expense", expense_id=expense_id))

    if not expense.reimbursable:
        flash(_("This expense is not marked as reimbursable"), "error")
        return redirect(url_for("expenses.view_expense", expense_id=expense_id))

    try:
        expense.mark_as_reimbursed()

        if safe_commit(db):
            flash(_("Expense marked as reimbursed"), "success")
            log_event("expense_reimbursed", user_id=current_user.id, expense_id=expense_id)
            track_event(current_user.id, "expense.reimbursed", {"expense_id": expense_id})
        else:
            flash(_("Error marking expense as reimbursed"), "error")

    except Exception as e:
        current_app.logger.error(f"Error marking expense as reimbursed: {e}")
        flash(_("Error marking expense as reimbursed"), "error")

    return redirect(url_for("expenses.view_expense", expense_id=expense_id))


@expenses_bp.route("/expenses/export")
@login_required
def export_expenses():
    """Export expenses to CSV"""
    # Get filter parameters (same as list_expenses)
    status = request.args.get("status", "").strip()
    category = request.args.get("category", "").strip()
    project_id = request.args.get("project_id", type=int)
    client_id = request.args.get("client_id", type=int)
    user_id = request.args.get("user_id", type=int)
    start_date = request.args.get("start_date", "").strip()
    end_date = request.args.get("end_date", "").strip()

    # Build query
    query = Expense.query

    # Non-admin users can only export their own expenses
    if not current_user.is_admin:
        query = query.filter(Expense.user_id == current_user.id)

    # Apply filters
    if status:
        query = query.filter(Expense.status == status)
    if category:
        query = query.filter(Expense.category == category)
    if project_id:
        query = query.filter(Expense.project_id == project_id)
    if client_id:
        query = query.filter(Expense.client_id == client_id)
    if user_id and current_user.is_admin:
        query = query.filter(Expense.user_id == user_id)
    if start_date:
        try:
            start = datetime.strptime(start_date, "%Y-%m-%d").date()
            query = query.filter(Expense.expense_date >= start)
        except ValueError:
            current_app.logger.debug("Invalid expense date filter ignored", exc_info=True)
    if end_date:
        try:
            end = datetime.strptime(end_date, "%Y-%m-%d").date()
            query = query.filter(Expense.expense_date <= end)
        except ValueError:
            current_app.logger.debug("Invalid expense date filter ignored", exc_info=True)

    expenses = query.order_by(Expense.expense_date.desc()).all()

    # Create CSV
    output = io.StringIO()
    writer = csv_writer(output)

    # Write header
    writer.writerow(
        [
            "Date",
            "Title",
            "Category",
            "Amount",
            "Tax",
            "Total",
            "Currency",
            "Status",
            "Vendor",
            "Payment Method",
            "Project",
            "Client",
            "User",
            "Billable",
            "Reimbursable",
            "Invoiced",
            "Receipt Number",
            "Notes",
        ]
    )

    # Write data
    for expense in expenses:
        writer.writerow(
            [
                expense.expense_date.isoformat() if expense.expense_date else "",
                expense.title,
                expense.category,
                float(expense.amount),
                float(expense.tax_amount) if expense.tax_amount else 0,
                float(expense.total_amount),
                expense.currency_code,
                expense.status,
                expense.vendor or "",
                expense.payment_method or "",
                expense.project.name if expense.project else "",
                expense.client.name if expense.client else "",
                expense.user.username if expense.user else "",
                "Yes" if expense.billable else "No",
                "Yes" if expense.reimbursable else "No",
                "Yes" if expense.invoiced else "No",
                expense.receipt_number or "",
                expense.notes or "",
            ]
        )

    # Prepare response
    output.seek(0)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"expenses_{timestamp}.csv"

    # Track export
    log_event("expenses_exported", user_id=current_user.id, count=len(expenses))
    track_event(current_user.id, "expenses.exported", {"count": len(expenses)})

    return send_file(
        io.BytesIO(output.getvalue().encode("utf-8")), mimetype="text/csv", as_attachment=True, download_name=filename
    )


@expenses_bp.route("/expenses/dashboard")
@login_required
def dashboard():
    """Expense dashboard with analytics"""
    # Track page view
    from app import track_page_view

    track_page_view("expenses_dashboard")

    # Date range - default to current month
    today = date.today()
    start_date = date(today.year, today.month, 1)
    end_date = today

    # Get date range from query params if provided
    start_date_str = request.args.get("start_date", "").strip()
    end_date_str = request.args.get("end_date", "").strip()

    if start_date_str:
        try:
            start_date = datetime.strptime(start_date_str, "%Y-%m-%d").date()
        except ValueError:
            current_app.logger.debug("Invalid expense date filter ignored", exc_info=True)

    if end_date_str:
        try:
            end_date = datetime.strptime(end_date_str, "%Y-%m-%d").date()
        except ValueError:
            current_app.logger.debug("Invalid expense date filter ignored", exc_info=True)

    # Build base query
    if current_user.is_admin:
        query = Expense.query
    else:
        query = Expense.query.filter_by(user_id=current_user.id)

    # Apply date filter
    query = query.filter(Expense.expense_date >= start_date, Expense.expense_date <= end_date)

    # Get statistics
    total_expenses = query.count()

    # Total amount
    total_amount_query = db.session.query(db.func.sum(Expense.amount + db.func.coalesce(Expense.tax_amount, 0))).filter(
        Expense.expense_date >= start_date, Expense.expense_date <= end_date
    )

    if not current_user.is_admin:
        total_amount_query = total_amount_query.filter(Expense.user_id == current_user.id)

    total_amount = total_amount_query.scalar() or 0

    # By status
    pending_count = query.filter_by(status="pending").count()
    approved_count = query.filter_by(status="approved").count()
    rejected_count = query.filter_by(status="rejected").count()
    reimbursed_count = query.filter_by(status="reimbursed").count()

    # Pending reimbursement
    pending_reimbursement = query.filter(
        Expense.status == "approved", Expense.reimbursable == True, Expense.reimbursed == False
    ).count()

    # By category
    category_stats = Expense.get_expenses_by_category(
        user_id=None if current_user.is_admin else current_user.id, start_date=start_date, end_date=end_date
    )

    # Recent expenses
    recent_expenses = query.order_by(Expense.expense_date.desc()).limit(10).all()

    return render_template(
        "expenses/dashboard.html",
        total_expenses=total_expenses,
        total_amount=float(total_amount),
        pending_count=pending_count,
        approved_count=approved_count,
        rejected_count=rejected_count,
        reimbursed_count=reimbursed_count,
        pending_reimbursement=pending_reimbursement,
        category_stats=category_stats,
        recent_expenses=recent_expenses,
        start_date=start_date.isoformat(),
        end_date=end_date.isoformat(),
    )


# API endpoints
@expenses_bp.route("/api/expenses", methods=["GET"])
@login_required
def api_list_expenses():
    """API endpoint to list expenses"""
    # Similar filters as list_expenses
    status = request.args.get("status", "").strip()
    category = request.args.get("category", "").strip()
    project_id = request.args.get("project_id", type=int)
    start_date = request.args.get("start_date", "").strip()
    end_date = request.args.get("end_date", "").strip()

    # Build query
    query = Expense.query

    if not current_user.is_admin:
        query = query.filter_by(user_id=current_user.id)

    if status:
        query = query.filter(Expense.status == status)
    if category:
        query = query.filter(Expense.category == category)
    if project_id:
        query = query.filter(Expense.project_id == project_id)
    if start_date:
        try:
            start = datetime.strptime(start_date, "%Y-%m-%d").date()
            query = query.filter(Expense.expense_date >= start)
        except ValueError:
            current_app.logger.debug("Invalid expense date filter ignored", exc_info=True)
    if end_date:
        try:
            end = datetime.strptime(end_date, "%Y-%m-%d").date()
            query = query.filter(Expense.expense_date <= end)
        except ValueError:
            current_app.logger.debug("Invalid expense date filter ignored", exc_info=True)

    expenses = query.order_by(Expense.expense_date.desc()).all()

    return jsonify({"expenses": [expense.to_dict() for expense in expenses], "count": len(expenses)})


@expenses_bp.route("/api/expenses/<int:expense_id>", methods=["GET"])
@login_required
def api_get_expense(expense_id):
    """API endpoint to get a single expense"""
    expense = Expense.query.get_or_404(expense_id)

    # Check permission
    if not current_user.is_admin and expense.user_id != current_user.id:
        return jsonify({"error": "Permission denied"}), 403

    return jsonify(expense.to_dict())


@expenses_bp.route("/api/expenses/scan-receipt", methods=["POST"])
@login_required
def api_scan_receipt():
    """API endpoint to scan a receipt image using OCR"""
    if not is_ocr_available():
        return jsonify({"error": "OCR not available", "message": "Please install Tesseract OCR and pytesseract"}), 503

    # Check if file is in request
    if "receipt_file" not in request.files:
        return jsonify({"error": "No file provided"}), 400

    file = request.files["receipt_file"]

    if not file or not file.filename:
        return jsonify({"error": "No file selected"}), 400

    if not allowed_file(file.filename):
        return jsonify({"error": "Invalid file type"}), 400

    try:
        # Save file temporarily
        filename = secure_filename(file.filename)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"temp_{timestamp}_{filename}"

        # Use temp directory under the upload folder
        base_upload_dir = current_app.config.get("UPLOAD_FOLDER", "/data/uploads")
        temp_dir = os.path.join(base_upload_dir, "temp")
        os.makedirs(temp_dir, exist_ok=True)

        temp_path = os.path.join(temp_dir, filename)
        file.save(temp_path)

        # Scan receipt
        ocr_lang = request.form.get("lang", "eng")
        receipt_data = scan_receipt(temp_path, lang=ocr_lang)

        # Get suggested expense data
        suggestions = get_suggested_expense_data(receipt_data)

        # Clean up temp file
        safe_file_remove(temp_path, current_app.logger)

        # Log event
        log_event("receipt_scanned", user_id=current_user.id)
        track_event(
            current_user.id,
            "receipt.scanned",
            {
                "has_amount": bool(receipt_data.get("total")),
                "has_vendor": bool(receipt_data.get("vendor")),
                "has_date": bool(receipt_data.get("date")),
            },
        )

        return jsonify({"success": True, "receipt_data": receipt_data, "suggestions": suggestions})

    except Exception as e:
        current_app.logger.error(f"Error scanning receipt: {e}")
        return jsonify({"error": "Failed to scan receipt", "message": DEFAULT_CLIENT_ERROR}), 500


@expenses_bp.route("/expenses/scan-receipt", methods=["GET", "POST"])
@login_required
def scan_receipt_page():
    """Page for scanning receipts with OCR"""
    if request.method == "GET":
        return render_template("expenses/scan_receipt.html", ocr_available=is_ocr_available())

    # POST - handle receipt scanning
    if not is_ocr_available():
        flash(_("OCR is not available. Please contact your administrator."), "error")
        return redirect(url_for("expenses.scan_receipt_page"))

    if "receipt_file" not in request.files:
        flash(_("No file provided"), "error")
        return redirect(url_for("expenses.scan_receipt_page"))

    file = request.files["receipt_file"]

    if not file or not file.filename:
        flash(_("No file selected"), "error")
        return redirect(url_for("expenses.scan_receipt_page"))

    if not allowed_file(file.filename):
        flash(_("Invalid file type. Allowed types: png, jpg, jpeg, gif, pdf"), "error")
        return redirect(url_for("expenses.scan_receipt_page"))

    try:
        # Save file temporarily
        filename = secure_filename(file.filename)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        temp_filename = f"temp_{timestamp}_{filename}"

        # Use temp directory under the upload folder
        base_upload_dir = current_app.config.get("UPLOAD_FOLDER", "/data/uploads")
        temp_dir = os.path.join(base_upload_dir, "temp")
        os.makedirs(temp_dir, exist_ok=True)

        temp_path = os.path.join(temp_dir, temp_filename)
        file.save(temp_path)

        # Scan receipt
        ocr_lang = request.form.get("lang", "eng")
        receipt_data = scan_receipt(temp_path, lang=ocr_lang)

        # Get suggested expense data
        suggestions = get_suggested_expense_data(receipt_data)

        # Save receipt permanently
        filename = f"{timestamp}_{filename}"
        # get_receipt_upload_folder() already creates the directory and handles errors
        upload_dir = get_receipt_upload_folder()
        permanent_path = os.path.join(upload_dir, filename)
        os.rename(temp_path, permanent_path)

        # Store relative path for database: "uploads/receipts/filename"
        receipt_path = os.path.join(UPLOAD_FOLDER, filename).replace("\\", "/")

        # Store OCR data in session for use in expense creation
        from flask import session

        session["scanned_receipt"] = {
            "receipt_path": receipt_path,
            "receipt_data": receipt_data,
            "suggestions": suggestions,
        }

        # Log event
        log_event("receipt_scanned", user_id=current_user.id)
        track_event(
            current_user.id,
            "receipt.scanned",
            {
                "has_amount": bool(receipt_data.get("total")),
                "has_vendor": bool(receipt_data.get("vendor")),
                "has_date": bool(receipt_data.get("date")),
            },
        )

        flash(_("Receipt scanned successfully! You can now create an expense with the extracted data."), "success")
        return redirect(url_for("expenses.create_expense_from_scan"))

    except Exception as e:
        current_app.logger.error(f"Error scanning receipt: {e}")
        flash(_("Error scanning receipt. Please try again or enter the expense manually."), "error")
        return redirect(url_for("expenses.scan_receipt_page"))


@expenses_bp.route("/expenses/create-from-scan", methods=["GET", "POST"])
@login_required
def create_expense_from_scan():
    """Create expense from scanned receipt data"""
    from flask import session

    scanned_data = session.get("scanned_receipt")

    if not scanned_data:
        flash(_("No scanned receipt data found. Please scan a receipt first."), "error")
        return redirect(url_for("expenses.scan_receipt_page"))

    if request.method == "GET":
        # Get data for form
        projects = project_options(current_user)
        clients = client_options(current_user)
        categories = Expense.get_expense_categories()
        payment_methods = Expense.get_payment_methods()

        return render_template(
            "expenses/create_from_scan.html",
            expense=None,
            projects=projects,
            clients=clients,
            categories=categories,
            payment_methods=payment_methods,
            suggestions=scanned_data.get("suggestions", {}),
            receipt_data=scanned_data.get("receipt_data", {}),
        )

    # POST - create the expense
    try:
        # Get form data (similar to create_expense)
        title = request.form.get("title", "").strip()
        description = request.form.get("description", "").strip()
        category = request.form.get("category", "").strip()
        amount = request.form.get("amount", "0").strip()
        currency_code = posted_currency(request.form)
        tax_amount = request.form.get("tax_amount", "0").strip()
        expense_date = request.form.get("expense_date", "").strip()

        # Validate required fields
        if not all([title, category, amount, expense_date]):
            flash(_("Please fill in all required fields"), "error")
            return redirect(url_for("expenses.create_expense_from_scan"))

        # Parse date
        try:
            expense_date_obj = datetime.strptime(expense_date, "%Y-%m-%d").date()
        except ValueError:
            flash(_("Invalid date format"), "error")
            return redirect(url_for("expenses.create_expense_from_scan"))

        # Parse amounts
        try:
            amount_decimal = Decimal(amount)
            tax_amount_decimal = Decimal(tax_amount) if tax_amount else Decimal("0")
        except (ValueError, Decimal.InvalidOperation):
            flash(_("Invalid amount format"), "error")
            return redirect(url_for("expenses.create_expense_from_scan"))

        # Create expense with OCR data
        from app.utils.client_lock import enforce_locked_client_id
        from app.utils.time_entry_access import deny_if_cannot_assign_time_entry

        project_id = request.form.get("project_id", type=int)
        client_id = enforce_locked_client_id(request.form.get("client_id", type=int))
        if deny_if_cannot_assign_time_entry(
            current_user.id, project_id=project_id, client_id=client_id, is_admin=current_user.is_admin
        ):
            flash(_("You do not have access to the selected project or client."), "error")
            return redirect(url_for("expenses.create_expense_from_scan"))

        expense = Expense(
            user_id=current_user.id,
            title=title,
            category=category,
            amount=amount_decimal,
            expense_date=expense_date_obj,
            description=description,
            currency_code=currency_code,
            tax_amount=tax_amount_decimal,
            project_id=project_id,
            client_id=client_id,
            payment_method=request.form.get("payment_method", "").strip(),
            vendor=request.form.get("vendor", "").strip(),
            receipt_number=request.form.get("receipt_number", "").strip(),
            receipt_path=scanned_data.get("receipt_path"),
            notes=request.form.get("notes", "").strip(),
            tags=request.form.get("tags", "").strip(),
            billable=request.form.get("billable") == "on",
            reimbursable=request.form.get("reimbursable") == "on",
        )

        # Store OCR data as JSON
        if scanned_data.get("receipt_data"):
            # expense.ocr_data = json.dumps(scanned_data['receipt_data'])  # Uncomment after migration
            pass

        db.session.add(expense)

        if safe_commit(db):
            # Clear scanned data from session
            session.pop("scanned_receipt", None)

            flash(_("Expense created successfully from scanned receipt"), "success")
            log_event("expense_created_from_scan", user_id=current_user.id, expense_id=expense.id)
            _notify_expense_approvers(expense)
            track_event(
                current_user.id,
                "expense.created_from_scan",
                {"expense_id": expense.id, "category": category, "amount": float(amount_decimal)},
            )
            return redirect(url_for("expenses.view_expense", expense_id=expense.id))
        else:
            flash(_("Error creating expense"), "error")
            return redirect(url_for("expenses.create_expense_from_scan"))

    except Exception as e:
        current_app.logger.error(f"Error creating expense from scan: {e}")
        flash(_("Error creating expense"), "error")
        return redirect(url_for("expenses.create_expense_from_scan"))
