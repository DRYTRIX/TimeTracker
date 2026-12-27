"""SAML 2.0 SP routes (login, ACS, metadata).

See docs/design/SAML_SCIM.md. Uses python3-saml (onelogin.saml2) when installed.
"""

from __future__ import annotations

from flask import Blueprint, after_this_request, current_app, flash, redirect, request, session, url_for
from flask_babel import gettext as _
from itsdangerous import BadSignature, URLSafeTimedSerializer

from app import csrf
from app.config import Config
from app.services.external_identity_service import provision_external_user
from app.utils.auth_method import auth_includes_saml
from app.utils.cache import get_cache

auth_saml_bp = Blueprint("auth_saml", __name__)

_LOGIN_COOKIE = "tt_saml_login"
_LOGIN_COOKIE_MAX_AGE = 600


def _login_cookie_serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.secret_key, salt="saml-login-request")


def _set_login_cookie(response, request_id: str, next_page: str | None) -> None:
    """Bind the AuthnRequest to this browser.

    The IdP answers with a cross-site POST. The session cookie is SameSite=Lax and is not
    sent with it, so the request ID needs its own SameSite=None cookie. Browsers accept
    that only together with Secure; on plain HTTP the attribute is left out.
    """
    secure = bool(current_app.config.get("SESSION_COOKIE_SECURE")) or request.is_secure
    response.set_cookie(
        _LOGIN_COOKIE,
        _login_cookie_serializer().dumps({"id": request_id, "next": next_page}),
        max_age=_LOGIN_COOKIE_MAX_AGE,
        path="/auth/saml",
        httponly=True,
        secure=secure,
        samesite="None" if secure else None,
    )


def _pop_login_request() -> tuple[str | None, str | None]:
    """Return (request ID, next page) of the login this browser started, once."""
    session_id = session.pop("saml_authn_request_id", None)
    session_next = session.pop("saml_next", None)
    request_id, next_page = session_id, session_next
    raw = request.cookies.get(_LOGIN_COOKIE)
    if raw:
        try:
            data = _login_cookie_serializer().loads(raw, max_age=_LOGIN_COOKIE_MAX_AGE)
            request_id, next_page = data.get("id"), data.get("next")
        except BadSignature:
            current_app.logger.warning("SAML ACS: invalid or expired login cookie")
    if request_id:
        cache = get_cache()
        used_key = f"saml:request:{request_id}"
        if cache.get(used_key):
            return None, None
        cache.set(used_key, True, ttl=_LOGIN_COOKIE_MAX_AGE)
    return request_id, next_page


def _saml_enabled() -> bool:
    if current_app.config.get("SAML_ENABLED"):
        return True
    auth_method = current_app.config.get("AUTH_METHOD", "local")
    return auth_includes_saml(auth_method)


def _saml_settings() -> dict:
    """Build OneLogin python3-saml settings dict from app config."""
    base = (current_app.config.get("APP_URL") or request.url_root or "").rstrip("/")
    sp_entity = current_app.config.get("SAML_SP_ENTITY_ID") or f"{base}/auth/saml/metadata"
    acs_url = current_app.config.get("SAML_SP_ACS_URL") or f"{base}/auth/saml/acs"
    idp_entity = current_app.config.get("SAML_IDP_ENTITY_ID") or ""
    idp_sso = current_app.config.get("SAML_IDP_SSO_URL") or ""
    idp_x509 = current_app.config.get("SAML_IDP_X509_CERT") or ""

    return {
        "strict": True,
        "debug": bool(current_app.debug),
        "sp": {
            "entityId": sp_entity,
            "assertionConsumerService": {
                "url": acs_url,
                "binding": "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-POST",
            },
            "NameIDFormat": "urn:oasis:names:tc:SAML:1.1:nameid-format:emailAddress",
            "x509cert": current_app.config.get("SAML_SP_X509_CERT") or "",
            "privateKey": current_app.config.get("SAML_SP_PRIVATE_KEY") or "",
        },
        "idp": {
            "entityId": idp_entity,
            "singleSignOnService": {
                "url": idp_sso,
                "binding": "urn:oasis:names:tc:SAML:2.0:bindings:HTTP-Redirect",
            },
            "x509cert": idp_x509,
        },
        "security": {
            "wantAssertionsSigned": current_app.config.get("SAML_WANT_ASSERTIONS_SIGNED", True),
            "wantMessagesSigned": False,
            "requestedAuthnContext": False,
            "logoutRequestSigned": False,
            "logoutResponseSigned": False,
            "metadataValidUntil": None,
            "metadataCacheDuration": None,
            "signMetadata": False,
            "digestAlgorithm": "http://www.w3.org/2001/04/xmlenc#sha256",
            "signatureAlgorithm": "http://www.w3.org/2001/04/xmldsig-more#rsa-sha256",
            "rejection_skew": int(current_app.config.get("SAML_CLOCK_SKEW_SECONDS") or 120),
        },
    }


