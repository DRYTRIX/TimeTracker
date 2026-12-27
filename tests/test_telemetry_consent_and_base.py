"""
Tests for preference-gated install census client (schema v3).
"""

from unittest.mock import MagicMock, patch

import pytest


class TestConsentGate:
    """Product analytics helpers are no-ops; census gated by sharing preference."""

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

    @patch("app.telemetry.service._post_census_payload")
    def test_opt_out_sends_nothing(self, mock_post):
        from app.telemetry.service import (
            send_base_first_seen,
            send_base_goodbye,
            send_base_heartbeat,
            send_base_telemetry,
            send_base_upgraded_if_needed,
        )

        with patch("app.telemetry.service.is_census_enabled", return_value=False):
            assert send_base_first_seen() is False
            assert send_base_heartbeat() is False
            assert send_base_upgraded_if_needed() is False
            assert send_base_goodbye() is False
            assert send_base_telemetry({"event": "heartbeat"}) is False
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
                                        with patch("app.telemetry.service._features", return_value=[]):
                                            r1 = send_base_first_seen()
                                            r2 = send_base_first_seen()
        assert mock_post.call_count == 1
        assert r1 is True
        assert r2 is False
        payload = mock_post.call_args[0][0]
        assert payload["event"] == "first_seen"
        assert payload["install_id"] == "550e8400-e29b-41d4-a716-446655440000"
        assert payload["schema_version"] == 3
        assert payload["app"] == "timetracker"
        assert payload["dims"]["user_count_bucket"] == "1"
        mock_inst.set_base_first_seen_sent_at.assert_called_once()

    def test_send_base_heartbeat_posts_schema(self):
        from app.telemetry.service import send_base_heartbeat

        with patch("app.telemetry.service.is_census_enabled", return_value=True):
            with patch("app.telemetry.service._build_census_payload") as mock_build:
                mock_build.return_value = {
                    "app": "timetracker",
                    "app_version": "2.0.0",
                    "architecture": "x86_64",
                    "dims": {
                        "auth_mode": "local",
                        "db_backend": "postgres",
                        "deploy_target": "compose",
                        "features": ["api"],
                        "runtime": "3.12",
                        "user_count_bucket": "2-5",
                    },
                    "event": "heartbeat",
                    "install_id": "550e8400-e29b-41d4-a716-446655440000",
                    "install_method": "compose",
                    "locale": "en_US",
                    "platform": "Linux",
                    "release_channel": "default",
                    "schema_version": 3,
                }
                with patch("app.telemetry.service._post_census_payload", return_value=True) as mock_post:
                    assert send_base_heartbeat() is True
        mock_post.assert_called_once()
        assert mock_post.call_args[0][0]["event"] == "heartbeat"

    def test_census_payload_schema_keys(self):
        from app.telemetry.service import (
            CENSUS_DIMS_KEYS,
            CENSUS_SCHEMA_VERSION,
            CENSUS_TOP_LEVEL_KEYS,
            _build_census_payload,
        )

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
                                with patch("app.telemetry.service._features", return_value=[]):
                                    payload = _build_census_payload("heartbeat")

        assert CENSUS_SCHEMA_VERSION == 3
        assert payload["schema_version"] == 3
        assert payload["app"] == "timetracker"
        assert "deployment_type" not in payload
        assert payload["install_method"] == "native"
        assert "telemetry_fingerprint" not in payload
        assert payload["event"] == "heartbeat"
        # Top-level keys are subset of allowlist (previous_version omitted for non-upgraded)
        assert set(payload.keys()) <= set(CENSUS_TOP_LEVEL_KEYS)
        assert "previous_version" not in payload
        assert set(payload["dims"].keys()) == set(CENSUS_DIMS_KEYS)
        # Moved under dims — not top-level
        for moved in ("user_count_bucket", "auth_mode", "db_backend", "deploy_target", "runtime"):
            assert moved not in payload
            assert moved in payload["dims"]
        assert isinstance(payload["dims"]["user_count_bucket"], str)
        assert payload["dims"]["user_count_bucket"] != 1  # never exact integer
        assert isinstance(payload["dims"]["features"], list)


