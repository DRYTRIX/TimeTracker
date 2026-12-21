"""Infer configuration and request handling for AI Helper."""

from unittest.mock import Mock

import pytest

from app.services import llm_service
from app.services.llm_service import HOSTED_PROVIDERS, PROVIDER_PRESETS, AIProviderConfig, AIServiceError, LLMService

pytestmark = [pytest.mark.unit]


def _config(key="test-key"):
    preset = PROVIDER_PRESETS["infer"]
    return AIProviderConfig(
        enabled=True,
        provider="infer",
        base_url=preset["base_url"],
        model=preset["default_model"],
        api_key=key,
        api_key_set=bool(key),
        timeout_seconds=30,
        context_limit=40,
        system_prompt="",
    )


def test_infer_requires_a_key_before_sending(monkeypatch):
    post = Mock()
    monkeypatch.setattr(llm_service.requests, "post", post)
    assert "infer" in HOSTED_PROVIDERS
    with pytest.raises(AIServiceError) as exc:
        LLMService(_config(key="")).test_connection()
    assert exc.value.code == "ai_missing_api_key"
    post.assert_not_called()


@pytest.mark.parametrize("suffix", ["", "/", "/v1", "/v1/"])
def test_infer_connection(monkeypatch, suffix):
    config = _config()
    config.base_url += suffix
    post = Mock()
    post.return_value.json.return_value = {"choices": [{"message": {"content": "ok"}}]}
    monkeypatch.setattr(llm_service.requests, "post", post)

    result = LLMService(config).test_connection()

    assert result["reply"] == "ok"
    assert "api_key" not in result["provider"]
    post.assert_called_once()
    args, kwargs = post.call_args
    assert args[0] == "https://infer.flow7.org/v1/chat/completions"
    assert kwargs["headers"]["Authorization"] == "Bearer test-key"
    # The model ID, including its route suffix, is sent unchanged.
    assert kwargs["json"]["model"] == "infer/claude-opus-5-5:low-cost"
    assert config.model in PROVIDER_PRESETS[config.provider]["suggested_models"]


def test_infer_suggested_models_use_the_route_form():
    for model in PROVIDER_PRESETS["infer"]["suggested_models"]:
        assert model.startswith("infer/")
        assert model.rsplit(":", 1)[1] in {"low-cost", "balanced", "stable", "official"}