def _prepare_saml_request() -> dict:
    url_data = request.host_url.rstrip("/")
    return {
        "https": "on" if request.scheme == "https" else "off",
        "http_host": request.host,
        "script_name": request.path,
        "server_port": request.environ.get("SERVER_PORT"),
        "get_data": request.args.copy(),
        "post_data": request.form.copy(),
    }


@auth_saml_bp.route("/auth/saml/login", methods=["GET"])
def saml_login():
    if not _saml_enabled():
        flash(_("SAML SSO is not enabled."), "error")
        return redirect(url_for("auth.login"))

    idp_sso = current_app.config.get("SAML_IDP_SSO_URL") or ""
    if not idp_sso:
        flash(_("SAML IdP is not configured."), "error")
        return redirect(url_for("auth.login"))

    try:
        from onelogin.saml2.auth import OneLogin_Saml2_Auth
    except ImportError:
        current_app.logger.error("python3-saml is not installed")
        flash(_("SAML support is not installed on this server."), "error")
        return redirect(url_for("auth.login"))

    req = _prepare_saml_request()
    auth = OneLogin_Saml2_Auth(req, _saml_settings())
    return_to = request.args.get("next") or url_for("main.dashboard", _external=True)
    redirect_url = auth.login(return_to=return_to)
    request_id = None
    try:
        request_id = auth.get_last_request_id()
    except Exception:
        request_id = None
    response = redirect(redirect_url)
    if request_id:
        session["saml_authn_request_id"] = request_id
        session["saml_next"] = return_to
        _set_login_cookie(response, request_id, return_to)
    return response


