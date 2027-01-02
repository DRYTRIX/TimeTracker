"""Routes for deal/sales pipeline management"""

from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from flask_babel import gettext as _
from flask_login import current_user, login_required
from sqlalchemy import and_, or_

from app import db
from app.models import Client, Contact, Deal, DealActivity, Lead, Project, Quote
from app.models.audit_log import AuditLog
from app.models.deal import local_now
from app.services.deal_forecast_service import summarize_open_deals
from app.services.deal_results_service import known_loss_reasons, summarize_closed_deals
from app.utils.db import safe_commit
from app.utils.invoice_currency import currency_form_context, posted_currency
from app.utils.module_helpers import module_enabled
from app.utils.scope_filter import client_options, deal_link_refused
from app.utils.timezone import parse_local_datetime_from_string


def _deal_owner_id(deal):
    """Return the owner_id of a deal."""
    return deal.owner_id


def _require_deal_access(deal):
    """Return None if the current user may access the deal, or a redirect."""
    if current_user.is_admin:
        return None
    if deal.owner_id == current_user.id:
        return None
    flash(_("You do not have permission to access this deal."), "error")
    return redirect(url_for("deals.list_deals"))


def _flash_refused_link(field):
    if field == "client_id":
        flash(_("You do not have access to this client."), "error")
    else:
        flash(_("You do not have access to a record linked to this deal."), "error")


def _resolve_owner_id(form_value):
    """Return the owner_id to use for a deal create/edit.

    Non-admins may not assign deals to other users.
    """
    if not form_value:
        return current_user.id
    try:
        requested = int(form_value)
    except (TypeError, ValueError):
        return current_user.id
    if not current_user.is_admin and requested != current_user.id:
        return current_user.id
    return requested


deals_bp = Blueprint("deals", __name__)

# Pipeline stages
PIPELINE_STAGES = ["prospecting", "qualification", "proposal", "negotiation", "closed_won", "closed_lost"]

LOSS_REASON_MAX_LENGTH = Deal.__table__.c.loss_reason.type.length


def _sync_status_with_stage(deal):
    """Close or reopen a deal to match the stage it was just moved to."""
    if deal.stage == "closed_won":
        deal.close_won()
    elif deal.stage == "closed_lost":
        deal.close_lost()
    elif deal.status in ("won", "lost"):
        deal.status = "open"
        deal.closed_at = None
        deal.actual_close_date = None


def _loss_reason_from_form():
    """Return the submitted loss reason or None; a text the column can't hold is cut, not refused."""
    return request.form.get("loss_reason", "").strip()[:LOSS_REASON_MAX_LENGTH] or None


def _update_loss_reason(deal):
    """Take over the reason from the deal form, which shows the field for lost deals only.

    Any other deal keeps what is stored, so reopening a deal does not erase why it was lost before.
    """
    if "loss_reason" in request.form and (deal.is_lost or deal.stage == "closed_lost"):
        deal.loss_reason = _loss_reason_from_form()


def _loss_reason_suggestions():
    """Reasons used before in the lost deals the current user may see, as on the results page."""
    query = Deal.query.filter(Deal.status == "lost", Deal.loss_reason.isnot(None))
    if not current_user.is_admin:
        query = query.filter_by(owner_id=current_user.id)
    return known_loss_reasons(query.order_by(Deal.id).all())


def _quote_options(include_id=None):
    """Sent quotes to link a deal to: all for admins, others their own, plus the one already linked."""
    offered = Quote.status == "sent"
    if not current_user.is_admin:
        offered = and_(offered, Quote.created_by == current_user.id)
    if include_id:
        offered = or_(offered, Quote.id == include_id)
    return Quote.query.filter(offered).order_by(Quote.created_at.desc()).all()


