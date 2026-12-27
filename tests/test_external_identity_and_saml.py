"""External identity provisioning + SAML login route."""

from __future__ import annotations

import sys
from unittest.mock import MagicMock, patch

from app import db
from app.models import User
from app.services.external_identity_service import provision_external_user
from app.utils.config_manager import ConfigManager


def test_provision_external_user_creates(app, monkeypatch):
    monkeypatch.setitem(app.config, "DEMO_MODE", False)
    with app.app_context():
        monkeypatch.setattr(
            ConfigManager,
            "get_setting",
            staticmethod(lambda key, default=None: True if key == "allow_self_register" else default),
        )
        result = provision_external_user(
            provider="saml",
            subject="saml-sub-1",
            issuer="https://idp.example/metadata",
            email="saml.user@example.com",
            full_name="SAML User",
        )
        assert result.error is None
        assert result.user is not None
        assert result.created is True
        assert result.user.auth_provider == "saml"
        assert result.user.external_subject == "saml-sub-1"
        assert result.user.external_issuer == "https://idp.example/metadata"
        assert result.user.email == "saml.user@example.com"


def test_provision_external_user_refuses_email_fallback_by_default(app, user, monkeypatch):
    monkeypatch.setitem(app.config, "DEMO_MODE", False)
    monkeypatch.setitem(app.config, "SSO_LINK_BY_VERIFIED_EMAIL", False)
    with app.app_context():
        u = User.query.filter_by(username=user.username).first()
        assert u is not None
        u.email = "linkme@example.com"
        db.session.commit()

        result = provision_external_user(
            provider="oidc",
            subject="oidc-sub-99",
            issuer="https://issuer.example",
            email="linkme@example.com",
            full_name="Linked",
            email_verified=True,
        )
        assert result.user is None
        assert result.error == "email_linking_disabled"
        refreshed = User.query.filter_by(id=u.id).first()
        assert refreshed.oidc_sub is None
        assert refreshed.external_subject is None


def test_provision_external_user_refuses_username_match(app, user, monkeypatch):
    monkeypatch.setitem(app.config, "DEMO_MODE", False)
    monkeypatch.setattr(
        ConfigManager,
        "get_setting",
        staticmethod(lambda key, default=None: False if key == "allow_self_register" else default),
    )
    with app.app_context():
        result = provision_external_user(
            provider="oidc",
            subject="oidc-sub-username",
            issuer="https://issuer.example",
            email="other@example.com",
            username=user.username,
        )
        assert result.user is None
        assert result.error == "self_registration_disabled"


def test_provision_external_user_links_verified_email_when_enabled(app, user, monkeypatch):
    monkeypatch.setitem(app.config, "DEMO_MODE", False)
    monkeypatch.setitem(app.config, "SSO_LINK_BY_VERIFIED_EMAIL", True)
    with app.app_context():
        u = User.query.filter_by(username=user.username).first()
        u.email = "linkme@example.com"
        u.role = "user"
        db.session.commit()

        result = provision_external_user(
            provider="oidc",
            subject="oidc-sub-99",
            issuer="https://issuer.example",
            email="linkme@example.com",
            full_name="Linked",
            email_verified=True,
        )
        assert result.error is None, result.error
        assert result.user is not None
        assert result.created is False
        assert result.user.id == u.id
        assert result.user.oidc_sub == "oidc-sub-99"
        assert result.user.external_subject == "oidc-sub-99"


def test_provision_external_user_never_auto_links_admin(app, admin_user, monkeypatch):
    monkeypatch.setitem(app.config, "DEMO_MODE", False)
    monkeypatch.setitem(app.config, "SSO_LINK_BY_VERIFIED_EMAIL", True)
    with app.app_context():
        admin = User.query.filter_by(id=admin_user.id).first()
        admin.email = "admin-link@example.com"
        db.session.commit()
        result = provision_external_user(
            provider="oidc",
            subject="oidc-admin-sub",
            issuer="https://issuer.example",
            email="admin-link@example.com",
            email_verified=True,
        )
        assert result.user is None
        assert result.error == "admin_email_link_refused"


def test_saml_login_redirects_when_configured(client, app, monkeypatch):
    monkeypatch.setitem(app.config, "SAML_ENABLED", True)
    monkeypatch.setitem(app.config, "AUTH_METHOD", "saml")
    monkeypatch.setitem(app.config, "SAML_IDP_SSO_URL", "https://idp.example/sso")
    monkeypatch.setitem(app.config, "SAML_IDP_ENTITY_ID", "https://idp.example/metadata")
    monkeypatch.setitem(app.config, "SAML_IDP_X509_CERT", "MIIB")

    class FakeAuth:
        def __init__(self, *a, **k):
            pass

        def login(self, return_to=None):
            return "https://idp.example/sso?SAMLRequest=abc"

        def get_last_request_id(self):
            return "req-123"

    fake_auth_mod = MagicMock()
    fake_auth_mod.OneLogin_Saml2_Auth = FakeAuth
    modules = {
        "onelogin": MagicMock(),
        "onelogin.saml2": MagicMock(),
        "onelogin.saml2.auth": fake_auth_mod,
        "onelogin.saml2.settings": MagicMock(),
        "onelogin.saml2.utils": MagicMock(),
    }
    with patch.dict(sys.modules, modules):
        resp = client.get("/auth/saml/login", follow_redirects=False)
    assert resp.status_code in (302, 303)
    assert "idp.example" in resp.headers.get("Location", "")
    with client.session_transaction() as sess:
        assert sess.get("saml_authn_request_id") == "req-123"


