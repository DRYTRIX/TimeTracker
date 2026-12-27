"""Selecting GMI Cloud in Admin settings, and keeping stored API keys with their provider."""

import pytest

from app import db
from app.models import Settings

pytestmark = [pytest.mark.integration]


def test_admin_offers_gmicloud_and_fills_its_endpoint(admin_authenticated_client, app):
    app.config.update(AI_API_KEY="")
    page = admin_authenticated_client.get("/admin/settings").get_data(as_text=True)
    assert '<option value="gmicloud"' in page
    assert "gmicloud: { base_url: 'https://api.gmi-serving.com'" in page

    form = {"ai_provider": "gmicloud", "ai_base_url": "", "ai_api_key": "gmi-key", "timezone": "UTC"}
    response = admin_authenticated_client.post("/admin/settings", data=form)
    assert response.status_code == 302

    with app.app_context():
        saved = Settings.get_settings().get_ai_config(include_secrets=True)
        assert saved["provider"] == "gmicloud"
        assert saved["base_url"] == "https://api.gmi-serving.com"
        assert saved["api_key"] == "gmi-key"


@pytest.mark.parametrize(
    "old,new",
    [("openai", "gmicloud"), ("gmicloud", "openai"), ("gmicloud", "openai_compatible")],
)
@pytest.mark.parametrize("env_key", [False, True])
def test_switch_to_or_from_gmicloud_keeps_the_stored_key(admin_authenticated_client, app, old, new, env_key):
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