@auth_saml_bp.route("/auth/saml/acs", methods=["POST"])
@csrf.exempt
def saml_acs():
    if not _saml_enabled():
        flash(_("SAML SSO is not enabled."), "error")
        return redirect(url_for("auth.login"))

    try:
        from onelogin.saml2.auth import OneLogin_Saml2_Auth
    except ImportError:
        flash(_("SAML support is not installed on this server."), "error")
        return redirect(url_for("auth.login"))

    req = _prepare_saml_request()
    auth = OneLogin_Saml2_Auth(req, _saml_settings())
    request_id, next_page = _pop_login_request()

    @after_this_request
    def _clear_login_cookie(response):
        response.delete_cookie(_LOGIN_COOKIE, path="/auth/saml")
        return response

    allow_idp_initiated = bool(
        current_app.config.get("SAML_ALLOW_IDP_INITIATED", getattr(Config, "SAML_ALLOW_IDP_INITIATED", False))
    )
    if request_id:
        auth.process_response(request_id=request_id)
    elif allow_idp_initiated:
        auth.process_response()
    else:
        current_app.logger.warning("SAML ACS refused: missing AuthnRequest binding")
        flash(_("SAML authentication failed."), "error")
        return redirect(url_for("auth.login"))
    errors = auth.get_errors()
    if errors:
        current_app.logger.warning("SAML ACS errors: %s reason=%s", errors, auth.get_last_error_reason())
        flash(_("SAML authentication failed."), "error")
        return redirect(url_for("auth.login"))
    if not auth.is_authenticated():
        flash(_("SAML authentication failed."), "error")
        return redirect(url_for("auth.login"))

    assertion_id = None
    try:
        assertion_id = auth.get_last_assertion_id()
    except Exception:
        assertion_id = None
    if assertion_id:
        cache = get_cache()
        replay_key = f"saml:assertion:{assertion_id}"
        if cache.get(replay_key):
            current_app.logger.warning("SAML ACS refused replayed assertion id=%s", assertion_id)
            flash(_("SAML authentication failed."), "error")
            return redirect(url_for("auth.login"))
        ttl = 600 + int(current_app.config.get("SAML_CLOCK_SKEW_SECONDS") or 120)
        cache.set(replay_key, True, ttl=ttl)

    attributes = auth.get_attributes() or {}
    nameid = auth.get_nameid() or ""
    issuer = (
        (current_app.config.get("SAML_IDP_ENTITY_ID") or auth.get_issuers() or [""])[0]
        if hasattr(auth, "get_issuers")
        else (current_app.config.get("SAML_IDP_ENTITY_ID") or "")
    )
    try:
        issuers = auth.get_issuers() or []
        if issuers:
            issuer = issuers[0]
    except Exception:
        pass
    issuer = issuer or current_app.config.get("SAML_IDP_ENTITY_ID") or "saml"

    def _attr(keys):
        for k in keys:
            vals = attributes.get(k)
            if isinstance(vals, list) and vals:
                return vals[0]
            if isinstance(vals, str) and vals:
                return vals
        return None

    email = (
        _attr(["email", "mail", "Email", "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress"])
        or nameid
        or ""
    ).strip().lower() or None
    email_verified_raw = _attr(
        [
            "emailVerified",
            "email_verified",
            "EmailVerified",
            "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailverified",
        ]
    )
    given = _attr(["givenName", "firstName", "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/givenname"]) or ""
    family = _attr(["sn", "surname", "lastName", "http://schemas.xmlsoap.org/ws/2005/05/identity/claims/surname"]) or ""
    display = _attr(["displayName", "cn", "http://schemas.microsoft.com/identity/claims/displayname"]) or ""
    full_name = display or (" ".join(p for p in [given, family] if p).strip() or None)
    groups_raw = attributes.get("memberOf") or attributes.get("groups") or []
    if isinstance(groups_raw, str):
        groups = [groups_raw]
    else:
        groups = list(groups_raw or [])

    subject = nameid or email or ""
    admin_emails = current_app.config.get("SAML_ADMIN_EMAILS") or getattr(Config, "OIDC_ADMIN_EMAILS", []) or []
    admin_group = current_app.config.get("SAML_ADMIN_GROUP")

    provision = provision_external_user(
        provider="saml",
        subject=subject,
        issuer=issuer,
        email=email,
        full_name=full_name,
        groups=groups,
        admin_emails=admin_emails,
        admin_groups=[admin_group] if admin_group else None,
        email_verified=email_verified_raw,
    )
    if not provision.user:
        flash(_(provision.error_flash or "Could not provision user from SAML."), "error")
        return redirect(url_for("auth.login"))

    user = provision.user
    if not user.is_active:
        flash(_("Account is disabled. Please contact an administrator."), "error")
        return redirect(url_for("auth.login"))

    if provision.created:
        flash(_("Welcome! Your account has been created."), "success")

    session["auth_provider"] = "saml"
    from app.routes.auth import _finalize_login_after_verification

    next_page = next_page or request.args.get("RelayState") or request.form.get("RelayState")
    return _finalize_login_after_verification(user, log_auth_method="saml", next_page=next_page)


@auth_saml_bp.route("/auth/saml/metadata", methods=["GET"])
def saml_metadata():
    if not _saml_enabled():
        return "SAML not enabled", 404
    try:
        from onelogin.saml2.auth import OneLogin_Saml2_Auth
        from onelogin.saml2.settings import OneLogin_Saml2_Settings
    except ImportError:
        return "python3-saml not installed", 501

    settings = OneLogin_Saml2_Settings(settings=_saml_settings(), sp_validation_only=True)
    metadata = settings.get_sp_metadata()
    errors = settings.validate_metadata(metadata)
    if errors:
        current_app.logger.warning("SAML metadata validation errors: %s", errors)
    return metadata, 200, {"Content-Type": "application/xml"}
