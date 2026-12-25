"""TrustedRouter configuration and request handling for AI Helper."""

from unittest.mock import Mock

import pytest

from app.services import llm_service
from app.services.llm_service import HOSTED_PROVIDERS, PROVIDER_PRESETS, AIProviderConfig, AIServiceError, LLMService

pytestmark = [pytest.mark.unit]


def _trustedrouter(key="tr-key"):
    preset = PROVIDER_PRESETS["trustedrouter"]
    return AIProviderConfig(
        enabled=True,
        provider="trustedrouter",
        base_url=preset["base_url"],
        model=preset["default_model"],
        api_key=key,
        api_key_set=bool(key),
        timeout_seconds=30,
        context_limit=40,
        system_prompt="",
    )


def test_trustedrouter_is_hosted_and_refuses_to_send_without_a_key(monkeypatch):
    post = Mock()
    monkeypatch.setattr(llm_service.requests, "post", post)
    assert "trustedrouter" in HOSTED_PROVIDERS
    with pytest.raises(AIServiceError) as exc:
        LLMService(_trustedrouter(key="")).test_connection()
    assert exc.value.code == "ai_missing_api_key"
    assert post.call_count == 0


@pytest.mark.parametrize("base_url", ["https://api.trustedrouter.com", "https://api.trustedrouter.com/v1/"])
def test_trustedrouter_posts_chat_completions_with_a_bearer_key(monkeypatch, base_url):
    config = _trustedrouter()
    config.base_url = base_url
    post = Mock()
    post.return_value.json.return_value = {"choices": [{"message": {"content": "pong"}}]}
    monkeypatch.setattr(llm_service.requests, "post", post)

    reply = LLMService(config).test_connection()

    assert reply["reply"] == "pong"
    url = post.call_args.args[0]
    sent = post.call_args.kwargs
    assert url == "https://api.trustedrouter.com/v1/chat/completions"
    assert sent["headers"]["Authorization"] == "Bearer tr-key"
    assert sent["headers"]["X-Title"] == "TimeTracker"
    assert sent["json"]["model"] == "deepseek/deepseek-v4-flash"


def test_trustedrouter_models_name_their_maker():
    preset = PROVIDER_PRESETS["trustedrouter"]
    assert preset["default_model"] in preset["suggested_models"]
    assert all("/" in model for model in preset["suggested_models"])
