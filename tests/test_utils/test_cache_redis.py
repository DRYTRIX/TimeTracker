"""
Tests for Redis client helpers in app.utils.cache_redis.
"""

from unittest.mock import MagicMock, patch

import pytest

pytestmark = [pytest.mark.unit, pytest.mark.utils]


@pytest.fixture(autouse=True)
def _reset_redis_cache():
    from app.utils import cache_redis

    cache_redis._reset_redis_client_cache()
    yield
    cache_redis._reset_redis_client_cache()


class TestGetRedisClient:
    def test_empty_redis_url_returns_none_without_connect(self, monkeypatch):
        from app.utils import cache_redis

        monkeypatch.setenv("REDIS_URL", "")
        with patch.object(cache_redis, "REDIS_AVAILABLE", True):
            with patch.object(cache_redis, "redis") as mock_redis:
                assert cache_redis.get_redis_client() is None
                mock_redis.from_url.assert_not_called()

    def test_whitespace_redis_url_returns_none_without_connect(self, monkeypatch):
        from app.utils import cache_redis

        monkeypatch.setenv("REDIS_URL", "   ")
        with patch.object(cache_redis, "REDIS_AVAILABLE", True):
            with patch.object(cache_redis, "redis") as mock_redis:
                assert cache_redis.get_redis_client() is None
                mock_redis.from_url.assert_not_called()

    def test_missing_redis_url_returns_none_without_connect(self, monkeypatch):
        from app.utils import cache_redis

        monkeypatch.delenv("REDIS_URL", raising=False)
        with patch.object(cache_redis, "REDIS_AVAILABLE", True):
            with patch.object(cache_redis, "redis") as mock_redis:
                assert cache_redis.get_redis_client() is None
                mock_redis.from_url.assert_not_called()

    def test_failed_connection_is_cached_and_warns_once(self, monkeypatch):
        from app.utils import cache_redis

        monkeypatch.setenv("REDIS_URL", "redis://localhost:6399/0")
        client = MagicMock()
        client.ping.side_effect = ConnectionError("refused")

        with patch.object(cache_redis, "REDIS_AVAILABLE", True):
            with patch.object(cache_redis, "redis") as mock_redis:
                mock_redis.from_url.return_value = client
                with patch.object(cache_redis.logger, "warning") as warn:
                    assert cache_redis.get_redis_client() is None
                    assert cache_redis.get_redis_client() is None
                    assert mock_redis.from_url.call_count == 1
                    assert warn.call_count == 1

    def test_failed_connection_retries_after_backoff(self, monkeypatch):
        from app.utils import cache_redis

        monkeypatch.setenv("REDIS_URL", "redis://localhost:6399/0")
        client = MagicMock()
        client.ping.side_effect = ConnectionError("refused")

        with patch.object(cache_redis, "REDIS_AVAILABLE", True):
            with patch.object(cache_redis, "redis") as mock_redis:
                mock_redis.from_url.return_value = client
                assert cache_redis.get_redis_client() is None
                # Simulate backoff elapsed
                cache_redis._redis_client_failed_at = (
                    cache_redis._redis_client_failed_at - cache_redis._REDIS_RETRY_SECONDS - 1
                )
                assert cache_redis.get_redis_client() is None
                assert mock_redis.from_url.call_count == 2

    def test_successful_client_is_cached(self, monkeypatch):
        from app.utils import cache_redis

        monkeypatch.setenv("REDIS_URL", "redis://localhost:6379/0")
        client = MagicMock()
        client.ping.return_value = True

        with patch.object(cache_redis, "REDIS_AVAILABLE", True):
            with patch.object(cache_redis, "redis") as mock_redis:
                mock_redis.from_url.return_value = client
                assert cache_redis.get_redis_client() is client
                assert cache_redis.get_redis_client() is client
                assert mock_redis.from_url.call_count == 1
