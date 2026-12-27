"""Xindu preset configuration and OpenAI-compatible HTTP hardening for AI Helper."""

from unittest.mock import Mock

import pytest
import requests

from app.services import llm_service
from app.services.llm_service import (
    HOSTED_PROVIDERS,
    NAMED_PROVIDERS,
    PROVIDER_PRESETS,
    AIProviderConfig,
    AIServiceError,
    LLMService,
)

pytestmark = [pytest.mark.unit]

EXPECTED_XINDU_MODELS = [
    "deepseek-v3.2",
    "gpt-5.4",
    "gpt-5.4-mini",
    "claude-sonnet-4-6",
    "claude-opus-4-6",
    "gemini-2.5-pro",
    "gemini-2.5-flash",
]


def _xindu(base_url=None, key="sk-xindu-test", model=None):
    preset = PROVIDER_PRESETS["xindu"]
    return AIProviderConfig(
        enabled=True,
        provider="xindu",
        base_url=preset["base_url"] if base_url is None else base_url,
        model=preset["default_model"] if model is None else model,
        api_key=key,
        api_key_set=bool(key),
        timeout_seconds=10,
        context_limit=40,
        system_prompt="",
    )


def test_xindu_preset_metadata_and_verified_models():
    assert "xindu" in NAMED_PROVIDERS
    assert "xindu" in HOSTED_PROVIDERS
    preset = PROVIDER_PRESETS["xindu"]
    assert preset["base_url"] == "https://xindu.xyz/v1"
    assert preset["default_model"] == "deepseek-v3.2"
    assert preset["suggested_models"] == EXPECTED_XINDU_MODELS
    assert _xindu().chat_completions_url() == "https://xindu.xyz/v1/chat/completions"


@pytest.mark.parametrize(
    "raw_base_url",
    [
        "https://xindu.xyz",
        "https://xindu.xyz/",
        "https://xindu.xyz/v1",
        "https://xindu.xyz/v1/",
        "https://xindu.xyz/v1/chat/completions",
        "https://xindu.xyz/v1/chat/completions/",
        "  https://xindu.xyz/v1/  ",
    ],
)
def test_chat_completions_url_normalizes_base_and_full_endpoint(monkeypatch, raw_base_url):
    post = Mock()
    post.return_value.json.return_value = {"choices": [{"message": {"content": "connected"}}]}
    monkeypatch.setattr(llm_service.requests, "post", post)

    result = LLMService(_xindu(base_url=raw_base_url, key="  Bearer sk-xindu-key\r\n ")).test_connection()

    assert result["ok"] is True
    assert result["reply"] == "connected"
    assert "api_key" not in result["provider"]
    post.assert_called_once()
    args, kwargs = post.call_args
    assert args[0] == "https://xindu.xyz/v1/chat/completions"
    assert kwargs["headers"]["Authorization"] == "Bearer sk-xindu-key"
    assert kwargs["json"]["model"] == "deepseek-v3.2"


@pytest.mark.parametrize("bad_url", ["", "   ", "file:///etc/passwd", "ftp://xindu.xyz/v1", "xindu.xyz/v1"])
def test_chat_completions_url_rejects_missing_or_non_http_schemes(bad_url):
    with pytest.raises(AIServiceError) as exc:
        _xindu(base_url=bad_url).chat_completions_url()
    assert exc.value.code == "ai_not_configured"
    assert exc.value.status_code == 400


@pytest.mark.parametrize("blank_key", ["", "   ", "\r\n", "Bearer   "])
def test_xindu_refuses_to_send_without_usable_key(monkeypatch, blank_key):
    post = Mock()
    monkeypatch.setattr(llm_service.requests, "post", post)

    with pytest.raises(AIServiceError) as exc:
        LLMService(_xindu(key=blank_key)).test_connection()

    assert exc.value.code == "ai_missing_api_key"
    post.assert_not_called()


def test_xindu_rejected_http_401_is_reported(monkeypatch):
    resp = Mock()
    resp.status_code = 401
    http_err = requests.HTTPError("401 Unauthorized", response=resp)
    resp.raise_for_status.side_effect = http_err
    monkeypatch.setattr(llm_service.requests, "post", Mock(return_value=resp))

    with pytest.raises(AIServiceError) as exc:
        LLMService(_xindu()).test_connection()

    assert exc.value.code == "ai_provider_error"
    assert exc.value.status_code == 401


@pytest.mark.parametrize(
    "error_body",
    [
        {"error": {"message": "Invalid API key", "code": "invalid_api_key"}},
        {"error": "Quota exhausted"},
    ],
)
def test_http_200_error_envelope_raises_provider_error_instead_of_false_ok(monkeypatch, error_body):
    post = Mock()
    post.return_value.json.return_value = error_body
    monkeypatch.setattr(llm_service.requests, "post", post)

    with pytest.raises(AIServiceError) as exc:
        LLMService(_xindu()).test_connection()

    assert exc.value.code == "ai_provider_error"
    assert exc.value.status_code == 502


@pytest.mark.parametrize("malformed_body", [[], ["unexpected"], "plain string", 123, None])
def test_non_object_json_payload_raises_invalid_response(monkeypatch, malformed_body):
    post = Mock()
    post.return_value.json.return_value = malformed_body
    monkeypatch.setattr(llm_service.requests, "post", post)

    with pytest.raises(AIServiceError) as exc:
        LLMService(_xindu()).test_connection()

    assert exc.value.code == "ai_invalid_response"
    assert exc.value.status_code == 502


def test_structured_content_blocks_and_reasoning_content_fallback(monkeypatch):
    post = Mock()
    post.return_value.json.return_value = {
        "choices": [
            {
                "message": {
                    "content": [
                        {"type": "text", "text": "TimeTracker "},
                        {"type": "text", "text": "connected."},
                    ]
                }
            }
        ]
    }
    monkeypatch.setattr(llm_service.requests, "post", post)
    assert LLMService(_xindu()).test_connection()["reply"] == "TimeTracker connected."

    post.return_value.json.return_value = {
        "choices": [{"message": {"content": None, "reasoning_content": "  Confirmed via reasoning.  "}}]
    }
    assert LLMService(_xindu()).test_connection()["reply"] == "Confirmed via reasoning."