class TestSanitizeCensusPayload:
    def test_drops_undeclared_keys_and_unknown_features(self):
        from app.telemetry.service import _sanitize_census_payload

        raw = {
            "schema_version": 99,
            "app": "other",
            "install_id": "550e8400-e29b-41d4-a716-446655440000",
            "event": "heartbeat",
            "app_version": "1.0.0",
            "install_method": "native",
            "platform": "Linux",
            "architecture": "x86_64",
            "release_channel": "default",
            "locale": "en_US",
            "extra_top": "drop-me",
            "previous_version": "0.9.0",  # should drop on non-upgraded
            "dims": {
                "user_count_bucket": "1",
                "auth_mode": "local",
                "db_backend": "sqlite",
                "deploy_target": "native",
                "runtime": "3.12",
                "features": ["api", "evil", "invoicing", "api"],
                "secret_dim": "nope",
            },
        }
        clean = _sanitize_census_payload(raw)
        assert clean is not None
        assert "extra_top" not in clean
        assert "previous_version" not in clean
        assert clean["schema_version"] == 3
        assert clean["app"] == "timetracker"
        assert "secret_dim" not in clean["dims"]
        assert clean["dims"]["features"] == ["invoicing", "api"]

    def test_previous_version_kept_on_upgraded(self):
        from app.telemetry.service import _sanitize_census_payload

        clean = _sanitize_census_payload(
            {
                "event": "upgraded",
                "install_id": "550e8400-e29b-41d4-a716-446655440000",
                "app_version": "2.0.0",
                "previous_version": "1.0.0",
                "install_method": "docker",
                "platform": "Linux",
                "architecture": "x86_64",
                "release_channel": "default",
                "locale": "en_US",
                "dims": {
                    "user_count_bucket": "1",
                    "auth_mode": "local",
                    "db_backend": "sqlite",
                    "deploy_target": "docker",
                    "runtime": "3.12",
                    "features": [],
                },
            }
        )
        assert clean["previous_version"] == "1.0.0"
        assert clean["event"] == "upgraded"

    def test_rejects_unknown_event(self):
        from app.telemetry.service import _sanitize_census_payload

        assert _sanitize_census_payload({"event": "explode", "dims": {}}) is None


class TestFeatures:
    def test_features_module_and_existence(self):
        from app.telemetry.service import CENSUS_FEATURES, _features

        mock_settings = MagicMock()
        mock_settings.disabled_module_ids = ["kanban"]  # kanban out; invoices/reports in

        mock_token_q = MagicMock()
        mock_token_q.filter_by.return_value.first.return_value = object()  # api on
        mock_wh_q = MagicMock()
        mock_wh_q.filter_by.return_value.first.return_value = None  # webhooks off
        mock_int_q = MagicMock()
        mock_int_q.filter_by.return_value.first.return_value = object()  # integrations on

        with patch("app.models.Settings.get_settings", return_value=mock_settings):
            with patch("app.models.api_token.ApiToken") as mock_api:
                mock_api.query = mock_token_q
                with patch("app.models.webhook.Webhook") as mock_wh:
                    mock_wh.query = mock_wh_q
                    with patch("app.models.integration.Integration") as mock_int:
                        mock_int.query = mock_int_q
                        result = _features()

        assert set(result) <= set(CENSUS_FEATURES)
        assert "kanban" not in result
        assert "invoicing" in result
        assert "reports" in result
        assert "api" in result
        assert "webhooks" not in result
        assert "integrations" in result
        # Stable allowlist order
        assert result == [f for f in CENSUS_FEATURES if f in result]

    def test_features_fail_open_per_check(self):
        from app.telemetry.service import CENSUS_FEATURES, _features

        mock_settings = MagicMock()
        mock_settings.disabled_module_ids = []

        with patch("app.models.Settings.get_settings", return_value=mock_settings):
            with patch("app.models.api_token.ApiToken") as mock_api:
                mock_api.query.filter_by.side_effect = RuntimeError("db down")
                with patch("app.models.webhook.Webhook") as mock_wh:
                    mock_wh.query.filter_by.side_effect = RuntimeError("db down")
                    with patch("app.models.integration.Integration") as mock_int:
                        mock_int.query.filter_by.side_effect = RuntimeError("db down")
                        result = _features()

        assert set(result) <= set(CENSUS_FEATURES)
        assert "api" not in result
        assert "webhooks" not in result
        assert "integrations" not in result
        # Module-based still present
        assert "invoicing" in result
        assert "kanban" in result
        assert "reports" in result


