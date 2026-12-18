"""Atlas Cloud provider for the AI helper: named preset and OpenAI-compatible request shape."""

import pytest

from app.services import llm_service
from app.services.llm_service import HOSTED_PROVIDERS, NAMED_PROVIDERS, PROVIDER_PRESETS, AIProviderConfig, LLMService

pytestmark = [pytest.mark.unit]


def _config(**overrides):
    values = {
        "enabled": True,
        "provider": "atlascloud",
        "base_url": PROVIDER_PRESETS["atlascloud"]["base_url"],
        "model": PROVIDER_PRESETS["atlascloud"]["default_model"],
        "api_key": "test-key",
        "api_key_set": True,
        "timeout_seconds": 30,
        "context_limit": 40,
        "system_prompt": "",
    }
    values.update(overrides)
    return AIProviderConfig(**values)


def test_atlascloud_is_a_named_hosted_provider():
    preset = PROVIDER_PRESETS["atlascloud"]
    assert "atlascloud" in NAMED_PROVIDERS
    assert "atlascloud" in HOSTED_PROVIDERS
    assert preset["base_url"] == "https://api.atlascloud.ai"
    assert preset["default_model"] in preset["suggested_models"]


def test_chat_request_uses_bearer_auth_and_v1_chat_path(monkeypatch):
    calls = []

    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"choices": [{"message": {"content": "ok"}}]}

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        return FakeResponse()

    monkeypatch.setattr(llm_service.requests, "post", fake_post)

    result = LLMService(_config())._chat_completion([{"role": "user", "content": "hi"}], max_tokens=8)

    assert result["content"] == "ok"
    url, kwargs = calls[0]
    assert url == "https://api.atlascloud.ai/v1/chat/completions"
    assert kwargs["headers"]["Authorization"] == "Bearer test-key"
    assert kwargs["json"]["model"] == "deepseek-ai/deepseek-v4.1-flash"
    assert kwargs["json"]["max_tokens"] == 8
