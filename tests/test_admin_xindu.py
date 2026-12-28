"""Selecting Xindu in Admin settings, UI exposure links, preset env isolation, and key switch guard."""

from pathlib import Path

import pytest

from app import db
from app.models import Settings

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.unit
def test_settings_template_exposes_xindu_option_pure_homepage_link_and_svg_logo():
    template_text = (REPO_ROOT / "app" / "templates" / "admin" / "settings.html").read_text(encoding="utf-8")
    svg_path = REPO_ROOT / "app" / "static" / "images" / "providers" / "xindu.svg"

    assert svg_path.is_file()
    svg_text = svg_path.read_text(encoding="utf-8")
    assert "<svg" in svg_text and "#F26322" in svg_text

    assert '<option value="xindu"' in template_text
    assert 'id="ai_xindu_signup_wrap"' in template_text
    assert 'href="https://xindu.xyz"' in template_text
    assert "https://xindu.xyz?" not in template_text
    assert "https://xindu.xyz/docs" not in template_text
    assert "images/providers/xindu.svg" in template_text
    assert (
        "xindu: { base_url: 'https://xindu.xyz/v1', "
        "models: ['deepseek-v3.2', 'gpt-5.4', 'gpt-5.4-mini', "
        "'claude-sonnet-4-6', 'claude-opus-4-6', 'gemini-2.5-pro', 'gemini-2.5-flash'], "
        "default_model: 'deepseek-v3.2' }"
    ) in template_text
    assert "aiXinduSignupWrap.classList.toggle('hidden', aiProviderSelect.value !== 'xindu');" in template_text


@pytest.mark.integration
def test_admin_offers_xindu_and_isolates_preset_defaults_from_ollama_env(admin_authenticated_client, app):
    app.config.update(
        AI_API_KEY="",
        AI_PROVIDER="ollama",
        AI_BASE_URL="http://ollama:11434",
        AI_MODEL="llama3.1",
    )
    page = admin_authenticated_client.get("/admin/settings").get_data(as_text=True)
    assert '<option value="xindu"' in page
    assert 'href="https://xindu.xyz"' in page
    assert "xindu: { base_url: 'https://xindu.xyz/v1'" in page

    form = {
        "ai_provider": "xindu",
        "ai_base_url": "",
        "ai_model": "",
        "ai_api_key": "xindu-key",
        "timezone": "UTC",
    }
    response = admin_authenticated_client.post("/admin/settings", data=form)
    assert response.status_code == 302

    with app.app_context():
        saved = Settings.get_settings().get_ai_config(include_secrets=True)
        assert saved["provider"] == "xindu"
        assert saved["base_url"] == "https://xindu.xyz/v1"
        assert saved["model"] == "deepseek-v3.2"
        assert saved["api_key"] == "xindu-key"


@pytest.mark.integration
@pytest.mark.parametrize(
    "old,new",
    [("openai", "xindu"), ("xindu", "openai"), ("xindu", "openai_compatible")],
)
@pytest.mark.parametrize("env_key", [False, True])
def test_switch_to_or_from_xindu_keeps_the_stored_key(admin_authenticated_client, app, old, new, env_key):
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


@pytest.mark.integration
def test_blank_model_keeps_following_the_env_model_of_the_same_provider(admin_authenticated_client, app):
    app.config.update(AI_PROVIDER="xindu", AI_BASE_URL="", AI_MODEL="gpt-5.4")
    form = {"ai_provider": "xindu", "ai_model": "", "ai_api_key": "xindu-key", "timezone": "UTC"}
    assert admin_authenticated_client.post("/admin/settings", data=form).status_code == 302

    with app.app_context():
        assert Settings.get_settings().get_ai_config()["model"] == "gpt-5.4"
