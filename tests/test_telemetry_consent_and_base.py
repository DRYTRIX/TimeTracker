"""
Tests for opt-in install census client (schema v2).
"""

from unittest.mock import MagicMock, patch

import pytest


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
                        with patch("app.telemetry.service._user_count_bucket", return_value="1"):
                            with patch("app.telemetry.service._auth_mode", return_value="local"):
                                with patch("app.telemetry.service._db_backend", return_value="sqlite"):
                                    with patch("app.telemetry.service._deploy_target", return_value="native"):
                                        r1 = send_base_first_seen()
                                        r2 = send_base_first_seen()
        assert mock_post.call_count == 1
        assert r1 is True
        assert r2 is False
        payload = mock_post.call_args[0][0]
        assert payload["event"] == "first_seen"
        assert payload["install_id"] == "550e8400-e29b-41d4-a716-446655440000"
        assert payload["schema_version"] == 2
        assert payload["user_count_bucket"] == "1"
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
                    "schema_version": 2,
                    "user_count_bucket": "2-5",
                    "auth_mode": "local",
                    "db_backend": "postgres",
                    "deploy_target": "compose",
                    "runtime": "3.12",
                }
                with patch("app.telemetry.service._post_census_payload", return_value=True) as mock_post:
                    assert send_base_heartbeat() is True
        mock_post.assert_called_once()
        assert mock_post.call_args[0][0]["event"] == "heartbeat"

    def test_census_payload_schema_keys(self):
        from app.telemetry.service import CENSUS_PAYLOAD_KEYS, CENSUS_SCHEMA_VERSION, _build_census_payload

        mock_inst = MagicMock()
        mock_inst.get_install_id.return_value = "550e8400-e29b-41d4-a716-446655440000"

        with patch("app.utils.installation.get_installation_config", return_value=mock_inst):
            with patch(
                "app.config.analytics_defaults.get_analytics_config",
                return_value={"app_version": "1.0.0"},
            ):
                with patch("app.telemetry.service._user_count_bucket", return_value="unknown"):
                    with patch("app.telemetry.service._auth_mode", return_value="unknown"):
                        with patch("app.telemetry.service._db_backend", return_value="unknown"):
                            with patch("app.telemetry.service._deploy_target", return_value="native"):
                                payload = _build_census_payload("heartbeat")

        assert set(payload.keys()) == set(CENSUS_PAYLOAD_KEYS)
        assert CENSUS_SCHEMA_VERSION == 2
        assert payload["schema_version"] == 2
        assert "telemetry_fingerprint" not in payload
        assert payload["event"] == "heartbeat"
        assert isinstance(payload["user_count_bucket"], str)
        assert payload["user_count_bucket"] != 1  # never exact integer


class TestCensusV2Helpers:
    def test_bucket_edges(self):
        from app.telemetry.service import _bucket_user_count

        assert _bucket_user_count(0) == "0"
        assert _bucket_user_count(1) == "1"
        assert _bucket_user_count(2) == "2-5"
        assert _bucket_user_count(5) == "2-5"
        assert _bucket_user_count(6) == "6-20"
        assert _bucket_user_count(20) == "6-20"
        assert _bucket_user_count(21) == "21-50"
        assert _bucket_user_count(50) == "21-50"
        assert _bucket_user_count(51) == "51-100"
        assert _bucket_user_count(100) == "51-100"
        assert _bucket_user_count(101) == "101+"
        assert _bucket_user_count(500) == "101+"

    def test_user_count_bucket_fail_open(self):
        from app.telemetry.service import _user_count_bucket

        with patch("app.models.User") as mock_user:
            mock_user.query.filter_by.side_effect = RuntimeError("db down")
            assert _user_count_bucket() == "unknown"

    def test_auth_mode_mapping(self, app):
        from app.telemetry.service import _auth_mode

        with app.app_context():
            app.config["AUTH_METHOD"] = "both"
            assert _auth_mode() == "local+oidc"
            app.config["AUTH_METHOD"] = "saml"
            assert _auth_mode() == "saml"
            app.config["AUTH_METHOD"] = "none"
            assert _auth_mode() == "none"
            app.config["AUTH_METHOD"] = "ldap"
            assert _auth_mode() == "ldap"

    def test_auth_mode_fail_open(self):
        from app.telemetry.service import _auth_mode

        # Outside app context must not raise
        result = _auth_mode()
        assert result == "unknown"

    def test_db_backend_mapping(self, app):
        from app.telemetry.service import _db_backend

        with app.app_context():
            backend = _db_backend()
            assert backend in ("sqlite", "postgres", "mysql", "other", "unknown")

    def test_db_backend_fail_open(self):
        from app.telemetry.service import _db_backend

        with patch("app.db.session.get_bind", side_effect=RuntimeError("no bind")):
            assert _db_backend() == "unknown"

    def test_deploy_target_k8s(self, monkeypatch):
        from app.telemetry.service import _deploy_target

        monkeypatch.setenv("KUBERNETES_SERVICE_HOST", "10.0.0.1")
        assert _deploy_target() == "k8s"

    def test_deploy_target_compose(self, monkeypatch):
        from app.telemetry.service import _deploy_target

        monkeypatch.delenv("KUBERNETES_SERVICE_HOST", raising=False)
        monkeypatch.setenv("COMPOSE_PROJECT_NAME", "timetracker")
        with patch("os.path.exists", return_value=True):
            assert _deploy_target() == "compose"

    def test_deploy_target_docker(self, monkeypatch):
        from app.telemetry.service import _deploy_target

        monkeypatch.delenv("KUBERNETES_SERVICE_HOST", raising=False)
        monkeypatch.delenv("COMPOSE_PROJECT_NAME", raising=False)
        monkeypatch.delenv("COMPOSE_FILE", raising=False)
        with patch("os.path.exists", return_value=True):
            assert _deploy_target() == "docker"

    def test_deploy_target_native(self, monkeypatch):
        from app.telemetry.service import _deploy_target

        monkeypatch.delenv("KUBERNETES_SERVICE_HOST", raising=False)
        monkeypatch.delenv("COMPOSE_PROJECT_NAME", raising=False)
        monkeypatch.delenv("COMPOSE_FILE", raising=False)
        with patch("os.path.exists", return_value=False):
            assert _deploy_target() == "native"

    def test_runtime_major_minor(self):
        import sys

        from app.telemetry.service import _runtime

        assert _runtime() == f"{sys.version_info.major}.{sys.version_info.minor}"


class TestInstallIdInPayloads:
    def test_install_id_stable_across_calls(self, tmp_path, monkeypatch):
        monkeypatch.setenv("INSTALLATION_CONFIG_DIR", str(tmp_path))
        from app.utils.installation import get_installation_config

        config = get_installation_config()
        id1 = config.get_install_id()
        id2 = config.get_install_id()
        assert id1 == id2
        assert len(id1) == 36
