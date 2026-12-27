"""GMI Cloud configuration and request handling for AI Helper."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import Mock

import pytest

from app.services import llm_service
from app.services.llm_service import HOSTED_PROVIDERS, PROVIDER_PRESETS, AIProviderConfig, AIServiceError, LLMService

pytestmark = [pytest.mark.unit]


def _gmicloud(base_url=None, key="gmi-key"):
    preset = PROVIDER_PRESETS["gmicloud"]
    return AIProviderConfig(
        enabled=True,
        provider="gmicloud",
        base_url=base_url or preset["base_url"],
        model=preset["default_model"],
        api_key=key,
        api_key_set=bool(key),
        timeout_seconds=5,
        context_limit=40,
        system_prompt="",
    )


@pytest.fixture
def mock_server():
    """Loopback stand-in for the chat completions endpoint; records what it receives."""
    requests_seen = []
    response = {"status": 200, "body": {"choices": [{"message": {"content": "pong"}}]}}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            requests_seen.append((self.path, self.headers["Authorization"], json.loads(body)))
            payload = json.dumps(response["body"]).encode()
            self.send_response(response["status"])
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}", requests_seen, response
    server.shutdown()
    server.server_close()


def test_gmicloud_default_endpoint():
    assert _gmicloud().chat_completions_url() == "https://api.gmi-serving.com/v1/chat/completions"


@pytest.mark.parametrize("suffix", ["", "/", "/v1", "/v1/"])
def test_gmicloud_posts_one_v1_with_a_bearer_key(mock_server, suffix):
    url, requests_seen, _ = mock_server

    reply = LLMService(_gmicloud(base_url=url + suffix)).test_connection()

    assert reply["reply"] == "pong"
    [(path, authorization, payload)] = requests_seen
    assert path == "/v1/chat/completions"
    assert authorization == "Bearer gmi-key"
    assert payload["model"] == "deepseek-ai/DeepSeek-V4.1-Flash"
    assert not payload.get("stream")


def test_gmicloud_rejected_key_is_reported(mock_server):
    url, _, response = mock_server
    response.update(status=401, body={"error": "invalid key"})

    with pytest.raises(AIServiceError) as exc:
        LLMService(_gmicloud(base_url=url)).test_connection()

    assert exc.value.code == "ai_provider_error"
    assert exc.value.status_code == 401


def test_gmicloud_refuses_to_send_without_a_key(monkeypatch):
    post = Mock()
    monkeypatch.setattr(llm_service.requests, "post", post)
    assert "gmicloud" in HOSTED_PROVIDERS
    with pytest.raises(AIServiceError) as exc:
        LLMService(_gmicloud(key="")).test_connection()
    assert exc.value.code == "ai_missing_api_key"
    assert post.call_count == 0
