"""Dynamic client registration for confidential clients (client_secret_post / client_secret_basic).

Claude on the web registers with a client secret because the server metadata advertises
client_secret_basic and client_secret_post. Registration used to accept only "none".
"""

from __future__ import annotations

import base64
import hashlib
from urllib.parse import parse_qs, urlparse

import pytest

from app import db
from app.models import OAuthApplication
from app.utils.api_auth import authenticate_token

CLAUDE_CALLBACK = "https://claude.ai/api/mcp/auth_callback"


def _pkce_pair():
    verifier = "dBjftJeZ4CVP-mB92K27uhbUJU1p1r_wW1gFWFOEjXk"
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def _register(client, **overrides):
    body = {
        "client_name": "Claude",
        "redirect_uris": [CLAUDE_CALLBACK],
        "grant_types": ["authorization_code", "refresh_token"],
        "response_types": ["code"],
        "token_endpoint_auth_method": "client_secret_post",
    }
    body.update(overrides)
    return client.post("/oauth/register", json=body)


@pytest.mark.parametrize("method", ["client_secret_post", "client_secret_basic"])
def test_confidential_registration_returns_secret_once(app, client, admin_user, method):
    resp = _register(client, token_endpoint_auth_method=method)
    assert resp.status_code == 201
    reg = resp.get_json()
    assert reg["token_endpoint_auth_method"] == method
    assert reg["client_secret"]
    assert reg["client_secret_expires_at"] == 0
    assert "read:time_entries" in reg["scope"]
    with app.app_context():
        rec = OAuthApplication.query.filter_by(client_id=reg["client_id"]).first()
        assert rec.is_confidential is True
        assert rec.client_secret_hash == OAuthApplication.hash_secret(reg["client_secret"])
        assert rec.client_secret_hash != reg["client_secret"]


def test_public_registration_unchanged(app, client, admin_user):
    resp = _register(client, token_endpoint_auth_method="none", redirect_uris=["http://127.0.0.1:8734/callback"])
    assert resp.status_code == 201
    reg = resp.get_json()
    assert reg["token_endpoint_auth_method"] == "none"
    assert "client_secret" not in reg
    with app.app_context():
        assert OAuthApplication.query.filter_by(client_id=reg["client_id"]).first().is_confidential is False


def test_missing_method_defaults_to_public(app, client, admin_user):
    body = {"client_name": "Cursor", "redirect_uris": ["http://127.0.0.1:9000/cb"]}
    resp = client.post("/oauth/register", json=body)
    assert resp.status_code == 201
    assert "client_secret" not in resp.get_json()


def test_unsupported_method_is_rejected(app, client, admin_user):
    resp = _register(client, token_endpoint_auth_method="private_key_jwt")
    assert resp.status_code == 400
    err = resp.get_json()
    assert err["error"] == "invalid_client_metadata"
    assert "client_secret_post" in err["error_description"]


def test_confidential_registration_still_checks_redirect_uri(app, client, admin_user):
    with app.app_context():
        before = OAuthApplication.query.count()
    resp = _register(client, redirect_uris=["https://evil.example/cb"])
    assert resp.status_code == 400
    assert resp.get_json()["error"] == "invalid_redirect_uri"
    with app.app_context():
        assert OAuthApplication.query.count() == before


def test_confidential_registration_never_grants_admin_scopes(app, client, admin_user):
    resp = _register(client, scope_preset="admin", scope="write:invoices read:time_entries")
    assert resp.status_code == 201
    scopes = resp.get_json()["scope"].split()
    assert "write:invoices" not in scopes
    assert "read:time_entries" in scopes


def test_confidential_client_full_flow(app, client, authenticated_client, admin_user, user):
    reg = _register(client).get_json()
    verifier, challenge = _pkce_pair()

    resp = authenticated_client.post(
        "/oauth/authorize",
        data={
            "decision": "approve",
            "client_id": reg["client_id"],
            "redirect_uri": CLAUDE_CALLBACK,
            "scope": "read:time_entries",
            "state": "s1",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        },
        follow_redirects=False,
    )
    assert resp.status_code in (302, 303)
    code = parse_qs(urlparse(resp.headers["Location"]).query)["code"][0]

    token_form = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": CLAUDE_CALLBACK,
        "code_verifier": verifier,
        "client_id": reg["client_id"],
    }
    wrong = authenticated_client.post("/oauth/token", data={**token_form, "client_secret": "not-the-secret"})
    assert wrong.status_code == 401

    ok = authenticated_client.post("/oauth/token", data={**token_form, "client_secret": reg["client_secret"]})
    assert ok.status_code == 200
    access = ok.get_json()["access_token"]
    with app.app_context():
        u, tok, err = authenticate_token(access)
        assert err is None
        assert u.id == user.id
        assert tok.has_scope("read:time_entries")