class TestUpgradedAndGoodbye:
    def test_upgraded_sends_when_version_changes(self):
        from app.telemetry.service import send_base_upgraded_if_needed

        mock_inst = MagicMock()
        mock_inst.get_last_reported_version.return_value = "1.0.0"
        mock_inst.get_install_id.return_value = "550e8400-e29b-41d4-a716-446655440000"

        with patch("app.telemetry.service.is_census_enabled", return_value=True):
            with patch("app.utils.installation.get_installation_config", return_value=mock_inst):
                with patch(
                    "app.config.analytics_defaults.get_analytics_config",
                    return_value={"app_version": "2.0.0", "census_url": "https://census.example"},
                ):
                    with patch("app.telemetry.service._user_count_bucket", return_value="1"):
                        with patch("app.telemetry.service._auth_mode", return_value="local"):
                            with patch("app.telemetry.service._db_backend", return_value="sqlite"):
                                with patch("app.telemetry.service._deploy_target", return_value="native"):
                                    with patch("app.telemetry.service._features", return_value=[]):
                                        with patch(
                                            "app.telemetry.service._post_census_payload", return_value=True
                                        ) as mock_post:
                                            assert send_base_upgraded_if_needed() is True
        payload = mock_post.call_args[0][0]
        assert payload["event"] == "upgraded"
        assert payload["previous_version"] == "1.0.0"
        assert payload["app_version"] == "2.0.0"

    def test_upgraded_noop_when_no_previous(self):
        from app.telemetry.service import send_base_upgraded_if_needed

        mock_inst = MagicMock()
        mock_inst.get_last_reported_version.return_value = None

        with patch("app.telemetry.service.is_census_enabled", return_value=True):
            with patch("app.utils.installation.get_installation_config", return_value=mock_inst):
                with patch(
                    "app.config.analytics_defaults.get_analytics_config",
                    return_value={"app_version": "2.0.0"},
                ):
                    with patch("app.telemetry.service._post_census_payload") as mock_post:
                        assert send_base_upgraded_if_needed() is False
        mock_post.assert_not_called()
        mock_inst.set_last_reported_version.assert_called_once_with("2.0.0")

    def test_upgraded_noop_when_same_version(self):
        from app.telemetry.service import send_base_upgraded_if_needed

        mock_inst = MagicMock()
        mock_inst.get_last_reported_version.return_value = "2.0.0"

        with patch("app.telemetry.service.is_census_enabled", return_value=True):
            with patch("app.utils.installation.get_installation_config", return_value=mock_inst):
                with patch(
                    "app.config.analytics_defaults.get_analytics_config",
                    return_value={"app_version": "2.0.0"},
                ):
                    with patch("app.telemetry.service._post_census_payload") as mock_post:
                        assert send_base_upgraded_if_needed() is False
        mock_post.assert_not_called()

    def test_goodbye_when_enabled(self):
        from app.telemetry.service import send_base_goodbye

        mock_inst = MagicMock()
        mock_inst.get_install_id.return_value = "550e8400-e29b-41d4-a716-446655440000"

        with patch("app.telemetry.service.is_census_enabled", return_value=True):
            with patch("app.utils.installation.get_installation_config", return_value=mock_inst):
                with patch(
                    "app.config.analytics_defaults.get_analytics_config",
                    return_value={"app_version": "1.0.0", "census_url": "https://census.example"},
                ):
                    with patch("app.telemetry.service._user_count_bucket", return_value="1"):
                        with patch("app.telemetry.service._auth_mode", return_value="local"):
                            with patch("app.telemetry.service._db_backend", return_value="sqlite"):
                                with patch("app.telemetry.service._deploy_target", return_value="native"):
                                    with patch("app.telemetry.service._features", return_value=[]):
                                        with patch(
                                            "app.telemetry.service._post_census_payload", return_value=True
                                        ) as mock_post:
                                            assert send_base_goodbye() is True
        assert mock_post.call_args[0][0]["event"] == "goodbye"
        assert "previous_version" not in mock_post.call_args[0][0]

    def test_post_records_last_reported_version(self):
        from app.telemetry.service import _post_census_payload

        mock_inst = MagicMock()
        payload = {
            "app": "timetracker",
            "app_version": "3.1.0",
            "architecture": "x86_64",
            "dims": {
                "auth_mode": "local",
                "db_backend": "sqlite",
                "deploy_target": "native",
                "features": [],
                "runtime": "3.12",
                "user_count_bucket": "1",
            },
            "event": "heartbeat",
            "install_id": "550e8400-e29b-41d4-a716-446655440000",
            "install_method": "native",
            "locale": "en_US",
            "platform": "Linux",
            "release_channel": "default",
            "schema_version": 3,
        }

        mock_resp = MagicMock()
        mock_resp.status = 204
        mock_resp.__enter__ = MagicMock(return_value=mock_resp)
        mock_resp.__exit__ = MagicMock(return_value=False)

        with patch("app.telemetry.service._census_ping_url", return_value="https://census.example/v1/ping"):
            with patch("app.telemetry.service.request.urlopen", return_value=mock_resp):
                with patch("app.utils.installation.get_installation_config", return_value=mock_inst):
                    assert _post_census_payload(payload) is True
        mock_inst.set_last_reported_version.assert_called_with("3.1.0")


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

    def test_last_reported_version_roundtrip(self, tmp_path, monkeypatch):
        monkeypatch.setenv("INSTALLATION_CONFIG_DIR", str(tmp_path))
        from app.utils.installation import get_installation_config

        config = get_installation_config()
        assert config.get_last_reported_version() is None
        config.set_last_reported_version("5.23.0")
        assert config.get_last_reported_version() == "5.23.0"


