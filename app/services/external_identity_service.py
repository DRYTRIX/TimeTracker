"""Shared provisioning for external identity providers (OIDC, SAML)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Sequence

from flask import current_app, has_app_context

from app import db
from app.config import Config
from app.models import Role, User
from app.utils.config_manager import ConfigManager
from app.utils.db import safe_commit
from app.utils.deleted_usernames import is_username_reserved
from app.utils.posthog_funnels import track_onboarding_started


@dataclass
class ProvisionResult:
    user: User | None
    created: bool = False
    error: str | None = None
    error_flash: str | None = None


def _normalize_username(username: str | None, email: str | None, subject: str) -> str:
    username = (username or "").strip()
    if username:
        return username
    if email and "@" in email:
        return email.split("@", 1)[0]
    return f"user-{(subject or 'unknown')[-8:]}"


def _truthy_claim(value: Any) -> bool:
    if value is True:
        return True
    if isinstance(value, (int, float)) and value == 1:
        return True
    if isinstance(value, str) and value.strip().lower() in {"true", "1", "yes"}:
        return True
    return False


def sso_link_by_verified_email_enabled() -> bool:
    """Optional verified-email linking. Default off."""
    if has_app_context() and "SSO_LINK_BY_VERIFIED_EMAIL" in current_app.config:
        return _truthy_claim(current_app.config["SSO_LINK_BY_VERIFIED_EMAIL"])
    return bool(getattr(Config, "SSO_LINK_BY_VERIFIED_EMAIL", False))


def _user_is_privileged(user: User) -> bool:
    if getattr(user, "is_admin", False) or getattr(user, "is_super_admin", False):
        return True
    return (getattr(user, "role", None) or "") in {"admin", "super_admin"}


def _identity_already_bound(user: User, issuer: str, subject: str) -> bool:
    bound_issuer = (user.external_issuer or user.oidc_issuer or "").strip()
    bound_subject = (user.external_subject or user.oidc_sub or "").strip()
    if not bound_issuer and not bound_subject:
        return False
    return bound_issuer != issuer or bound_subject != subject


def _apply_admin_mapping(
    user: User,
    *,
    email: str | None,
    groups: Sequence[str] | None,
    admin_emails: Iterable[str] | None,
    admin_groups: Iterable[str] | None,
) -> bool:
    """Promote user.role to admin when email/group matches. Returns True if changed."""
    admin_set = False
    group_list = list(groups or [])
    emails = [e.strip().lower() for e in (admin_emails or []) if e and str(e).strip()]
    group_names = [g for g in (admin_groups or []) if g]

    for g in group_names:
        if g in group_list and user.role != "admin":
            user.role = "admin"
            admin_set = True
            break

    if email and email.lower() in emails and user.role != "admin":
        user.role = "admin"
        admin_set = True

    return admin_set


def _unique_username(base: str, subject: str) -> str:
    candidate = base
    if not User.query.filter_by(username=candidate).first() and not is_username_reserved(candidate):
        return candidate
    suffix = (subject or "sso")[-8:]
    candidate = f"{base}-{suffix}"
    n = 1
    while User.query.filter_by(username=candidate).first() or is_username_reserved(candidate):
        n += 1
        candidate = f"{base}-{suffix}-{n}"
    return candidate


def provision_external_user(
    provider: str,
    subject: str,
    issuer: str,
    email: str | None = None,
    full_name: str | None = None,
    groups: Sequence[str] | None = None,
    admin_emails: Iterable[str] | None = None,
    admin_groups: Iterable[str] | None = None,
    username: str | None = None,
    email_verified: bool | Any = None,
) -> ProvisionResult:
    """Find or create a User linked to an external IdP subject.

    Matching is issuer + subject only. Optional verified-email linking is behind
    ``SSO_LINK_BY_VERIFIED_EMAIL`` (default off) and never auto-links admin accounts.
    Username / NameID local-part matching is not used.
    """
    provider = (provider or "").strip().lower() or "oidc"
    subject = (subject or "").strip()
    issuer = (issuer or "").strip()
    email = (email or "").strip() or None
    full_name = (full_name or "").strip() or None
    # The provider says that nobody has confirmed this address. A missing claim is not a refusal.
    email_unconfirmed = email_verified is not None and email_verified != "" and not _truthy_claim(email_verified)
    email_verified = _truthy_claim(email_verified)

    if not subject or not issuer:
        return ProvisionResult(user=None, error="missing_subject_or_issuer", error_flash="Invalid identity assertion.")

    username = _normalize_username(username, email, subject)

    user = User.query.filter_by(external_issuer=issuer, external_subject=subject).first()
    if not user and provider == "oidc":
        user = User.query.filter_by(oidc_issuer=issuer, oidc_sub=subject).first()

    if not user and email:
        existing_email_user = User.query.filter_by(email=email).first()
        if existing_email_user:
            if not sso_link_by_verified_email_enabled():
                return ProvisionResult(
                    user=None,
                    error="email_linking_disabled",
                    error_flash="No linked account was found for this identity. Ask an administrator to link SSO, or sign in with your existing account.",
                )
            if not email_verified:
                return ProvisionResult(
                    user=None,
                    error="email_not_verified",
                    error_flash="The identity provider did not confirm a verified email address.",
                )
            if _user_is_privileged(existing_email_user):
                return ProvisionResult(
                    user=None,
                    error="admin_email_link_refused",
                    error_flash="Administrator accounts cannot be linked automatically from SSO email.",
                )
            if _identity_already_bound(existing_email_user, issuer, subject):
                return ProvisionResult(
                    user=None,
                    error="identity_already_bound",
                    error_flash="This account is already linked to a different identity.",
                )
            user = existing_email_user

    created = False
    if not user:
        if current_app.config.get("DEMO_MODE"):
            return ProvisionResult(
                user=None,
                error="demo_mode_no_create",
                error_flash="Demo mode: only the demo account can be used. Please use the credentials on the login page.",
            )
        allow_self_register = ConfigManager.get_setting("allow_self_register", Config.ALLOW_SELF_REGISTER)
        if not allow_self_register:
            return ProvisionResult(
                user=None,
                error="self_registration_disabled",
                error_flash="User account does not exist and self-registration is disabled.",
            )
        username = _unique_username(username, subject)
        if is_username_reserved(username):
            return ProvisionResult(
                user=None,
                error="deleted_username_reserved",
                error_flash="User account does not exist and self-registration is disabled.",
            )

        role_name = "user"
        try:
            user = User(username=username, role=role_name, email=email, full_name=full_name)
            user.is_active = True
            user.auth_provider = provider
            user.external_issuer = issuer
            user.external_subject = subject
            if provider == "oidc":
                user.oidc_issuer = issuer
                user.oidc_sub = subject
            try:
                from app.models import Settings

                settings = Settings.get_settings()
                user.standard_hours_per_day = float(getattr(settings, "default_daily_working_hours", 8.0) or 8.0)
            except Exception:
                current_app.logger.debug("Could not apply default daily working hours for external user", exc_info=True)

            role_obj = Role.query.filter_by(name=role_name).first()
            if role_obj:
                user.roles.append(role_obj)

            db.session.add(user)
            if not safe_commit(f"{provider}_create_user", {"username": username, "email": email}):
                raise RuntimeError("db commit failed on user create")

            track_onboarding_started(
                user.id,
                {
                    "auth_method": provider,
                    "self_registered": True,
                    "is_admin": role_name == "admin",
                    "has_email": bool(email),
                },
            )
            created = True
        except Exception as e:
            current_app.logger.exception("Failed to create user from %s claims: %s", provider, e)
            return ProvisionResult(
                user=None,
                error="db_create_user_failed",
                error_flash="Could not create your account due to a database error.",
            )
    else:
        changed = False
        if getattr(user, "auth_provider", "local") != provider:
            user.auth_provider = provider
            changed = True
        if not user.external_issuer or not user.external_subject:
            user.external_issuer = issuer
            user.external_subject = subject
            changed = True
        if provider == "oidc" and (not user.oidc_issuer or not user.oidc_sub):
            user.oidc_issuer = issuer
            user.oidc_sub = subject
            changed = True
        # Never overwrite a linked user's email from an unverified or mismatched claim.
        if email_verified and email:
            if not user.email:
                user.email = email
                changed = True
            elif user.email != email:
                current_app.logger.info(
                    "Skipping SSO email overwrite for user_id=%s (claim does not match stored email)",
                    user.id,
                )
        if full_name and user.full_name != full_name:
            user.full_name = full_name
            changed = True
        if changed:
            if not safe_commit(f"{provider}_update_user", {"user_id": user.id}):
                current_app.logger.warning("DB commit failed updating user from %s; continuing", provider)

    try:
        if _apply_admin_mapping(
            user,
            # An address that the provider marks as unverified must never grant the admin role
            email=None if email_unconfirmed else email,
            groups=groups,
            admin_emails=admin_emails,
            admin_groups=admin_groups,
        ):
            if not safe_commit(f"{provider}_promote_admin", {"user_id": user.id}):
                current_app.logger.warning("DB commit failed promoting user to admin from %s; continuing", provider)
    except Exception:
        current_app.logger.warning("%s admin role mapping failed", provider, exc_info=True)

    return ProvisionResult(user=user, created=created)
