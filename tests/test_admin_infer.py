"""Switching the AI Helper to or from Infer must not send another provider's API key."""

import pytest

from app import db
from app.models import Settings

pytestmark = [pytest.mark.integration]


@pytest.mark.parametrize(
    "old,new",
    [("openai", "infer"), ("infer", "openai"), ("cheaperinference", "infer")],
)
@pytest.mark.parametrize("env_key", [False, True])
def test_switch_does_not_reuse_key(admin_authenticated_client, app, old, new, env_key):
    app.config.update(AI_API_KEY="environment-key" if env_key else "")
    with app.app_context():
        settings = Settings.get_settings()
        settings.ai_provider = old
        settings.set_secret("ai_api_key", "stored-key")
        db.session.commit()

    data = {"ai_provider": new, "ai_api_key": "  ", "timezone": "UTC"}
    if env_key:
        data["ai_clear_api_key"] = "on"
    response = admin_authenticated_client.post("/admin/settings", data=data)
    assert response.status_code == 302

    with app.app_context():
        config = Settings.get_settings().get_ai_config(include_secrets=True)
        assert config["provider"] == old
        assert config["api_key"] == "stored-key"
