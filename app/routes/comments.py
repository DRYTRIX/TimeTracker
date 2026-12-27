import os
from datetime import datetime

from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, send_file, url_for
from flask_babel import gettext as _
from flask_login import current_user, login_required
from werkzeug.utils import secure_filename

from app import db, log_event, track_event
from app.models import Comment, CommentAttachment, Project, Quote, Task
from app.utils.db import safe_commit
from app.utils.safe_redirect import safe_redirect, safe_redirect_target
from app.utils.quote_access import user_can_access_quote_comments
from app.utils.scope_filter import get_allowed_project_ids, user_can_access_project


def _user_can_access_comment(user, comment) -> bool:
    if comment.project_id:
        return user_can_access_project(user, comment.project_id)
    if comment.task_id and comment.task:
        return (not comment.task.project_id) or user_can_access_project(user, comment.task.project_id)
    if comment.quote_id:
        quote = comment.quote or Quote.query.get(comment.quote_id)
        return user_can_access_quote_comments(user, quote)
    return getattr(user, "is_admin", False)


def _comment_project_id(comment):
    """Return the project_id that governs access to *comment*, or None."""
    if comment.project_id:
        return comment.project_id
    if comment.task_id and comment.task:
        return comment.task.project_id
    if comment.quote_id and comment.quote:
        return comment.quote.project_id
    return None


comments_bp = Blueprint("comments", __name__)


