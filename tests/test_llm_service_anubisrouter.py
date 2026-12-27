"""Anubis Router configuration and request handling for AI Helper."""

from unittest.mock import Mock

import pytest

from app.services import llm_service
from app.services.llm_service import HOSTED_PROVIDERS, PROVIDER_PRESETS, AIProviderConfig, AIServiceError, LLMService

pytestmark = [pytest.mark.unit]


def _anubisrouter(key="ar-key"):
    preset = PROVIDER_PRESETS["anubisrouter"]
    return AIProviderConfig(
        enabled=True,
        provider="anubisrouter",
        base_url=preset["base_url"],
        model=preset["default_model"],
        api_key=key,
        api_key_set=bool(key),
        timeout_seconds=30,
        context_limit=40,
        system_prompt="",
    )


def test_anubisrouter_is_hosted_and_refuses_to_send_without_a_key(monkeypatch):
    post = Mock()
    monkeypatch.setattr(llm_service.requests, "post", post)
    assert "anubisrouter" in HOSTED_PROVIDERS
    with pytest.raises(AIServiceError) as exc:
        LLMService(_anubisrouter(key="")).test_connection()
    assert exc.value.code == "ai_missing_api_key"
    assert post.call_count == 0


@pytest.mark.parametrize("base_url", ["https://api.anubisrouter.com", "https://api.anubisrouter.com/v1/"])
def test_anubisrouter_posts_chat_completions_with_a_bearer_key(monkeypatch, base_url):
    config = _anubisrouter()
    config.base_url = base_url
    post = Mock()
    post.return_value.json.return_value = {"choices": [{"message": {"content": "pong"}}]}
    monkeypatch.setattr(llm_service.requests, "post", post)

    reply = LLMService(config).test_connection()

    assert reply["reply"] == "pong"
    url = post.call_args.args[0]
    sent = post.call_args.kwargs
    assert url == "https://api.anubisrouter.com/v1/chat/completions"
    assert sent["headers"]["Authorization"] == "Bearer ar-key"
    assert sent["json"]["model"] == "deepseek/deepseek-v4.1-flash"


def test_anubisrouter_models_name_their_maker():
    preset = PROVIDER_PRESETS["anubisrouter"]
    assert preset["default_model"] in preset["suggested_models"]
    assert all("/" in model for model in preset["suggested_models"])