class TestSendCensusOnOptIn:
    """Immediate census send after sharing is enabled (bypasses telemetry_sent marker)."""

    @patch("app.utils.telemetry.is_telemetry_enabled", return_value=True)
    @patch("app.config.analytics_defaults.has_census_configured", return_value=True)
    @patch("app.telemetry.service.send_base_heartbeat", return_value=True)
    @patch("app.telemetry.service.send_base_upgraded_if_needed", return_value=False)
    @patch("app.telemetry.service.send_base_first_seen", return_value=False)
    def test_send_census_on_opt_in_calls_all(
        self, mock_first, mock_upgraded, mock_heartbeat, mock_configured, mock_enabled
    ):
        from app.utils.telemetry import send_census_on_opt_in

        assert send_census_on_opt_in() is True
        mock_first.assert_called_once()
        mock_upgraded.assert_called_once()
        mock_heartbeat.assert_called_once()

    @patch("app.utils.telemetry.is_telemetry_enabled", return_value=False)
    def test_send_census_on_opt_in_respects_opt_out(self, mock_enabled):
        from app.utils.telemetry import send_census_on_opt_in

        assert send_census_on_opt_in() is False


class TestStartupHeartbeatFallback:
    """When first_seen was already sent, startup should still heartbeat."""

    def test_startup_sequence_heartbeats_when_first_seen_already_sent(self):
        """Mirrors the create_app scheduler leadership census block."""
        with patch("app.telemetry.service.send_base_first_seen", return_value=False) as mock_first:
            with patch("app.telemetry.service.send_base_upgraded_if_needed") as mock_upgraded:
                with patch("app.telemetry.service.send_base_heartbeat") as mock_heartbeat:
                    from app.telemetry.service import (
                        send_base_first_seen,
                        send_base_heartbeat,
                        send_base_upgraded_if_needed,
                    )

                    first_seen_sent = send_base_first_seen()
                    send_base_upgraded_if_needed()
                    if not first_seen_sent:
                        send_base_heartbeat()

        mock_first.assert_called_once()
        mock_upgraded.assert_called_once()
        mock_heartbeat.assert_called_once()

    def test_startup_sequence_skips_extra_heartbeat_when_first_seen_sent(self):
        with patch("app.telemetry.service.send_base_first_seen", return_value=True) as mock_first:
            with patch("app.telemetry.service.send_base_upgraded_if_needed") as mock_upgraded:
                with patch("app.telemetry.service.send_base_heartbeat") as mock_heartbeat:
                    from app.telemetry.service import (
                        send_base_first_seen,
                        send_base_heartbeat,
                        send_base_upgraded_if_needed,
                    )

                    first_seen_sent = send_base_first_seen()
                    send_base_upgraded_if_needed()
                    if not first_seen_sent:
                        send_base_heartbeat()

        mock_first.assert_called_once()
        mock_upgraded.assert_called_once()
        mock_heartbeat.assert_not_called()