@comments_bp.route("/comments/create", methods=["POST"])
@login_required
def create_comment():
    """Create a new comment for a project or task"""
    try:
        content = request.form.get("content", "").strip()
        project_id = request.form.get("project_id", type=int)
        task_id = request.form.get("task_id", type=int)
        quote_id = request.form.get("quote_id", type=int)
        parent_id = request.form.get("parent_id", type=int)
        is_internal = request.form.get("is_internal", "true").lower() == "true"

        # Validation
        if not content:
            flash(_("Comment content cannot be empty"), "error")
            return safe_redirect(request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard"))

        if not project_id and not task_id and not quote_id:
            flash(_("Comment must be associated with a project, task, or quote"), "error")
            return safe_redirect(request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard"))

        # Ensure only one target is set
        targets = [x for x in [project_id, task_id, quote_id] if x is not None]
        if len(targets) > 1:
            flash(_("Comment cannot be associated with multiple targets"), "error")
            return safe_redirect(request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard"))

        from app.utils.scope_filter import user_can_access_project

        # Verify target exists and caller may access its project scope
        if project_id:
            target = Project.query.get_or_404(project_id)
            target_type = "project"
            if not user_can_access_project(current_user, project_id):
                flash(_("You do not have access to this project"), "error")
                return safe_redirect(
                    request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard")
                )
        elif task_id:
            target = Task.query.get_or_404(task_id)
            target_type = "task"
            project_id = target.project_id  # For redirects
            if project_id and not user_can_access_project(current_user, project_id):
                flash(_("You do not have access to this project"), "error")
                return safe_redirect(
                    request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard")
                )
        else:
            target = Quote.query.get_or_404(quote_id)
            target_type = "quote"
            if not user_can_access_quote_comments(current_user, target):
                flash(_("You do not have access to this quote"), "error")
                return safe_redirect(
                    request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard")
                )

        # If this is a reply, verify parent comment exists
        if parent_id:
            parent_comment = Comment.query.get_or_404(parent_id)
            # Verify parent is for the same target
            if (
                (project_id and parent_comment.project_id != project_id)
                or (task_id and parent_comment.task_id != task_id)
                or (quote_id and parent_comment.quote_id != quote_id)
            ):
                flash(_("Invalid parent comment"), "error")
                return safe_redirect(
                    request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard")
                )

        # Create the comment
        comment = Comment(
            content=content,
            user_id=current_user.id,
            project_id=project_id if target_type == "project" else None,
            task_id=task_id if target_type == "task" else None,
            quote_id=quote_id if target_type == "quote" else None,
            parent_id=parent_id,
            is_internal=is_internal,
        )

        db.session.add(comment)
        if safe_commit():
            # Log comment creation
            log_event("comment.created", user_id=current_user.id, comment_id=comment.id, target_type=target_type)
            track_event(current_user.id, "comment.created", {"comment_id": comment.id, "target_type": target_type})
            # Notify any @mentioned teammates (best-effort; never blocks the comment)
            from app.services.mention_service import notify_mentioned_users

            notify_mentioned_users(comment, current_user)
            flash(_("Comment added successfully"), "success")
        else:
            flash(_("Error adding comment"), "error")

    except Exception:
        current_app.logger.exception("Error adding comment")
        flash(_("Error adding comment. Please try again."), "error")

    # Redirect back to the source page
    if project_id:
        return redirect(url_for("projects.view_project", project_id=project_id))
    elif task_id:
        return redirect(url_for("tasks.view_task", task_id=task_id))
    elif quote_id:
        return redirect(url_for("quotes.view_quote", quote_id=quote_id))
    else:
        return safe_redirect(request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard"))


@comments_bp.route("/comments/<int:comment_id>/edit", methods=["GET", "POST"])
@login_required
def edit_comment(comment_id):
    """Edit an existing comment"""
    comment = Comment.query.get_or_404(comment_id)

    # Check permissions
    if not comment.can_edit(current_user):
        flash(_("You do not have permission to edit this comment"), "error")
        return safe_redirect(request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard"))

    if request.method == "POST":
        try:
            content = request.form.get("content", "").strip()

            if not content:
                flash(_("Comment content cannot be empty"), "error")
                return render_template("comments/edit.html", comment=comment)

            comment.edit_content(content, current_user)

            # Log comment update
            log_event("comment.updated", user_id=current_user.id, comment_id=comment.id)
            track_event(current_user.id, "comment.updated", {"comment_id": comment.id})

            flash(_("Comment updated successfully"), "success")

            # Redirect back to the source page
            if comment.project_id:
                return redirect(url_for("projects.view_project", project_id=comment.project_id))
            elif comment.task_id:
                return redirect(url_for("tasks.view_task", task_id=comment.task_id))
            elif comment.quote_id:
                return redirect(url_for("quotes.view_quote", quote_id=comment.quote_id))
            else:
                return redirect(url_for("main.dashboard"))

        except Exception:
            current_app.logger.exception("Error updating comment %s", comment_id)
            flash(_("Error updating comment. Please try again."), "error")

    return render_template("comments/edit.html", comment=comment)


@comments_bp.route("/comments/<int:comment_id>/delete", methods=["POST"])
@login_required
def delete_comment(comment_id):
    """Delete a comment"""
    comment = Comment.query.get_or_404(comment_id)

    # Check permissions
    if not comment.can_delete(current_user):
        flash(_("You do not have permission to delete this comment"), "error")
        return safe_redirect(request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard"))

    try:
        project_id = comment.project_id
        task_id = comment.task_id
        quote_id = comment.quote_id
        comment_id_for_log = comment.id

        comment.delete_comment(current_user)

        # Log comment deletion
        log_event("comment.deleted", user_id=current_user.id, comment_id=comment_id_for_log)
        track_event(current_user.id, "comment.deleted", {"comment_id": comment_id_for_log})

        flash(_("Comment deleted successfully"), "success")

        # Redirect back to the source page
        if project_id:
            return redirect(url_for("projects.view_project", project_id=project_id))
        elif task_id:
            return redirect(url_for("tasks.view_task", task_id=task_id))
        elif quote_id:
            return redirect(url_for("quotes.view_quote", quote_id=quote_id))
        else:
            return redirect(url_for("main.dashboard"))

    except Exception:
        current_app.logger.exception("Error deleting comment %s", comment_id)
        flash(_("Error deleting comment. Please try again."), "error")
        return safe_redirect(request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard"))


@comments_bp.route("/api/comments")
@login_required
def list_comments():
    """API endpoint to get comments for a project, task, or quote"""
    project_id = request.args.get("project_id", type=int)
    task_id = request.args.get("task_id", type=int)
    quote_id = request.args.get("quote_id", type=int)
    include_replies = request.args.get("include_replies", "true").lower() == "true"
    include_internal = request.args.get("include_internal", "true").lower() == "true"

    targets = [x for x in [project_id, task_id, quote_id] if x is not None]
    if len(targets) == 0:
        return jsonify({"error": "project_id, task_id, or quote_id is required"}), 400

    if len(targets) > 1:
        return jsonify({"error": "Cannot specify multiple targets"}), 400

    try:
        from app.utils.scope_filter import user_can_access_project

        if project_id:
            # Verify project exists
            project = Project.query.get_or_404(project_id)
            if not user_can_access_project(current_user, project_id):
                return jsonify({"error": "Access denied"}), 403
            comments = Comment.get_project_comments(project_id, include_replies)
        elif task_id:
            # Verify task exists
            task = Task.query.get_or_404(task_id)
            if task.project_id and not user_can_access_project(current_user, task.project_id):
                return jsonify({"error": "Access denied"}), 403
            comments = Comment.get_task_comments(task_id, include_replies)
        else:
            # Verify quote exists
            quote = Quote.query.get_or_404(quote_id)
            if not user_can_access_quote_comments(current_user, quote):
                return jsonify({"error": "Access denied"}), 403
            comments = Comment.get_quote_comments(quote_id, include_replies, include_internal)

        return jsonify({"success": True, "comments": [comment.to_dict() for comment in comments]})

    except Exception:
        current_app.logger.exception("Failed to list comments")
        return jsonify({"error": "Failed to load comments"}), 500


@comments_bp.route("/api/comments/<int:comment_id>")
@login_required
def get_comment(comment_id):
    """API endpoint to get a single comment"""
    try:
        comment = Comment.query.get_or_404(comment_id)
        if not _user_can_access_comment(current_user, comment):
            return jsonify({"error": "Access denied"}), 403
        return jsonify({"success": True, "comment": comment.to_dict()})

    except Exception:
        current_app.logger.exception("Failed to get comment %s", comment_id)
        return jsonify({"error": "Failed to load comment"}), 500


@comments_bp.route("/api/comments/recent")
@login_required
def get_recent_comments():
    """API endpoint to get recent comments"""
    limit = request.args.get("limit", 10, type=int)

    try:
        allowed_ids = get_allowed_project_ids(current_user)
        comments = Comment.get_recent_comments(limit, allowed_project_ids=allowed_ids)
        return jsonify({"success": True, "comments": [comment.to_dict() for comment in comments]})

    except Exception:
        current_app.logger.exception("Failed to load recent comments")
        return jsonify({"error": "Failed to load comments"}), 500


@comments_bp.route("/api/comments/user/<int:user_id>")
@login_required
def get_user_comments(user_id):
    """API endpoint to get comments by a specific user"""
    limit = request.args.get("limit", type=int)

    # Only allow users to see their own comments unless they're admin
    if not current_user.is_admin and current_user.id != user_id:
        return jsonify({"error": "Permission denied"}), 403

    try:
        comments = Comment.get_user_comments(user_id, limit)
        return jsonify({"success": True, "comments": [comment.to_dict() for comment in comments]})

    except Exception:
        current_app.logger.exception("Failed to load comments for user %s", user_id)
        return jsonify({"error": "Failed to load comments"}), 500


# Comment attachment routes
@comments_bp.route("/comments/<int:comment_id>/attachments/upload", methods=["POST"])
@login_required
def upload_comment_attachment(comment_id):
    """Upload an attachment to a comment"""
    comment = Comment.query.get_or_404(comment_id)

    # Check permissions - user must be able to edit the comment
    if not comment.can_edit(current_user):
        flash(_("You do not have permission to add attachments to this comment"), "error")
        return safe_redirect(request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard"))

    # File upload configuration — private tree (not under /static/)
    ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "gif", "pdf", "doc", "docx", "txt", "xls", "xlsx", "zip", "rar"}
    UPLOAD_FOLDER = "uploads/comment_attachments"
    MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB

    def allowed_file(filename):
        return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

    if "file" not in request.files:
        flash(_("No file provided"), "error")
        return safe_redirect(request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard"))

    file = request.files["file"]
    if file.filename == "":
        flash(_("No file selected"), "error")
        return safe_redirect(request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard"))

    if not allowed_file(file.filename):
        flash(_("File type not allowed"), "error")
        return safe_redirect(request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard"))

    # Check file size
    file.seek(0, os.SEEK_END)
    file_size = file.tell()
    file.seek(0)

    if file_size > MAX_FILE_SIZE:
        flash(_("File size exceeds maximum allowed size (10 MB)"), "error")
        return safe_redirect(request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard"))

    # Save file
    import uuid

    from app.utils.paths import PathEscapeError, safe_path_under

    original_filename = secure_filename(file.filename)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = secure_filename(f"{comment_id}_{timestamp}_{uuid.uuid4().hex}_{original_filename}")
    if not filename:
        flash(_("Invalid filename"), "error")
        return safe_redirect(request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard"))

    # Ensure upload directory exists
    upload_dir = os.path.join(current_app.root_path, "..", UPLOAD_FOLDER)
    os.makedirs(upload_dir, exist_ok=True)

    try:
        file_path = safe_path_under(upload_dir, filename)
        file.save(file_path)
    except PathEscapeError:
        flash(_("Invalid upload path"), "error")
        return safe_redirect(request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard"))

    # Get file info
    mime_type = file.content_type or "application/octet-stream"

    # Create attachment record
    attachment = CommentAttachment(
        comment_id=comment_id,
        filename=filename,
        original_filename=original_filename,
        file_path=os.path.join(UPLOAD_FOLDER, filename),
        file_size=file_size,
        uploaded_by=current_user.id,
        mime_type=mime_type,
    )

    db.session.add(attachment)

    try:
        if not safe_commit("upload_comment_attachment", {"comment_id": comment_id, "attachment_id": attachment.id}):
            flash(_("Could not upload attachment due to a database error. Please check server logs."), "error")
            # Clean up uploaded file
            try:
                os.remove(file_path)
            except OSError as e:
                current_app.logger.warning(f"Failed to remove uploaded file {file_path}: {e}")
            return safe_redirect(request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard"))
    except Exception:
        # Clean up uploaded file
        try:
            os.remove(file_path)
        except OSError as cleanup_error:
            current_app.logger.warning(f"Failed to remove uploaded file {file_path}: {cleanup_error}")
        flash(_("Error uploading attachment. Please try again."), "error")
        current_app.logger.error("Error uploading comment attachment", exc_info=True)
        return safe_redirect(request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard"))

    flash(_("Attachment uploaded successfully"), "success")
    return safe_redirect(request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard"))


@comments_bp.route("/comments/attachments/<int:attachment_id>/download")
@login_required
def download_attachment(attachment_id):
    """Download a comment attachment"""
    from flask import abort

    from app.utils.scope_filter import user_can_access_project

    attachment = CommentAttachment.query.get_or_404(attachment_id)
    comment = attachment.comment

    # Enforce access on the parent project, task, or quote
    if comment.project_id:
        if not user_can_access_project(current_user, comment.project_id):
            abort(403)
    elif comment.task_id:
        task = Task.query.get_or_404(comment.task_id)
        if not user_can_access_project(current_user, task.project_id):
            abort(403)
    elif comment.quote_id:
        quote = Quote.query.get_or_404(comment.quote_id)
        if not user_can_access_quote_comments(current_user, quote):
            abort(403)

    from app.utils.paths import PathEscapeError, resolve_stored_upload_path

    try:
        file_path = resolve_stored_upload_path(current_app.root_path, attachment.file_path)
    except PathEscapeError:
        flash(_("File not found"), "error")
        return safe_redirect(request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard"))

    if not os.path.exists(file_path):
        flash(_("File not found"), "error")
        return safe_redirect(request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard"))

    return send_file(
        file_path, as_attachment=True, download_name=attachment.original_filename, mimetype=attachment.mime_type
    )


@comments_bp.route("/comments/attachments/<int:attachment_id>/delete", methods=["POST"])
@login_required
def delete_attachment(attachment_id):
    """Delete a comment attachment"""
    attachment = CommentAttachment.query.get_or_404(attachment_id)
    comment = attachment.comment

    # Check permissions - user must be able to edit the comment
    if not comment.can_edit(current_user):
        flash(_("You do not have permission to delete this attachment"), "error")
        return safe_redirect(request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard"))

    from app.utils.paths import PathEscapeError, resolve_stored_upload_path

    try:
        file_path = resolve_stored_upload_path(current_app.root_path, attachment.file_path)
        if os.path.exists(file_path):
            os.remove(file_path)
    except (PathEscapeError, OSError) as e:
        current_app.logger.error(f"Failed to delete attachment file: {e}")

    # Delete attachment record
    db.session.delete(attachment)

    try:
        if safe_commit("delete_comment_attachment", {"attachment_id": attachment_id}):
            flash(_("Attachment deleted successfully"), "success")
        else:
            flash(_("Error deleting attachment"), "error")
    except Exception:
        flash(_("Error deleting attachment. Please try again."), "error")
        current_app.logger.error("Error deleting comment attachment", exc_info=True)

    return safe_redirect(request.referrer, allow_absolute_same_host=True, fallback=url_for("main.dashboard"))
