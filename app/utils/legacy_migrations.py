"""
Legacy migration helpers (task management and issues tables).
Extracted from app/__init__.py. Prefer Flask-Migrate/Alembic for new schema changes.
"""


def migrate_task_management_tables():
    """Check and migrate Task Management tables if they don't exist."""
    from app import db

    try:
        from sqlalchemy import inspect, text

        inspector = inspect(db.engine)
        existing_tables = inspector.get_table_names()

        if "tasks" not in existing_tables:
            print("Task Management: Creating tasks table...")
            db.create_all()
            print("✓ Tasks table created successfully")
        else:
            print("Task Management: Tasks table already exists")

        if "time_entries" in existing_tables:
            time_entries_columns = [col["name"] for col in inspector.get_columns("time_entries")]
            if "task_id" not in time_entries_columns:
                print("Task Management: Adding task_id column to time_entries table...")
                try:
                    with db.engine.begin() as conn:
                        conn.execute(text("ALTER TABLE time_entries ADD COLUMN task_id INTEGER REFERENCES tasks(id)"))
                    print("✓ task_id column added to time_entries table")
                except Exception as e:
                    print(f"⚠ Warning: Could not add task_id column: {e}")
                    print("  You may need to manually add this column or recreate the database")
            else:
                print("Task Management: task_id column already exists in time_entries table")

        print("Task Management migration check completed")

    except Exception as e:
        print(f"⚠ Warning: Task Management migration check failed: {e}")
        print("  The application will continue, but Task Management features may not work properly")


def migrate_issues_table():
    """Check and migrate Issues table if it doesn't exist."""
    from app import db

    try:
        from sqlalchemy import inspect

        inspector = inspect(db.engine)
        existing_tables = inspector.get_table_names()

        if "issues" not in existing_tables:
            print("Issues: Creating issues table...")
            from app.models import Issue

            Issue.__table__.create(db.engine, checkfirst=True)
            print("✓ Issues table created successfully")
        else:
            print("Issues: Issues table already exists")

        print("Issues migration check completed")

    except Exception as e:
        print(f"⚠ Warning: Issues migration check failed: {e}")
        print("  The application will continue, but Issues features may not work properly")


def migrate_private_comment_chat_attachments():
    """Move comment/chat attachments out of public static/ and rewrite DB paths.

    Files previously lived under ``app/static/uploads/{comment,chat}_attachments``
    (served unauthenticated at ``/static/...``). They now live under
    ``uploads/{comment,chat}_attachments`` and are only served via authenticated
    download routes.
    """
    import logging
    import os
    import shutil

    from flask import current_app

    logger = logging.getLogger(__name__)

    try:
        from app import db
        from app.models import CommentAttachment
        from app.models.team_chat import ChatMessage

        project_root = os.path.realpath(os.path.join(current_app.root_path, ".."))

        moves = (
            ("app/static/uploads/comment_attachments", "uploads/comment_attachments", "comment"),
            ("app/static/uploads/chat_attachments", "uploads/chat_attachments", "chat"),
        )

        for old_rel, new_rel, kind in moves:
            old_dir = os.path.join(project_root, old_rel)
            new_dir = os.path.join(project_root, new_rel)
            if not os.path.isdir(old_dir):
                continue
            os.makedirs(new_dir, exist_ok=True)
            moved = 0
            for name in os.listdir(old_dir):
                src = os.path.join(old_dir, name)
                if not os.path.isfile(src):
                    continue
                dst = os.path.join(new_dir, name)
                if not os.path.exists(dst):
                    shutil.move(src, dst)
                    moved += 1
                else:
                    try:
                        os.remove(src)
                    except OSError:
                        pass
            # Remove empty old directory when possible
            try:
                if not os.listdir(old_dir):
                    os.rmdir(old_dir)
            except OSError:
                pass
            if moved:
                logger.info("Moved %s %s attachment file(s) to private uploads/", moved, kind)

        # Rewrite DB paths for comment attachments
        updated_comments = 0
        for att in CommentAttachment.query.filter(
            CommentAttachment.file_path.like("app/static/uploads/comment_attachments/%")
        ).all():
            att.file_path = att.file_path.replace(
                "app/static/uploads/comment_attachments/", "uploads/comment_attachments/", 1
            )
            updated_comments += 1
        for att in CommentAttachment.query.filter(
            CommentAttachment.file_path.like("static/uploads/comment_attachments/%")
        ).all():
            att.file_path = att.file_path.replace(
                "static/uploads/comment_attachments/", "uploads/comment_attachments/", 1
            )
            updated_comments += 1

        updated_chat = 0
        for msg in ChatMessage.query.filter(
            ChatMessage.attachment_url.like("app/static/uploads/chat_attachments/%")
        ).all():
            msg.attachment_url = msg.attachment_url.replace(
                "app/static/uploads/chat_attachments/", "uploads/chat_attachments/", 1
            )
            updated_chat += 1
        for msg in ChatMessage.query.filter(
            ChatMessage.attachment_url.like("static/uploads/chat_attachments/%")
        ).all():
            msg.attachment_url = msg.attachment_url.replace(
                "static/uploads/chat_attachments/", "uploads/chat_attachments/", 1
            )
            updated_chat += 1

        if updated_comments or updated_chat:
            db.session.commit()
            logger.info(
                "Rewrote attachment paths: %s comment(s), %s chat message(s)",
                updated_comments,
                updated_chat,
            )

    except Exception as e:
        logger.warning("Private attachment migration skipped/failed: %s", e)
        try:
            from app import db

            db.session.rollback()
        except Exception:
            pass
