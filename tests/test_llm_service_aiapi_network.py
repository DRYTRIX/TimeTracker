"""AI API (aiapi.network) configuration and request handling for AI Helper."""

from unittest.mock import Mock

import pytest

from app.services import llm_service
from app.services.llm_service import HOSTED_PROVIDERS, PROVIDER_PRESETS, AIProviderConfig, AIServiceError, LLMService

pytestmark = [pytest.mark.unit]


def _aiapi_network(key="test-key"):
    preset = PROVIDER_PRESETS["aiapi_network"]
    return AIProviderConfig(
        enabled=True,
        provider="aiapi_network",
        base_url=preset["base_url"],
        model=preset["default_model"],
        api_key=key,
        api_key_set=bool(key),
        timeout_seconds=30,
        context_limit=40,
        system_prompt="",
    )


def test_aiapi_network_is_hosted_and_refuses_to_send_without_a_key(monkeypatch):
    post = Mock()
    monkeypatch.setattr(llm_service.requests, "post", post)
    assert "aiapi_network" in HOSTED_PROVIDERS
    with pytest.raises(AIServiceError) as exc:
        LLMService(_aiapi_network(key="")).test_connection()
    assert exc.value.code == "ai_missing_api_key"
    assert post.call_count == 0


@pytest.mark.parametrize("base_url", ["https://api.aiapi.network", "https://api.aiapi.network/v1/"])
def test_aiapi_network_posts_chat_completions_with_a_bearer_key(monkeypatch, base_url):
    config = _aiapi_network()
    config.base_url = base_url
    post = Mock()
    post.return_value.json.return_value = {"choices": [{"message": {"content": "pong"}}]}
    monkeypatch.setattr(llm_service.requests, "post", post)

    reply = LLMService(config).test_connection()

    assert reply["reply"] == "pong"
    url = post.call_args.args[0]
    sent = post.call_args.kwargs
    assert url == "https://api.aiapi.network/v1/chat/completions"
    assert sent["headers"]["Authorization"] == "Bearer test-key"
    assert sent["json"]["model"] == "gpt-6.1-terra"


@pytest.mark.parametrize(
    "provider,model,expected",
    [("aiapi_network", model, "none") for model in PROVIDER_PRESETS["aiapi_network"]["suggested_models"]]
    + [("aiapi_network", "another-model", None), ("openai", "gpt-6.1-terra", None)],
)
def test_thinking_is_off_only_for_the_suggested_aiapi_network_models(monkeypatch, provider, model, expected):
    config = _aiapi_network()
    config.provider, config.model = provider, model
    post = Mock()
    post.return_value.json.return_value = {"choices": [{"message": {"content": "pong"}}]}
    monkeypatch.setattr(llm_service.requests, "post", post)

    LLMService(config).test_connection()

    assert post.call_args.kwargs["json"].get("reasoning_effort") == expected


def test_aiapi_network_default_model_is_suggested():
    preset = PROVIDER_PRESETS["aiapi_network"]
    assert preset["default_model"] in preset["suggested_models"]