class TestCensusConsentRoute:
    """POST /admin/telemetry/consent for legacy re-consent."""

    def test_consent_yes_stamps_and_sends(self, admin_authenticated_client, installation_config, monkeypatch):
        monkeypatch.delenv("ENABLE_TELEMETRY", raising=False)
        # Simulate legacy install
        installation_config._config = {
            "setup_complete": True,
            "telemetry_enabled": False,
        }
        installation_config._save_config()
        assert installation_config.needs_census_consent() is True

        with patch("app.utils.telemetry.send_census_on_opt_in", return_value=True) as mock_send:
            response = admin_authenticated_client.post(
                "/admin/telemetry/consent",
                data={"decision": "yes"},
                follow_redirects=False,
            )
        assert response.status_code in (302, 303)
        assert installation_config.get_telemetry_preference() is True
        assert installation_config.get_census_consent_version() == 3
        assert installation_config.needs_census_consent() is False
        mock_send.assert_called_once()

    def test_consent_no_stamps_without_send(self, admin_authenticated_client, installation_config, monkeypatch):
        monkeypatch.delenv("ENABLE_TELEMETRY", raising=False)
        installation_config._config = {
            "setup_complete": True,
            "telemetry_enabled": False,
        }
        installation_config._save_config()

        with patch("app.utils.telemetry.send_census_on_opt_in") as mock_send:
            response = admin_authenticated_client.post(
                "/admin/telemetry/consent",
                data={"decision": "no"},
                follow_redirects=False,
            )
        assert response.status_code in (302, 303)
        assert installation_config.get_telemetry_preference() is False
        assert installation_config.get_census_consent_version() == 3
        assert installation_config.needs_census_consent() is False
        mock_send.assert_not_called()

    def test_non_admin_cannot_consent(self, authenticated_client, installation_config, monkeypatch):
        monkeypatch.delenv("ENABLE_TELEMETRY", raising=False)
        installation_config._config = {
            "setup_complete": True,
            "telemetry_enabled": False,
        }
        installation_config._save_config()

        response = authenticated_client.post(
            "/admin/telemetry/consent",
            data={"decision": "yes"},
            follow_redirects=True,
        )
        assert response.status_code in (200, 302, 403)
        # Preference must remain off (non-admin cannot set consent)
        assert installation_config.get_telemetry_preference() is False
        assert installation_config.get_census_consent_version() == 0


class TestCensusConsentPromptVisibility:
    """Admin-only re-consent card in the layout."""

    def test_admin_sees_prompt_for_legacy(self, admin_authenticated_client, installation_config, monkeypatch):
        monkeypatch.delenv("ENABLE_TELEMETRY", raising=False)
        installation_config._config = {
            "setup_complete": True,
            "telemetry_enabled": False,
        }
        installation_config._save_config()

        response = admin_authenticated_client.get("/")
        assert response.status_code == 200
        assert b"censusConsentRoot" in response.data
        assert b"Share anonymous stats" in response.data or b"anonymous usage statistics" in response.data
        assert b"censusConsentSnoozed:v3" in response.data

    def test_non_admin_does_not_see_prompt(self, authenticated_client, installation_config, monkeypatch):
        monkeypatch.delenv("ENABLE_TELEMETRY", raising=False)
        installation_config._config = {
            "setup_complete": True,
            "telemetry_enabled": False,
        }
        installation_config._save_config()

        response = authenticated_client.get("/")
        assert response.status_code == 200
        assert b"censusConsentRoot" not in response.data

    def test_prompt_hidden_after_consent(self, admin_authenticated_client, installation_config, monkeypatch):
        monkeypatch.delenv("ENABLE_TELEMETRY", raising=False)
        installation_config.mark_setup_complete(telemetry_enabled=False)

        response = admin_authenticated_client.get("/")
        assert response.status_code == 200
        assert b"censusConsentRoot" not in response.data

    def test_admin_sees_prompt_after_v1_decline(self, admin_authenticated_client, installation_config, monkeypatch):
        monkeypatch.delenv("ENABLE_TELEMETRY", raising=False)
        installation_config._config = {
            "setup_complete": True,
            "telemetry_enabled": False,
            "census_consent_version": 1,
        }
        installation_config._save_config()

        response = admin_authenticated_client.get("/")
        assert response.status_code == 200
        assert b"censusConsentRoot" in response.data
        assert b"censusConsentSnoozed:v3" in response.data

    def test_admin_sees_prompt_after_v2_decline(self, admin_authenticated_client, installation_config, monkeypatch):
        monkeypatch.delenv("ENABLE_TELEMETRY", raising=False)
        installation_config._config = {
            "setup_complete": True,
            "telemetry_enabled": False,
            "census_consent_version": 2,
        }
        installation_config._save_config()

        response = admin_authenticated_client.get("/")
        assert response.status_code == 200
        assert b"censusConsentRoot" in response.data
        assert b"censusConsentSnoozed:v3" in response.data

    def test_prompt_hidden_when_already_sharing(self, admin_authenticated_client, installation_config, monkeypatch):
        monkeypatch.delenv("ENABLE_TELEMETRY", raising=False)
        installation_config._config = {
            "setup_complete": True,
            "telemetry_enabled": True,
            "census_consent_version": 1,
        }
        installation_config._save_config()

        response = admin_authenticated_client.get("/")
        assert response.status_code == 200
        assert b"censusConsentRoot" not in response.data


def test_locale_is_the_app_language_not_the_container_lang(app, monkeypatch):
    from app.telemetry.service import _normalize_locale

    monkeypatch.setenv("LANG", "C.UTF-8")
    with app.app_context():
        monkeypatch.setitem(app.config, "BABEL_DEFAULT_LOCALE", "nl")
        assert _normalize_locale() == "nl"