@deals_bp.route("/deals")
@login_required
@module_enabled("deals")
def list_deals():
    """List all deals with pipeline view"""
    status = request.args.get("status", "open")
    stage = request.args.get("stage", "")
    owner_id = request.args.get("owner", "")

    query = Deal.query
    if not current_user.is_admin:
        query = query.filter_by(owner_id=current_user.id)

    if status == "all":
        # Show every status including won and lost
        pass
    elif status == "open":
        query = query.filter_by(status="open")
    elif status == "won":
        query = query.filter_by(status="won")
    elif status == "lost":
        query = query.filter_by(status="lost")

    if stage:
        query = query.filter_by(stage=stage)

    if owner_id:
        try:
            query = query.filter_by(owner_id=int(owner_id))
        except (ValueError, TypeError):
            pass

    deals = query.order_by(Deal.expected_close_date, Deal.created_at.desc()).all()

    # Group deals by stage for pipeline view
    deals_by_stage = {}
    for stage_name in PIPELINE_STAGES:
        deals_by_stage[stage_name] = [d for d in deals if d.stage == stage_name]

    return render_template(
        "deals/list.html",
        deals=deals,
        deals_by_stage=deals_by_stage,
        pipeline_stages=PIPELINE_STAGES,
        status=status,
        stage=stage,
        owner_id=owner_id,
    )


@deals_bp.route("/deals/pipeline")
@login_required
@module_enabled("deals")
def pipeline_view():
    """Visual pipeline view of deals"""
    owner_id = request.args.get("owner", "")

    # Open deals plus recently closed (won/lost) so Closed Won/Lost columns are useful
    cutoff = local_now() - timedelta(days=30)
    if not current_user.is_admin:
        owner_id = str(current_user.id)
    cutoff_date = cutoff.date()
    query = Deal.query.filter(
        or_(
            Deal.status == "open",
            and_(
                Deal.status.in_(["won", "lost"]),
                or_(
                    Deal.closed_at >= cutoff,
                    and_(Deal.closed_at.is_(None), Deal.actual_close_date >= cutoff_date),
                ),
            ),
        )
    )

    if owner_id:
        try:
            query = query.filter_by(owner_id=int(owner_id))
        except (ValueError, TypeError):
            pass

    deals = query.all()

    # Group deals by stage
    deals_by_stage = {}
    for stage_name in PIPELINE_STAGES:
        deals_by_stage[stage_name] = [d for d in deals if d.stage == stage_name]

    return render_template(
        "deals/pipeline.html", deals_by_stage=deals_by_stage, pipeline_stages=PIPELINE_STAGES, owner_id=owner_id
    )


@deals_bp.route("/deals/<int:deal_id>/stage", methods=["POST"])
@login_required
@module_enabled("deals")
def update_deal_stage(deal_id):
    """Update deal stage (used by pipeline drag-and-drop)."""
    deal = Deal.query.get_or_404(deal_id)
    denied = _require_deal_access(deal)
    if denied:
        return jsonify({"ok": False, "error": "Access denied"}), 403
    data = request.get_json(silent=True) or {}
    new_stage = (data.get("stage") or request.form.get("stage") or "").strip()
    if new_stage not in PIPELINE_STAGES:
        return jsonify({"ok": False, "error": "Invalid stage"}), 400
    old_stage = deal.stage
    if old_stage == new_stage:
        return jsonify({"ok": True, "deal": deal.to_dict()})
    deal.stage = new_stage
    _sync_status_with_stage(deal)
    stage_snapshot = deal.stage
    status_snapshot = deal.status
    closed_at_snapshot = deal.closed_at
    actual_close_snapshot = deal.actual_close_date
    db.session.add(
        DealActivity(
            deal_id=deal.id,
            type="stage_change",
            created_by=current_user.id,
            subject=f"Stage changed from {old_stage} to {new_stage}",
            description=f"{old_stage} → {new_stage}",
            status="completed",
        )
    )
    deal.stage = stage_snapshot
    deal.status = status_snapshot
    deal.closed_at = closed_at_snapshot
    deal.actual_close_date = actual_close_snapshot
    if not safe_commit():
        db.session.rollback()
        return jsonify({"ok": False, "error": "Could not save"}), 500
    return jsonify({"ok": True, "deal": deal.to_dict()})


@deals_bp.route("/deals/forecast")
@login_required
@module_enabled("deals")
def deals_forecast():
    """Deal pipeline forecasting report."""
    query = Deal.query.filter_by(status="open")
    if not current_user.is_admin:
        query = query.filter_by(owner_id=current_user.id)
    deals = query.all()
    open_stages = [s for s in PIPELINE_STAGES if not s.startswith("closed_")]
    forecast = summarize_open_deals(deals, open_stages)
    return render_template(
        "deals/forecast.html",
        by_stage=forecast["by_stage"],
        by_currency=forecast["by_currency"],
        pipeline_stages=open_stages,
        open_count=len(deals),
    )