def _saml_modules(fake_auth_cls):
    fake_auth_mod = MagicMock()
    fake_auth_mod.OneLogin_Saml2_Auth = fake_auth_cls
    return {
        "onelogin": MagicMock(),
        "onelogin.saml2": MagicMock(),
        "onelogin.saml2.auth": fake_auth_mod,
        "onelogin.saml2.settings": MagicMock(),
        "onelogin.saml2.utils": MagicMock(),
    }


def test_saml_acs_requires_matching_authn_request(client, app, monkeypatch):
    monkeypatch.setitem(app.config, "SAML_ENABLED", True)
    monkeypatch.setitem(app.config, "AUTH_METHOD", "saml")
    monkeypatch.setitem(app.config, "SAML_ALLOW_IDP_INITIATED", False)
    monkeypatch.setitem(app.config, "SAML_IDP_SSO_URL", "https://idp.example/sso")
    monkeypatch.setitem(app.config, "SAML_IDP_ENTITY_ID", "https://idp.example/metadata")
    monkeypatch.setitem(app.config, "SAML_IDP_X509_CERT", "MIIB")

    class FakeAuth:
        def __init__(self, *a, **k):
            pass

        def process_response(self, request_id=None):
            raise AssertionError("ACS must not process an unbound response")

        def get_errors(self):
            return []

        def is_authenticated(self):
            return False

    with patch.dict(sys.modules, _saml_modules(FakeAuth)):
        resp = client.post("/auth/saml/acs", data={"SAMLResponse": "abc"}, follow_redirects=False)
    assert resp.status_code in (302, 303)
    assert "/login" in (resp.headers.get("Location") or "")


def test_oidc_callback_refuses_userinfo_only_login(client, app):
    class DummyOidcClient:
        def authorize_access_token(self):
            return {"access_token": "tok"}

        def userinfo(self, token=None):
            return {"iss": "https://idp.example.com", "sub": "sub-userinfo", "email": "x@example.com"}

        def parse_id_token(self, token, nonce=None):
            return None

    with app.app_context():
        app.config["AUTH_METHOD"] = "oidc"
        with patch("app.routes.auth.oauth") as mock_oauth:
            mock_oauth.create_client.return_value = DummyOidcClient()
            resp = client.get("/auth/oidc/callback", follow_redirects=False)
    assert resp.status_code == 302
    assert "/login" in (resp.headers.get("Location") or "")


def test_oidc_sso_honors_two_factor(client, app, user):
    with app.app_context():
        from app.models import User

        u = User.query.filter_by(id=user.id).first()
        u.two_factor_enabled = True
        u.oidc_issuer = "https://idp.example.com"
        u.oidc_sub = "sub-2fa"
        u.external_issuer = "https://idp.example.com"
        u.external_subject = "sub-2fa"
        db.session.commit()

    class DummyOidcClient:
        def authorize_access_token(self):
            return {
                "id_token": "tok",
                "userinfo": {
                    "iss": "https://idp.example.com",
                    "sub": "sub-2fa",
                    "preferred_username": user.username,
                    "email": user.email,
                },
            }

        def userinfo(self, token=None):
            return {}

        def parse_id_token(self, token, nonce=None):
            return token.get("userinfo", {})

    with app.app_context():
        app.config["AUTH_METHOD"] = "oidc"
        with patch("app.routes.auth.oauth") as mock_oauth:
            mock_oauth.create_client.return_value = DummyOidcClient()
            resp = client.get("/auth/oidc/callback", follow_redirects=False)
    assert resp.status_code == 302
    assert "/login/2fa" in (resp.headers.get("Location") or "")


def test_saml_login_cookie_survives_cross_site_post_and_is_single_use(app):
    """The session cookie is SameSite=Lax, so the ACS POST only carries the login cookie."""
    from flask import make_response

    from app.routes.auth_saml import _LOGIN_COOKIE, _pop_login_request, _set_login_cookie

    with app.test_request_context("/auth/saml/login", base_url="https://tt.example"):
        resp = make_response("")
        _set_login_cookie(resp, "req-cookie", "/projects")
        header = resp.headers["Set-Cookie"]
    assert "SameSite=None" in header and "Secure" in header and "HttpOnly" in header
    value = header.split(";", 1)[0].split("=", 1)[1]

    def acs(cookie):
        with app.test_request_context("/auth/saml/acs", method="POST", headers={"Cookie": f"{_LOGIN_COOKIE}={cookie}"}):
            return _pop_login_request()

    assert acs(value + "x") == (None, None)
    assert acs(value) == ("req-cookie", "/projects")
    assert acs(value) == (None, None)
