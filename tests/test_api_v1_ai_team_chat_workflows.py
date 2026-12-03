"""Smoke tests for API v1 AI, team chat, and workflows blueprints."""

import pytest

from app import db
from app.models import ApiToken

pytestmark = [pytest.mark.unit]


def _auth(plain_token: str) -> dict:
    return {"Authorization": f"Bearer {plain_token}"}


@pytest.mark.unit
def test_ai_context_preview_requires_scope(client_with_token, api_token):
    _token_model, plain_token = api_token
    response = client_with_token.get("/api/v1/ai/context-preview", headers=_auth(plain_token))
    # Default fixture scopes omit read:ai
    assert response.status_code in (403, 401)


@pytest.mark.unit
def test_ai_context_preview_disabled_or_ok(app, user, client):
    with app.app_context():
        token, plain = ApiToken.create_token(
            user_id=user.id,
            name="AI read token",
            scopes="read:ai",
            expires_days=1,
        )
        db.session.add(token)
        db.session.commit()

    response = client.get("/api/v1/ai/context-preview", headers=_auth(plain))
    # AI helper is typically off in tests → 503; if enabled, 200
    assert response.status_code in (200, 503)
    payload = response.get_json()
    assert payload is not None
    if response.status_code == 503:
        assert payload.get("error_code") == "ai_disabled"


@pytest.mark.unit
def test_team_chat_list_channels(client_with_token, api_token):
    _token_model, plain_token = api_token
    response = client_with_token.get("/api/v1/team-chat/channels", headers=_auth(plain_token))
    assert response.status_code == 200
    data = response.get_json()
    assert "channels" in data
    assert isinstance(data["channels"], list)


@pytest.mark.unit
def test_workflows_list_templates(client_with_token, api_token):
    _token_model, plain_token = api_token
    response = client_with_token.get("/api/v1/workflows/templates", headers=_auth(plain_token))
    assert response.status_code == 200
    data = response.get_json()
    assert "templates" in data
    assert isinstance(data["templates"], list)


@pytest.mark.unit
def test_workflows_list_executions(client_with_token, api_token):
    _token_model, plain_token = api_token
    response = client_with_token.get("/api/v1/workflows/executions", headers=_auth(plain_token))
    assert response.status_code == 200
    data = response.get_json()
    assert "executions" in data
    assert isinstance(data["executions"], list)