def _results_period():
    """Return the first and last day asked for; the last 30 days by default, as in the reports."""
    # Deal dates are stored in the app timezone, so "today" is taken from there too.
    today = local_now().date()
    start_date = request.args.get("start_date")
    end_date = request.args.get("end_date")
    try:
        end = datetime.strptime(end_date, "%Y-%m-%d").date() if end_date else today
        start = datetime.strptime(start_date, "%Y-%m-%d").date() if start_date else end - timedelta(days=30)
    except (ValueError, OverflowError):
        flash(_("Invalid date format"), "error")
        return today - timedelta(days=30), today
    return start, end


@deals_bp.route("/deals/results")
@login_required
@module_enabled("deals")
def deals_results():
    """Win rate, days to close and loss reasons of the deals closed in a period."""
    start, end = _results_period()
    query = Deal.query.filter(Deal.status.in_(["won", "lost"]))
    if not current_user.is_admin:
        query = query.filter_by(owner_id=current_user.id)
    results = summarize_closed_deals(query.order_by(Deal.id).all(), start, end)
    return render_template("deals/results.html", results=results, start_date=start, end_date=end)


@deals_bp.route("/deals/create", methods=["GET", "POST"])
@login_required
@module_enabled("deals")
def create_deal():
    """Create a new deal"""
    if request.method == "POST":
        try:
            # Parse value
            value_str = request.form.get("value", "").strip()
            value = None
            if value_str:
                try:
                    value = Decimal(value_str)
                except (InvalidOperation, ValueError):
                    flash(_("Invalid deal value"), "error")
                    return redirect(url_for("deals.create_deal"))

            # Parse expected close date
            close_date_str = request.form.get("expected_close_date", "").strip()
            expected_close_date = None
            if close_date_str:
                try:
                    expected_close_date = datetime.strptime(close_date_str, "%Y-%m-%d").date()
                except ValueError:
                    pass

            deal_client_id = int(request.form.get("client_id")) if request.form.get("client_id") else None
            refused = deal_link_refused(current_user, request.form)
            if refused:
                _flash_refused_link(refused)
                return redirect(url_for("deals.create_deal"))

            deal = Deal(
                name=request.form.get("name", "").strip(),
                created_by=current_user.id,
                client_id=deal_client_id,
                contact_id=int(request.form.get("contact_id")) if request.form.get("contact_id") else None,
                lead_id=int(request.form.get("lead_id")) if request.form.get("lead_id") else None,
                description=request.form.get("description", "").strip() or None,
                stage=request.form.get("stage", "prospecting").strip(),
                value=value,
                currency_code=posted_currency(request.form),
                probability=int(request.form.get("probability", 50)),
                expected_close_date=expected_close_date,
                related_quote_id=(
                    int(request.form.get("related_quote_id")) if request.form.get("related_quote_id") else None
                ),
                related_project_id=(
                    int(request.form.get("related_project_id")) if request.form.get("related_project_id") else None
                ),
                notes=request.form.get("notes", "").strip() or None,
                owner_id=_resolve_owner_id(request.form.get("owner_id")),
            )
            _sync_status_with_stage(deal)
            _update_loss_reason(deal)

            db.session.add(deal)

            if safe_commit():
                flash(_("Deal created successfully"), "success")
                return redirect(url_for("deals.view_deal", deal_id=deal.id))
        except Exception as e:
            db.session.rollback()
            flash(_("Error creating deal: %(error)s", error=str(e)), "error")

    # Get data for form
    clients = client_options(current_user)
    quotes = _quote_options()
    leads_query = Lead.query.filter(~Lead.status.in_(["converted", "lost"]))
    if not current_user.is_admin:
        leads_query = leads_query.filter(Lead.owner_id == current_user.id)
    leads = leads_query.order_by(Lead.created_at.desc()).all()

    return render_template(
        "deals/form.html",
        deal=None,
        clients=clients,
        quotes=quotes,
        leads=leads,
        pipeline_stages=PIPELINE_STAGES,
        loss_reasons=_loss_reason_suggestions(),
        loss_reason_max_length=LOSS_REASON_MAX_LENGTH,
        **currency_form_context(),
    )


