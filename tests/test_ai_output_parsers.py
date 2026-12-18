"""Offline known-answer tests for the parsers that read LLM replies.

No network and no model: each test feeds a fixed reply string to the parser and
checks the exact structure that comes out. Covers the AI forecast reply
(ForecastService.get_ai_forecast) and the AI helper actions block
(LLMService._extract_actions). The quality of the model's prose is not tested.
"""

import pytest

from app.services import forecast_service
from app.services.forecast_service import ForecastService
from app.services.llm_service import AIProviderConfig, LLMService

pytestmark = [pytest.mark.unit]

DETERMINISTIC = {"marker": "deterministic-forecast"}


@pytest.fixture
def forecast_reply(monkeypatch, project):
    """Return a function that runs get_ai_forecast with a fixed model reply."""

    class FakeLLM:
        reply = ""

        def ensure_enabled(self):
            return None

        def _chat_completion(self, messages, max_tokens=None):
            return {"content": FakeLLM.reply}

    monkeypatch.setattr(forecast_service, "LLMService", FakeLLM)
    monkeypatch.setattr(ForecastService, "get_deterministic_forecast", classmethod(lambda cls, *a, **k: DETERMINISTIC))

    def run(reply):
        FakeLLM.reply = reply
        return ForecastService.get_ai_forecast(project.id, user=None)

    return run


def _parse_failure():
    return {
        "ok": False,
        "error": "Could not parse AI response",
        "error_code": "ai_parse_error",
        "narrative": None,
        "risks": [],
        "recommendations": [],
        "deterministic": DETERMINISTIC,
    }


# --------------------------------------------------------------- AI forecast


def test_forecast_well_formed_reply(forecast_reply):
    reply = (
        '{"narrative": "On track. Budget is fine.", '
        '"risks": ["Scope creep", "Holiday staffing"], '
        '"recommendations": ["Freeze scope"]}'
    )
    assert forecast_reply(reply) == {
        "ok": True,
        "narrative": "On track. Budget is fine.",
        "risks": ["Scope creep", "Holiday staffing"],
        "recommendations": ["Freeze scope"],
        "deterministic": DETERMINISTIC,
    }


def test_forecast_fenced_reply_with_surrounding_text(forecast_reply):
    reply = 'Here you go:\n```json\n{"narrative": " Late. ", "risks": ["A"], "recommendations": []}\n```\nThanks'
    result = forecast_reply(reply)
    assert result["ok"] is True
    assert (result["narrative"], result["risks"], result["recommendations"]) == ("Late.", ["A"], [])


def test_forecast_lists_are_capped_at_three(forecast_reply):
    result = forecast_reply(
        '{"narrative": "n", "risks": ["a", "b", "c", "d"], "recommendations": ["1", "2", "3", "4"]}'
    )
    assert result["risks"] == ["a", "b", "c"]
    assert result["recommendations"] == ["1", "2", "3"]


def test_forecast_string_risks_become_one_item(forecast_reply):
    # Before the fix this came back as ["B", "u", "d", ...], one entry per character.
    result = forecast_reply(
        '{"narrative": "n", "risks": "Budget overrun likely", "recommendations": "Add a developer"}'
    )
    assert result["risks"] == ["Budget overrun likely"]
    assert result["recommendations"] == ["Add a developer"]


@pytest.mark.parametrize(
    "value",
    ["5", "true", '{"Budget": "over"}', '"   "'],
    ids=["number", "bool", "object", "blank-string"],
)
def test_forecast_wrong_type_risks_give_empty_list(forecast_reply, value):
    # A number or bool used to raise TypeError; an object used to return its keys as risks.
    result = forecast_reply('{"narrative": "n", "risks": %s, "recommendations": []}' % value)
    assert result["ok"] is True
    assert result["risks"] == []


def test_forecast_list_keeps_only_text_items(forecast_reply):
    result = forecast_reply('{"narrative": "n", "risks": [null, {"x": 1}, ["nested"], true, " Real risk ", 3]}')
    assert result["risks"] == ["Real risk", "3"]


def test_forecast_missing_keys_give_empty_fields(forecast_reply):
    # Current behaviour, pinned: a JSON object without the keys is ok with empty fields.
    assert forecast_reply("{}") == {
        "ok": True,
        "narrative": "",
        "risks": [],
        "recommendations": [],
        "deterministic": DETERMINISTIC,
    }


@pytest.mark.parametrize(
    "reply",
    ["", "Sorry, I cannot help with that.", '{"narrative": "n", "risks": ["a",]}', '["a", "b"]'],
    ids=["empty", "prose", "malformed-json", "top-level-list"],
)
def test_forecast_unparseable_reply_is_a_parse_error(forecast_reply, reply):
    assert forecast_reply(reply) == _parse_failure()


# ------------------------------------------------------- AI helper actions


@pytest.fixture
def llm():
    config = AIProviderConfig(
        enabled=True,
        provider="openai",
        base_url="http://localhost",
        model="m",
        api_key="",
        api_key_set=False,
        timeout_seconds=30,
        context_limit=40,
        system_prompt="",
    )
    return LLMService(config=config)


ENTRY_ACTION = {
    "type": "create_time_entry",
    "label": "Log 1h",
    "payload": {"project_id": 3, "tags": ["dev", "review"]},
}
ENTRY_BLOCK = (
    '{"actions": [{"type": "create_time_entry", "label": "Log 1h", '
    '"payload": {"project_id": 3, "tags": ["dev", "review"]}}]}'
)


def test_actions_fenced_block(llm):
    content = "I can log that.\n```json\n" + ENTRY_BLOCK + "\n```"
    assert llm._extract_actions(content) == [ENTRY_ACTION]


def test_actions_unfenced_block_with_list_in_payload(llm):
    # Before the fix the regex stopped at the first "]" and the block was dropped.
    content = "I can log that. " + ENTRY_BLOCK + " Confirm?"
    assert llm._extract_actions(content) == [ENTRY_ACTION]


def test_actions_unfenced_block_after_stray_braces_and_bad_block(llm):
    content = (
        "Use {braces} freely. "
        '{"actions": [{"type": "start_timer",}]} '
        '{"actions": [{"type": "start_timer", "label": "Start", "payload": {"project_id": 7}}]}'
    )
    assert llm._extract_actions(content) == [{"type": "start_timer", "label": "Start", "payload": {"project_id": 7}}]


def test_actions_items_without_type_are_dropped(llm):
    content = '{"actions": [{"label": "no type"}, "summary", {"type": ""}, {"type": "summary", "label": "Week"}]}'
    assert llm._extract_actions(content) == [{"type": "summary", "label": "Week"}]


@pytest.mark.parametrize(
    "content",
    [
        "",
        "No action needed.",
        '{"actions": [{"type": "start_timer", "payload": {"project_id": 1}]}',
        '{"actions": {"type": "start_timer"}}',
        '{"actions": "start_timer"}',
    ],
    ids=["empty", "prose", "malformed-json", "actions-object", "actions-string"],
)
def test_actions_invalid_reply_gives_no_actions(llm, content):
    assert llm._extract_actions(content) == []
