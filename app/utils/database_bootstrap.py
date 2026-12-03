"""
Database schema bootstrap helpers.

Production deployments should rely on Alembic (`flask db upgrade`) for schema.
`db.create_all()` remains available for development and testing only unless explicitly skipped.
"""

from __future__ import annotations

import os
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from flask import Flask


def should_run_create_all(app: Flask | None = None) -> bool:
    """Return True when SQLAlchemy create_all is allowed for this process."""
    if os.getenv("SKIP_CREATE_ALL", "").strip().lower() in ("1", "true", "yes"):
        return False

    if app is not None:
        if app.config.get("TESTING"):
            return True
        flask_env = (app.config.get("FLASK_ENV") or os.getenv("FLASK_ENV", "production")).strip().lower()
    else:
        flask_env = os.getenv("FLASK_ENV", "production").strip().lower()

    if flask_env == "production":
        return False
    return True


def should_run_legacy_migrations(app: Flask | None = None) -> bool:
    """Legacy table patches for installs that predate Alembic coverage."""
    if os.getenv("ENABLE_LEGACY_MIGRATIONS", "").strip().lower() in ("1", "true", "yes"):
        return True
    if os.getenv("DISABLE_LEGACY_MIGRATIONS", "").strip().lower() in ("1", "true", "yes"):
        return False
    # Same gate as create_all: dev/test paths; production uses Alembic unless opted in.
    return should_run_create_all(app)


def ensure_database_schema(app: Flask) -> None:
    """Create tables when allowed; otherwise log and expect Alembic migrations."""
    from app import db

    if not should_run_create_all(app):
        app.logger.info(
            "Skipping db.create_all(); schema is managed by Alembic (flask db upgrade). "
            "Set ENABLE_LEGACY_MIGRATIONS=true for one-off legacy table patches on old installs."
        )
        return
    db.create_all()


def run_legacy_migrations(app: Flask) -> None:
    if not should_run_legacy_migrations(app):
        app.logger.debug("Skipping legacy_migrations helpers (disabled for this environment).")
        return
    from app.utils.legacy_migrations import (
        migrate_issues_table,
        migrate_private_comment_chat_attachments,
        migrate_task_management_tables,
    )

    migrate_task_management_tables()
    migrate_issues_table()
    migrate_private_comment_chat_attachments()


def ensure_bootstrap_users(app: Flask) -> None:
    """Create demo or default admin users when missing."""
    from app import db
    from app.models import User

    if app.config.get("DEMO_MODE"):
        demo_username = (app.config.get("DEMO_USERNAME") or "demo").strip().lower()
        from app.models import Role

        demo_user = User.query.filter_by(username=demo_username).first()
        if not demo_user:
            demo_user = User(username=demo_username, role="user")
            demo_user.is_active = True
            demo_user.set_password(app.config.get("DEMO_PASSWORD", "demo"))

            user_role = Role.query.filter_by(name="user").first()
            if user_role:
                demo_user.roles.append(user_role)

            db.session.add(demo_user)
            db.session.commit()
            print(f"Created demo user: {demo_username}")
        else:
            user_role = Role.query.filter_by(name="user").first()
            changed = False
            if demo_user.role != "user":
                demo_user.role = "user"
                changed = True
            for r in list(demo_user.roles):
                if r.name in ("admin", "super_admin"):
                    demo_user.roles.remove(r)
                    changed = True
            if user_role and user_role not in demo_user.roles:
                demo_user.roles.append(user_role)
                changed = True
            if changed:
                db.session.commit()
                print(f"Updated demo user privileges: {demo_username}")
        try:
            from app.utils.seed_demo_data import seed_demo_sample_data

            seed_demo_sample_data(app)
        except Exception as seed_err:
            print(f"Demo sample data seed skipped: {seed_err}")
    else:
        admin_username = app.config.get("ADMIN_USERNAMES", ["admin"])[0]
        if not User.query.filter_by(username=admin_username).first():
            from app.models import Role

            bootstrap_password = (app.config.get("ADMIN_BOOTSTRAP_PASSWORD") or "").strip()
            if not bootstrap_password:
                print(
                    f"Skipped creating default admin user '{admin_username}': "
                    "set ADMIN_BOOTSTRAP_PASSWORD and restart to bootstrap."
                )
            else:
                admin_user = User(username=admin_username, role="admin")
                admin_user.is_active = True
                admin_user.set_password(bootstrap_password)
                admin_user.password_change_required = True

                admin_role = Role.query.filter_by(name="admin").first()
                if admin_role:
                    admin_user.roles.append(admin_role)

                db.session.add(admin_user)
                db.session.commit()
                print(
                    f"Created default admin user: {admin_username} "
                    "(password set from ADMIN_BOOTSTRAP_PASSWORD; change on first login)"
                )


def bootstrap_database(app: Flask, *, re_raise: bool = False) -> None:
    """Ensure schema (when allowed), legacy patches, and bootstrap users."""
    # Import models to ensure they are registered with SQLAlchemy metadata.
    from app.models import Comment, Issue, Project, Settings, Task, TaskActivity, TimeEntry, User  # noqa: F401

    try:
        ensure_database_schema(app)
        run_legacy_migrations(app)
        ensure_bootstrap_users(app)
        print("Database initialized successfully")
    except Exception as e:
        print(f"Error initializing database: {e}")
        if re_raise:
            raise