@deals_bp.route("/deals/<int:deal_id>")
@login_required
@module_enabled("deals")
def view_deal(deal_id):
    """View a deal"""
    deal = Deal.query.get_or_404(deal_id)
    denied = _require_deal_access(deal)
    if denied:
        return denied
    activities = (
        DealActivity.query.filter_by(deal_id=deal_id).order_by(DealActivity.activity_date.desc()).limit(50).all()
    )
    audit_logs = (
        AuditLog.query.filter_by(entity_type="Deal", entity_id=deal_id)
        .order_by(AuditLog.created_at.desc())
        .limit(25)
        .all()
    )
    email_threads = []
    try:
        from app.services.email_sync_service import EmailSyncService, can_view_synced_emails

        if can_view_synced_emails(current_user):
            email_threads = EmailSyncService().threads_for_deal(deal_id)
    except Exception:
        pass
    return render_template(
        "deals/view.html", deal=deal, activities=activities, audit_logs=audit_logs, email_threads=email_threads
    )


@deals_bp.route("/deals/<int:deal_id>/edit", methods=["GET", "POST"])
@login_required
@module_enabled("deals")
def edit_deal(deal_id):
    """Edit a deal"""
    deal = Deal.query.get_or_404(deal_id)
    denied = _require_deal_access(deal)
    if denied:
        return denied

    if request.method == "POST":
        try:
            refused = deal_link_refused(current_user, request.form, deal)
            if refused:
                _flash_refused_link(refused)
                return redirect(url_for("deals.edit_deal", deal_id=deal_id))

            # Parse value
            value_str = request.form.get("value", "").strip()
            value = None
            if value_str:
                try:
                    value = Decimal(value_str)
                except (InvalidOperation, ValueError):
                    flash(_("Invalid deal value"), "error")
                    return redirect(url_for("deals.edit_deal", deal_id=deal_id))

            # Parse expected close date
            close_date_str = request.form.get("expected_close_date", "").strip()
            expected_close_date = None
            if close_date_str:
                try:
                    expected_close_date = datetime.strptime(close_date_str, "%Y-%m-%d").date()
                except ValueError:
                    pass

            deal.name = request.form.get("name", "").strip()
            next_client_id = int(request.form.get("client_id")) if request.form.get("client_id") else None
            deal.client_id = next_client_id
            deal.contact_id = int(request.form.get("contact_id")) if request.form.get("contact_id") else None
            deal.description = request.form.get("description", "").strip() or None
            new_stage = request.form.get("stage", "prospecting").strip()
            if new_stage != deal.stage:
                deal.stage = new_stage
                _sync_status_with_stage(deal)
            _update_loss_reason(deal)
            deal.value = value
            deal.currency_code = posted_currency(request.form, deal)
            deal.probability = int(request.form.get("probability", 50))
            deal.expected_close_date = expected_close_date
            # The form has no project or owner field, and no quote field when there is no quote to choose
            if "related_quote_id" in request.form:
                deal.related_quote_id = (
                    int(request.form.get("related_quote_id")) if request.form.get("related_quote_id") else None
                )
            if "related_project_id" in request.form:
                deal.related_project_id = (
                    int(request.form.get("related_project_id")) if request.form.get("related_project_id") else None
                )
            deal.notes = request.form.get("notes", "").strip() or None
            if "owner_id" in request.form:
                deal.owner_id = _resolve_owner_id(request.form.get("owner_id"))
            deal.updated_at = datetime.utcnow()

            if safe_commit():
                flash(_("Deal updated successfully"), "success")
                return redirect(url_for("deals.view_deal", deal_id=deal_id))
        except Exception as e:
            db.session.rollback()
            flash(_("Error updating deal: %(error)s", error=str(e)), "error")

    # Get data for form, with the deal's own client, contact and quote even when they are no longer offered
    clients = client_options(current_user, include_id=deal.client_id)
    contacts = Contact.query.filter(
        or_(and_(Contact.client_id == deal.client_id, Contact.is_active.is_(True)), Contact.id == deal.contact_id)
    ).all()
    quotes = _quote_options(include_id=deal.related_quote_id)

    return render_template(
        "deals/form.html",
        deal=deal,
        clients=clients,
        contacts=contacts,
        quotes=quotes,
        pipeline_stages=PIPELINE_STAGES,
        loss_reasons=_loss_reason_suggestions(),
        loss_reason_max_length=LOSS_REASON_MAX_LENGTH,
        **currency_form_context(deal),
    )


