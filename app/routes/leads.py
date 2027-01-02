"""Routes for lead management"""

from datetime import datetime
from decimal import Decimal, InvalidOperation

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for
from flask_babel import gettext as _
from flask_login import current_user, login_required

from app import db
from app.models import Client, Deal, Lead, LeadActivity
from app.utils.db import safe_commit
from app.utils.invoice_currency import currency_form_context, posted_currency
from app.utils.module_helpers import module_enabled
from app.utils.scope_filter import client_options
from app.utils.timezone import parse_local_datetime_from_string


def _require_lead_access(lead):
    """Return None if the current user may access the lead, or a redirect."""
    if current_user.is_admin:
        return None
    if lead.owner_id == current_user.id:
        return None
    flash(_("You do not have permission to access this lead."), "error")
    return redirect(url_for("leads.list_leads"))


def _resolve_lead_owner_id(form_value):
    """Return the owner_id to use for a lead create/edit.

    Non-admins may not assign leads to other users.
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


leads_bp = Blueprint("leads", __name__)

# Lead statuses
LEAD_STATUSES = ["new", "contacted", "qualified", "converted", "lost"]

# Pipeline stages for convert-to-deal (must match deals module)
PIPELINE_STAGES = ["prospecting", "qualification", "proposal", "negotiation", "closed_won", "closed_lost"]


@leads_bp.route("/leads")
@login_required
@module_enabled("leads")
def list_leads():
    """List all leads"""
    status = request.args.get("status", "")
    source = request.args.get("source", "")
    owner_id = request.args.get("owner", "")
    search = request.args.get("search", "").strip()

    query = Lead.query
    if not current_user.is_admin:
        query = query.filter_by(owner_id=current_user.id)

    if status == "all":
        # Show every status including converted and lost
        pass
    elif status:
        query = query.filter_by(status=status)
    else:
        # Default to active leads (not converted or lost)
        query = query.filter(~Lead.status.in_(["converted", "lost"]))

    if source:
        query = query.filter_by(source=source)

    if owner_id:
        try:
            query = query.filter_by(owner_id=int(owner_id))
        except (ValueError, TypeError):
            pass

    if search:
        like = f"%{search}%"
        query = query.filter(
            db.or_(
                Lead.first_name.ilike(like),
                Lead.last_name.ilike(like),
                Lead.company_name.ilike(like),
                Lead.email.ilike(like),
            )
        )

    leads = query.order_by(Lead.score.desc(), Lead.created_at.desc()).all()

    return render_template(
        "leads/list.html",
        leads=leads,
        lead_statuses=LEAD_STATUSES,
        status=status,
        source=source,
        owner_id=owner_id,
        search=search,
    )


@leads_bp.route("/leads/create", methods=["GET", "POST"])
@login_required
@module_enabled("leads")
def create_lead():
    """Create a new lead"""
    if request.method == "POST":
        try:
            # Parse estimated value
            value_str = request.form.get("estimated_value", "").strip()
            estimated_value = None
            if value_str:
                try:
                    estimated_value = Decimal(value_str)
                except (InvalidOperation, ValueError):
                    pass

            lead = Lead(
                first_name=request.form.get("first_name", "").strip(),
                last_name=request.form.get("last_name", "").strip(),
                created_by=current_user.id,
                company_name=request.form.get("company_name", "").strip() or None,
                email=request.form.get("email", "").strip() or None,
                phone=request.form.get("phone", "").strip() or None,
                title=request.form.get("title", "").strip() or None,
                source=request.form.get("source", "").strip() or None,
                status=request.form.get("status", "new").strip(),
                score=int(request.form.get("score", 0)),
                estimated_value=estimated_value,
                currency_code=posted_currency(request.form),
                notes=request.form.get("notes", "").strip() or None,
                tags=request.form.get("tags", "").strip() or None,
                owner_id=_resolve_lead_owner_id(request.form.get("owner_id")),
            )

            db.session.add(lead)

            if safe_commit():
                flash(_("Lead created successfully"), "success")
                return redirect(url_for("leads.view_lead", lead_id=lead.id))
        except Exception as e:
            db.session.rollback()
            flash(_("Error creating lead: %(error)s", error=str(e)), "error")

    return render_template("leads/form.html", lead=None, lead_statuses=LEAD_STATUSES, **currency_form_context())


@leads_bp.route("/leads/<int:lead_id>")
@login_required
@module_enabled("leads")
def view_lead(lead_id):
    """View a lead"""
    lead = Lead.query.get_or_404(lead_id)
    denied = _require_lead_access(lead)
    if denied:
        return denied
    activities = (
        LeadActivity.query.filter_by(lead_id=lead_id).order_by(LeadActivity.activity_date.desc()).limit(50).all()
    )
    email_threads = []
    try:
        from app.services.email_sync_service import EmailSyncService, can_view_synced_emails

        if can_view_synced_emails(current_user):
            email_threads = EmailSyncService().threads_for_lead(lead_id)
    except Exception:
        pass
    return render_template("leads/view.html", lead=lead, activities=activities, email_threads=email_threads)


@leads_bp.route("/leads/<int:lead_id>/edit", methods=["GET", "POST"])
@login_required
@module_enabled("leads")
def edit_lead(lead_id):
    """Edit a lead"""
    lead = Lead.query.get_or_404(lead_id)
    denied = _require_lead_access(lead)
    if denied:
        return denied

    if request.method == "POST":
        try:
            # Parse estimated value
            value_str = request.form.get("estimated_value", "").strip()
            estimated_value = None
            if value_str:
                try:
                    estimated_value = Decimal(value_str)
                except (InvalidOperation, ValueError):
                    pass

            lead.first_name = request.form.get("first_name", "").strip()
            lead.last_name = request.form.get("last_name", "").strip()
            lead.company_name = request.form.get("company_name", "").strip() or None
            lead.email = request.form.get("email", "").strip() or None
            lead.phone = request.form.get("phone", "").strip() or None
            lead.title = request.form.get("title", "").strip() or None
            lead.source = request.form.get("source", "").strip() or None
            lead.status = request.form.get("status", "new").strip()
            new_score = int(request.form.get("score", 0))
            if new_score != lead.score:
                old_score = lead.score
                lead.score = new_score
                db.session.add(
                    LeadActivity(
                        lead_id=lead.id,
                        type="score_change",
                        created_by=current_user.id,
                        subject=f"Score changed from {old_score} to {new_score}",
                        description=f"{old_score} → {new_score}",
                        status="completed",
                    )
                )
                # Relationship sync on LeadActivity can clobber dirty parent attrs
                lead.score = new_score
            else:
                lead.score = new_score
            lead.estimated_value = estimated_value
            lead.currency_code = posted_currency(request.form, lead)
            lead.notes = request.form.get("notes", "").strip() or None
            lead.tags = request.form.get("tags", "").strip() or None
            lead.owner_id = _resolve_lead_owner_id(request.form.get("owner_id"))
            lead.updated_at = datetime.utcnow()

            if safe_commit():
                flash(_("Lead updated successfully"), "success")
                return redirect(url_for("leads.view_lead", lead_id=lead_id))
        except Exception as e:
            db.session.rollback()
            flash(_("Error updating lead: %(error)s", error=str(e)), "error")

    return render_template("leads/form.html", lead=lead, lead_statuses=LEAD_STATUSES, **currency_form_context(lead))


@leads_bp.route("/leads/<int:lead_id>/convert-to-client", methods=["GET", "POST"])
@login_required
@module_enabled("leads")
def convert_to_client(lead_id):
    """Convert a lead to a client"""
    lead = Lead.query.get_or_404(lead_id)
    denied = _require_lead_access(lead)
    if denied:
        return denied

    if lead.is_converted:
        flash(_("Lead has already been converted"), "error")
        return redirect(url_for("leads.view_lead", lead_id=lead_id))

    if request.method == "POST":
        if not current_user.is_admin and not current_user.has_permission("create_clients"):
            flash(_("You do not have permission to create clients."), "error")
            return redirect(url_for("leads.view_lead", lead_id=lead_id))
        try:
            # Create new client from lead
            from app.models import Client

            client = Client(
                name=lead.company_name or f"{lead.first_name} {lead.last_name}",
                contact_person=f"{lead.first_name} {lead.last_name}",
                email=lead.email,
                phone=lead.phone,
                description=f"Converted from lead: {lead.display_name}",
            )

            db.session.add(client)
            client.status = "active"
            db.session.flush()  # Get client ID

            # Convert lead
            lead.convert_to_client(client.id, current_user.id)

            # Create primary contact from lead
            from app.models import Contact

            contact = Contact(
                client_id=client.id,
                first_name=lead.first_name,
                last_name=lead.last_name,
                email=lead.email,
                phone=lead.phone,
                title=lead.title,
                is_primary=True,
                created_by=current_user.id,
            )
            db.session.add(contact)

            if safe_commit():
                flash(_("Lead converted to client successfully"), "success")
                return redirect(url_for("clients.view_client", client_id=client.id))
        except Exception as e:
            db.session.rollback()
            flash(_("Error converting lead: %(error)s", error=str(e)), "error")

    return render_template("leads/convert_to_client.html", lead=lead)


@leads_bp.route("/leads/<int:lead_id>/convert-to-deal", methods=["GET", "POST"])
@login_required
@module_enabled("leads")
def convert_to_deal(lead_id):
    """Convert a lead to a deal"""
    lead = Lead.query.get_or_404(lead_id)
    denied = _require_lead_access(lead)
    if denied:
        return denied

    if lead.is_converted:
        flash(_("Lead has already been converted"), "error")
        return redirect(url_for("leads.view_lead", lead_id=lead_id))

    if request.method == "POST":
        try:
            # Create new deal from lead
            deal = Deal(
                name=request.form.get("name", f"Deal: {lead.display_name}").strip(),
                created_by=current_user.id,
                lead_id=lead_id,
                client_id=int(request.form.get("client_id")) if request.form.get("client_id") else None,
                description=request.form.get("description", "").strip() or None,
                stage=request.form.get("stage", "prospecting").strip(),
                value=lead.estimated_value,
                currency_code=lead.currency_code,
                probability=int(request.form.get("probability", 50)),
                notes=lead.notes,
                owner_id=current_user.id,
            )

            # Parse expected close date
            close_date_str = request.form.get("expected_close_date", "").strip()
            if close_date_str:
                try:
                    deal.expected_close_date = datetime.strptime(close_date_str, "%Y-%m-%d").date()
                except ValueError:
                    pass

            db.session.add(deal)
            db.session.flush()  # Get deal ID

            # Convert lead
            lead.convert_to_deal(deal.id, current_user.id)

            if safe_commit():
                flash(_("Lead converted to deal successfully"), "success")
                return redirect(url_for("deals.view_deal", deal_id=deal.id))
        except Exception as e:
            db.session.rollback()
            flash(_("Error converting lead: %(error)s", error=str(e)), "error")

    # Get clients for selection
    clients = client_options(current_user)

    return render_template(
        "leads/convert_to_deal.html",
        lead=lead,
        clients=clients,
        pipeline_stages=PIPELINE_STAGES,
    )


@leads_bp.route("/leads/<int:lead_id>/mark-lost", methods=["POST"])
@login_required
@module_enabled("leads")
def mark_lost(lead_id):
    """Mark a lead as lost"""
    lead = Lead.query.get_or_404(lead_id)
    denied = _require_lead_access(lead)
    if denied:
        return denied

    try:
        lead.mark_lost()

        if safe_commit():
            flash(_("Lead marked as lost"), "success")
    except Exception as e:
        db.session.rollback()
        flash(_("Error marking lead as lost: %(error)s", error=str(e)), "error")

    return redirect(url_for("leads.view_lead", lead_id=lead_id))


@leads_bp.route("/leads/<int:lead_id>/activities/create", methods=["GET", "POST"])
@login_required
@module_enabled("leads")
def create_activity(lead_id):
    """Create an activity for a lead"""
    lead = Lead.query.get_or_404(lead_id)
    denied = _require_lead_access(lead)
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
            activity = LeadActivity(
                lead_id=lead_id,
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
                    title=subject or f"Lead activity: {lead.display_name}",
                    due_date=due_date,
                    description=description,
                    client_id=lead.converted_to_client_id,
                )

            if safe_commit():
                flash(_("Activity recorded successfully"), "success")
                return redirect(url_for("leads.view_lead", lead_id=lead_id))
        except Exception as e:
            db.session.rollback()
            flash(_("Error recording activity: %(error)s", error=str(e)), "error")

    return render_template("leads/activity_form.html", lead=lead, activity=None)


@leads_bp.route("/leads/analytics/sources")
@login_required
@module_enabled("leads")
def lead_source_analytics():
    """Lead source analytics report."""
    from sqlalchemy import func

    query = db.session.query(
        Lead.source,
        func.count(Lead.id),
        func.coalesce(func.sum(Lead.estimated_value), 0),
        func.avg(Lead.score),
    )
    if not current_user.is_admin:
        query = query.filter(Lead.owner_id == current_user.id)
    rows = query.group_by(Lead.source).order_by(func.count(Lead.id).desc()).all()
    sources = [
        {
            "source": source or _("Unknown"),
            "count": int(count),
            "estimated_value_total": float(total_value or 0),
            "average_score": float(avg_score or 0),
        }
        for source, count, total_value, avg_score in rows
    ]
    return render_template(
        "leads/source_analytics.html",
        sources=sources,
        total_leads=sum(s["count"] for s in sources),
    )
