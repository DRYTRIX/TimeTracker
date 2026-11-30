"""HTTP mode of the MCP sidecar: the app that actually serves requests requires a Bearer token."""

from __future__ import annotations

from unittest.mock import patch

import pytest
from starlette.testclient import TestClient

pytestmark = [pytest.mark.unit]

INIT = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}},
}
HEADERS = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}


@pytest.fixture
def http_app(monkeypatch):
    from mcp_server import server

    monkeypatch.setenv("TIMETRACKER_BASE_URL", "https://tt.example")
    mcp = server.create_mcp(http_mode=True)
    try:
        yield server, mcp.streamable_http_app()
    finally:
        server.set_http_mode(False)


def test_streamable_http_app_builds_with_auth(http_app):
    """Regression: building the HTTP app must not crash (Starlette 1.x has no app.middleware)."""
    _, app = http_app
    assert any(m.cls.__name__ == "BearerAuthMiddleware" for m in app.user_middleware)


def test_missing_token_is_401_with_metadata_link(http_app):
    _, app = http_app
    with TestClient(app) as client:
        r = client.post("/mcp", json=INIT, headers=HEADERS)
    assert r.status_code == 401
    assert (
        'resource_metadata="https://tt.example/.well-known/oauth-protected-resource"' in r.headers["www-authenticate"]
    )


def test_metadata_link_uses_public_mcp_resource_url(http_app, monkeypatch):
    """The sidecar usually reaches the API on an internal URL; the link must be public."""
    _, app = http_app
    monkeypatch.setenv("TIMETRACKER_BASE_URL", "http://app:8080")
    monkeypatch.setenv("MCP_RESOURCE_URL", "https://tt.example/mcp")
    with TestClient(app) as client:
        r = client.post("/mcp", json=INIT, headers=HEADERS)
    assert r.status_code == 401
    assert (
        'resource_metadata="https://tt.example/.well-known/oauth-protected-resource"' in r.headers["www-authenticate"]
    )


def test_invalid_token_is_401(http_app):
    server, app = http_app
    with patch.object(server, "_whoami_cached", side_effect=RuntimeError("401 from API")):
        with TestClient(app) as client:
            r = client.post("/mcp", json=INIT, headers={**HEADERS, "Authorization": "Bearer tto_bad"})
    assert r.status_code == 401


def test_valid_token_reaches_mcp_and_is_bound_per_request(http_app):
    server, app = http_app
    seen = []

    real_set = server.set_api_token

    def spy(token):
        seen.append(token)
        real_set(token)

    with patch.object(server, "_whoami_cached", return_value={"user": {"id": 1}, "is_admin": False}):
        with patch.object(server, "set_api_token", side_effect=spy):
            with TestClient(app) as client:
                r = client.post("/mcp", json=INIT, headers={**HEADERS, "Authorization": "Bearer tto_good"})
    assert r.status_code == 200
    assert seen == ["tto_good", None]


def test_stdio_app_has_no_auth_middleware(monkeypatch):
    from mcp_server import server

    monkeypatch.setenv("TIMETRACKER_API_TOKEN", "tt_x")
    with patch.object(server, "whoami", return_value={"is_admin": False, "token_scopes": ["read:time_entries"]}):
        mcp = server.create_mcp(http_mode=False)
    app = mcp.streamable_http_app()
    assert not any(m.cls.__name__ == "BearerAuthMiddleware" for m in app.user_middleware)
