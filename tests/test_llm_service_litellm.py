"""LiteLLM provider for the AI helper: SDK dispatch, config fallbacks, error mapping and admin save."""

import sys
from types import SimpleNamespace

import httpx
import litellm
import pytest

from app import db
from app.models import Settings
from app.services import llm_service
from app.services.llm_service import (
    HOSTED_PROVIDERS,
    NAMED_PROVIDERS,
    SDK_PROVIDERS,
    AIProviderConfig,
    AIServiceError,
    LLMService,
)

pytestmark = [pytest.mark.unit]


def _config(**overrides):
    values = {
        "enabled": True,
        "provider": "litellm",
        "base_url": "",
        "model": "anthropic/claude-sonnet-4-5",
        "api_key": "",
        "api_key_set": False,
        "timeout_seconds": 30,
        "context_limit": 40,
        "system_prompt": "",
    }
    values.update(overrides)
    return AIProviderConfig(**values)


def _model_response(content="TimeTracker AI helper is connected."):
    return litellm.ModelResponse(
        model="claude-sonnet-4-5",
        choices=[{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": content}}],
        usage={"prompt_tokens": 12, "completion_tokens": 7, "total_tokens": 19},
    )


@pytest.fixture
def completion(monkeypatch):
    calls = []

    def fake_completion(**kwargs):
        calls.append(kwargs)
        return _model_response()

    monkeypatch.setattr(litellm, "completion", fake_completion)
    return calls


@pytest.fixture
def no_http(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("the litellm provider must not use the raw HTTP path")

    monkeypatch.setattr(llm_service.requests, "post", fail)


def test_litellm_is_a_named_sdk_provider_without_required_key():
    assert "litellm" in NAMED_PROVIDERS
    assert "litellm" in SDK_PROVIDERS
    assert "litellm" not in HOSTED_PROVIDERS
    assert SDK_PROVIDERS == {"litellm"}


def test_test_connection_dispatches_through_litellm(completion, no_http):
    result = LLMService(_config()).test_connection()

    assert result["ok"] is True
    assert result["reply"] == "TimeTracker AI helper is connected."
    assert result["provider"]["provider"] == "litellm"
    assert len(completion) == 1
    call = completion[0]
    assert call["model"] == "anthropic/claude-sonnet-4-5"
    assert call["messages"][0]["role"] == "system"
    assert call["max_tokens"] == 40
    assert call["temperature"] == 0.2
    assert call["timeout"] == 30
    assert call["drop_params"] is True


def test_blank_key_and_base_url_are_not_forwarded(completion, no_http):
    LLMService(_config(api_key="", base_url="")).test_connection()

    # LiteLLM then reads the upstream's own env vars (ANTHROPIC_API_KEY, AWS_*, ...).
    assert "api_key" not in completion[0]
    assert "api_base" not in completion[0]


def test_key_and_proxy_base_url_are_forwarded(completion, no_http):
    config = _config(
        model="gpt-4.1-mini", api_key="sk-proxy", api_key_set=True, base_url="http://litellm.internal:4000"
    )
    LLMService(config).test_connection()

    assert completion[0]["api_key"] == "sk-proxy"
    assert completion[0]["api_base"] == "http://litellm.internal:4000"


def test_raw_response_is_a_plain_dict_with_usage(completion):
    response = LLMService(_config())._chat_completion([{"role": "user", "content": "hi"}])

    assert response["content"] == "TimeTracker AI helper is connected."
    assert isinstance(response["raw"], dict)
    assert response["raw"]["usage"]["total_tokens"] == 19


def test_empty_choices_return_empty_content(monkeypatch):
    monkeypatch.setattr(litellm, "completion", lambda **kwargs: litellm.ModelResponse(choices=[]))

    assert LLMService(_config())._chat_completion([{"role": "user", "content": "hi"}])["content"] == ""


def test_ensure_enabled_allows_blank_base_url_for_litellm_only():
    LLMService(_config(base_url="")).ensure_enabled()

    with pytest.raises(AIServiceError) as missing_base:
        LLMService(_config(provider="openai_compatible", base_url="", api_key="k")).ensure_enabled()
    assert missing_base.value.code == "ai_not_configured"


def test_ensure_enabled_still_requires_a_model():
    with pytest.raises(AIServiceError) as exc:
        LLMService(_config(model="")).ensure_enabled()
    assert exc.value.code == "ai_not_configured"


def _request():
    return httpx.Request("POST", "http://litellm.test/chat/completions")


@pytest.mark.parametrize(
    ("error", "code", "status"),
    [
        (lambda: litellm.exceptions.Timeout("slow", model="m", llm_provider="openai"), "ai_timeout", 504),
        (
            lambda: litellm.exceptions.APIConnectionError("down", llm_provider="openai", model="m"),
            "ai_unreachable",
            502,
        ),
        (
            lambda: litellm.exceptions.AuthenticationError("bad key", llm_provider="anthropic", model="m"),
            "ai_provider_error",
            401,
        ),
        (
            lambda: litellm.exceptions.RateLimitError("slow down", llm_provider="openai", model="m"),
            "ai_provider_error",
            429,
        ),
        (
            lambda: litellm.exceptions.BadRequestError("LLM Provider NOT provided", model="m", llm_provider=""),
            "ai_provider_error",
            400,
        ),
    ],
)
def test_litellm_errors_map_to_ai_service_errors(monkeypatch, error, code, status):
    exc = error()

    def raise_error(**kwargs):
        raise exc

    monkeypatch.setattr(litellm, "completion", raise_error)

    with pytest.raises(AIServiceError) as raised:
        LLMService(_config()).test_connection()
    assert raised.value.code == code
    assert raised.value.status_code == status
    assert raised.value.__cause__ is exc


def test_missing_litellm_package_is_reported(monkeypatch):
    monkeypatch.setitem(sys.modules, "litellm", None)

    with pytest.raises(AIServiceError) as exc:
        LLMService(_config()).test_connection()
    assert exc.value.code == "ai_not_configured"
    assert exc.value.status_code == 503


def test_other_providers_keep_the_http_path(monkeypatch):
    def fail(**kwargs):
        raise AssertionError("litellm must only be used for the litellm provider")

    monkeypatch.setattr(litellm, "completion", fail)
    posted = {}

    def fake_post(url, headers=None, json=None, timeout=None):
        posted["url"] = url
        return SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {"choices": [{"message": {"content": "ok"}}]},
        )

    monkeypatch.setattr(llm_service.requests, "post", fake_post)
    config = _config(provider="openai", base_url="https://api.openai.com", model="gpt-4o-mini", api_key="k")

    assert LLMService(config)._chat_completion([{"role": "user", "content": "hi"}])["content"] == "ok"
    assert posted["url"] == "https://api.openai.com/v1/chat/completions"


@pytest.mark.integration
def test_get_ai_config_does_not_fall_back_to_ollama_for_litellm(app):
    with app.app_context():
        settings = Settings.get_settings()
        settings.ai_provider = "litellm"
        settings.ai_base_url = ""
        settings.ai_model = ""
        db.session.commit()

        config = Settings.get_settings().get_ai_config()

    assert config["provider"] == "litellm"
    assert config["base_url"] == ""
    assert config["model"] == ""
    assert config["requires_key"] is False
    assert "anthropic/claude-sonnet-4-5" in config["suggested_models"]


@pytest.mark.integration
def test_get_ai_config_uses_env_values_when_env_selects_litellm(app):
    app.config.update(AI_PROVIDER="litellm", AI_BASE_URL="http://litellm.internal:4000", AI_MODEL="gpt-4.1-mini")
    with app.app_context():
        settings = Settings.get_settings()
        settings.ai_provider = ""
        settings.ai_base_url = ""
        settings.ai_model = ""
        db.session.commit()

        config = Settings.get_settings().get_ai_config()

    assert config["provider"] == "litellm"
    assert config["base_url"] == "http://litellm.internal:4000"
    assert config["model"] == "gpt-4.1-mini"


@pytest.mark.integration
def test_get_ai_config_keeps_ollama_fallbacks_for_http_providers(app):
    with app.app_context():
        settings = Settings.get_settings()
        settings.ai_provider = "openai_compatible"
        settings.ai_base_url = ""
        settings.ai_model = ""
        db.session.commit()

        config = Settings.get_settings().get_ai_config()

    assert config["base_url"] == "http://127.0.0.1:11434"
    assert config["model"] == "llama3.1"


@pytest.mark.integration
def test_admin_saves_litellm_provider_with_blank_base_url(admin_authenticated_client, app):
    with app.app_context():
        settings = Settings.get_settings()
        data = {
            "timezone": settings.timezone or "UTC",
            "date_format": settings.date_format or "YYYY-MM-DD",
            "time_format": settings.time_format or "24h",
            "currency": settings.currency or "EUR",
            "rounding_minutes": str(settings.rounding_minutes or 1),
            "idle_timeout_minutes": str(settings.idle_timeout_minutes or 30),
            "backup_retention_days": str(settings.backup_retention_days or 30),
            "backup_time": settings.backup_time or "02:00",
            "export_delimiter": settings.export_delimiter or ",",
            "company_name": settings.company_name or "Test Co",
            "invoice_prefix": settings.invoice_prefix or "INV",
            "invoice_number_pattern": settings.invoice_number_pattern or "{PREFIX}-{SEQ}",
            "invoice_start_number": str(settings.invoice_start_number or 1000),
            "quote_prefix": getattr(settings, "quote_prefix", None) or "QUO",
            "quote_number_pattern": getattr(settings, "quote_number_pattern", None) or "{PREFIX}-{SEQ}",
            "quote_start_number": str(getattr(settings, "quote_start_number", None) or 1),
            "ai_enabled_mode": "true",
            "ai_provider": "litellm",
            "ai_base_url": "",
            "ai_model": "bedrock/anthropic.claude-3-5-sonnet-20240620-v1:0",
        }

    response = admin_authenticated_client.post("/admin/settings", data=data, follow_redirects=True)
    assert response.status_code == 200
    assert 'value="litellm" selected' in response.get_data(as_text=True)

    with app.app_context():
        settings = Settings.get_settings()
        assert settings.ai_provider == "litellm"
        assert settings.ai_base_url == ""
        config = settings.get_ai_config()
    assert config["base_url"] == ""
    assert config["model"] == "bedrock/anthropic.claude-3-5-sonnet-20240620-v1:0"
