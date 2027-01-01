"""Switching the AI Helper to or from AI API (aiapi.network) must not send another provider's API key."""

import pytest

from app import db
from app.models import Settings

pytestmark = [pytest.mark.integration]


@pytest.mark.parametrize(
    "old,new",
    [("openai", "aiapi_network"), ("aiapi_network", "openai"), ("martllm", "aiapi_network")],
)
@pytest.mark.parametrize("env_key", [False, True])
def test_switch_to_or_from_aiapi_network_keeps_the_stored_key(admin_authenticated_client, app, old, new, env_key):
    app.config.update(AI_API_KEY="environment-key" if env_key else "")
    with app.app_context():
        settings = Settings.get_settings()
        settings.ai_provider = old
        settings.set_secret("ai_api_key", "stored-key")
        db.session.commit()

    form = {"ai_provider": new, "ai_api_key": "", "timezone": "UTC"}
    if env_key:
        form["ai_clear_api_key"] = "on"
    response = admin_authenticated_client.post("/admin/settings", data=form)
    assert response.status_code == 302

    with app.app_context():
        saved = Settings.get_settings().get_ai_config(include_secrets=True)
        assert saved["provider"] == old, "the provider switch is refused"
        assert saved["api_key"] == "stored-key", "the stored key is neither moved nor dropped"
