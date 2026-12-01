"""
Tests for opt-in install census client.
"""

from unittest.mock import MagicMock, patch


class TestConsentGate:
    """Product analytics helpers are no-ops; census gated by opt-in."""

    def test_send_analytics_event_is_noop(self):
        from app.telemetry.service import send_analytics_event

        # Must not raise; detailed streaming removed
        send_analytics_event(1, "test.event", {"k": "v"})

    @patch("app.telemetry.service._post_census_payload")
    def test_heartbeat_not_sent_when_opt_out(self, mock_post):
        from app.telemetry.service import send_base_heartbeat

        with patch("app.telemetry.service.is_census_enabled", return_value=False):
            assert send_base_heartbeat() is False
        mock_post.assert_not_called()


class TestBaseTelemetry:
    """Census first_seen / heartbeat."""

    def test_send_base_first_seen_idempotent(self):
        from app.telemetry.service import send_base_first_seen

        mock_inst = MagicMock()
        mock_inst.get_base_first_seen_sent_at.side_effect = [None, "2025-01-01T00:00:00Z"]
        mock_inst.get_install_id.return_value = "550e8400-e29b-41d4-a716-446655440000"

        with patch("app.utils.installation.get_installation_config", return_value=mock_inst):
            with patch("app.telemetry.service.is_census_enabled", return_value=True):
                with patch("app.telemetry.service._post_census_payload", return_value=True) as mock_post:
                    with patch(
                        "app.config.analytics_defaults.get_analytics_config",
                        return_value={"app_version": "1.0.0", "census_url": "https://census.example"},
                    ):
                        r1 = send_base_first_seen()
                        r2 = send_base_first_seen()
        assert mock_post.call_count == 1
        assert r1 is True
        assert r2 is False
        payload = mock_post.call_args[0][0]
        assert payload["event"] == "first_seen"
        assert payload["install_id"] == "550e8400-e29b-41d4-a716-446655440000"
        assert payload["schema_version"] == 1
        mock_inst.set_base_first_seen_sent_at.assert_called_once()

    def test_send_base_heartbeat_posts_schema(self):
        from app.telemetry.service import send_base_heartbeat

        with patch("app.telemetry.service.is_census_enabled", return_value=True):
            with patch("app.telemetry.service._build_census_payload") as mock_build:
                mock_build.return_value = {
                    "install_id": "550e8400-e29b-41d4-a716-446655440000",
                    "event": "heartbeat",
                    "app_version": "2.0.0",
                    "deployment_type": "docker",
                    "platform": "Linux",
                    "architecture": "x86_64",
                    "release_channel": "default",
                    "locale": "en_US",
                    "schema_version": 1,
                }
                with patch("app.telemetry.service._post_census_payload", return_value=True) as mock_post:
                    assert send_base_heartbeat() is True
        mock_post.assert_called_once()
        assert mock_post.call_args[0][0]["event"] == "heartbeat"

    def test_census_payload_schema_keys(self):
        from app.telemetry.service import CENSUS_PAYLOAD_KEYS, _build_census_payload

        mock_inst = MagicMock()
        mock_inst.get_install_id.return_value = "550e8400-e29b-41d4-a716-446655440000"

        with patch("app.utils.installation.get_installation_config", return_value=mock_inst):
            with patch(
                "app.config.analytics_defaults.get_analytics_config",
                return_value={"app_version": "1.0.0"},
            ):
                payload = _build_census_payload("heartbeat")

        assert set(payload.keys()) == set(CENSUS_PAYLOAD_KEYS)
        assert "telemetry_fingerprint" not in payload
        assert payload["event"] == "heartbeat"


class TestInstallIdInPayloads:
    def test_install_id_stable_across_calls(self, tmp_path, monkeypatch):
        monkeypatch.setenv("INSTALLATION_CONFIG_DIR", str(tmp_path))
        from app.utils.installation import get_installation_config

        config = get_installation_config()
        id1 = config.get_install_id()
        id2 = config.get_install_id()
        assert id1 == id2
        assert len(id1) == 36