@deals_bp.route("/deals/<int:deal_id>/close-won", methods=["POST"])
@login_required
@module_enabled("deals")
def close_won(deal_id):
    """Close deal as won"""
    deal = Deal.query.get_or_404(deal_id)
    denied = _require_deal_access(deal)
    if denied:
        return denied

    try:
        close_date_str = request.form.get("close_date", "").strip()
        close_date = None
        if close_date_str:
            try:
                close_date = datetime.strptime(close_date_str, "%Y-%m-%d").date()
            except ValueError:
                pass

        deal.close_won(close_date)

        if safe_commit():
            flash(_("Deal closed as won"), "success")
    except Exception as e:
        db.session.rollback()
        flash(_("Error closing deal: %(error)s", error=str(e)), "error")

    return redirect(url_for("deals.view_deal", deal_id=deal_id))


@deals_bp.route("/deals/<int:deal_id>/close-lost", methods=["POST"])
@login_required
@module_enabled("deals")
def close_lost(deal_id):
    """Close deal as lost"""
    deal = Deal.query.get_or_404(deal_id)
    denied = _require_deal_access(deal)
    if denied:
        return denied

    try:
        reason = _loss_reason_from_form()

        close_date_str = request.form.get("close_date", "").strip()
        close_date = None
        if close_date_str:
            try:
                close_date = datetime.strptime(close_date_str, "%Y-%m-%d").date()
            except ValueError:
                pass

        deal.close_lost(reason, close_date)

        if safe_commit():
            flash(_("Deal closed as lost"), "success")
    except Exception as e:
        db.session.rollback()
        flash(_("Error closing deal: %(error)s", error=str(e)), "error")

    return redirect(url_for("deals.view_deal", deal_id=deal_id))


@deals_bp.route("/deals/<int:deal_id>/activities/create", methods=["GET", "POST"])
@login_required
@module_enabled("deals")
def create_activity(deal_id):
    """Create an activity for a deal"""
    deal = Deal.query.get_or_404(deal_id)
    denied = _require_deal_access(deal)
    if denied:
        return denied

    if request.method == "POST":
        try:
            activity_date_str = request.form.get("activity_date", "")
            activity_date = (
                parse_local_datetime_from_string(activity_date_str) if activity_date_str else datetime.utcnow()
            )
            if activity_date is None:
                activity_date = datetime.utcnow()

            due_date_str = request.form.get("due_date", "")
            due_date = parse_local_datetime_from_string(due_date_str) if due_date_str else None

            subject = request.form.get("subject", "").strip() or None
            description = request.form.get("description", "").strip() or None
            activity = DealActivity(
                deal_id=deal_id,
                type=request.form.get("type", "note").strip(),
                created_by=current_user.id,
                subject=subject,
                description=description,
                activity_date=activity_date,
                due_date=due_date,
                status=request.form.get("status", "completed").strip() or "completed",
            )

            db.session.add(activity)
            if due_date:
                from app.utils.crm_calendar import sync_activity_to_calendar

                sync_activity_to_calendar(
                    user_id=current_user.id,
                    title=subject or f"Deal activity: {deal.name}",
                    due_date=due_date,
                    description=description,
                    client_id=deal.client_id,
                )

            if safe_commit():
                flash(_("Activity recorded successfully"), "success")
                return redirect(url_for("deals.view_deal", deal_id=deal_id))
        except Exception as e:
            db.session.rollback()
            flash(_("Error recording activity: %(error)s", error=str(e)), "error")

    return render_template("deals/activity_form.html", deal=deal, activity=None)


@deals_bp.route("/api/deals/<int:deal_id>/contacts")
@login_required
@module_enabled("deals")
def get_deal_contacts(deal_id):
    """API endpoint to get contacts for a deal's client"""
    deal = Deal.query.get_or_404(deal_id)
    if not current_user.is_admin and deal.owner_id != current_user.id:
        return jsonify({"error": "Access denied"}), 403
    if deal.client_id:
        from app.utils.scope_filter import user_can_access_client

        if not user_can_access_client(current_user, deal.client_id):
            return jsonify({"error": "Access denied"}), 403

    if not deal.client_id:
        return jsonify({"contacts": []})

    contacts = Contact.query.filter_by(client_id=deal.client_id, is_active=True).all()
    return jsonify({"contacts": [c.to_dict() for c in contacts]})
