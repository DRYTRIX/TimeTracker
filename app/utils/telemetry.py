"""
Telemetry utility wrappers.

Legacy helper names are preserved for compatibility and delegated to the
consent-aware install census client.
"""

import hashlib
import json
import os
import platform
import time
from typing import Optional


def get_telemetry_fingerprint() -> str:
    """
    Generate an anonymized fingerprint for this installation.

    Returns a SHA-256 hash that:
    - Uniquely identifies this installation
    - Cannot be reversed to identify the server
    - Uses installation-specific salt (generated once, persisted)
    """
    try:
        # Import via re-export to allow tests to patch app.utils.telemetry.get_installation_config
        from app.utils.telemetry import get_installation_config  # type: ignore

        # Get installation-specific salt (generated once and stored)
        installation_config = get_installation_config()
        salt = installation_config.get_installation_salt()
    except Exception:
        # Fallback to environment variable if installation config fails
        salt = os.getenv("TELE_SALT", "8f4a7b2e9c1d6f3a5e8b4c7d2a9f6e3b1c8d5a7f2e9b4c6d3a8f5e1b7c4d9a2f")

    node = platform.node() or "unknown"
    fingerprint = hashlib.sha256((node + salt).encode()).hexdigest()
    return fingerprint


def is_telemetry_enabled() -> bool:
    """
    Check if telemetry is enabled.

    When ``ENABLE_TELEMETRY`` is set in the environment (tests/ops override or
    kill-switch), that value wins. When unset, use the Admin/setup preference
    from installation config (new installs default on; missing preference stays
    off until consent is answered).
    """
    # Environment variable takes precedence for tests/CI and explicit overrides
    env_value = os.getenv("ENABLE_TELEMETRY")
    if env_value is not None:
        enabled = env_value.lower()
        return enabled in ("true", "1", "yes", "on")

    try:
        # Import here to avoid circular imports
        from app.utils.installation import get_installation_config

        # Get user preference from installation config
        installation_config = get_installation_config()
        if installation_config.is_setup_complete():
            return installation_config.get_telemetry_preference()
    except Exception:
        pass

    # No phone-home before setup completes or when preference is unset
    return False


# Re-export helper for tests to patch
try:
    from app.utils.installation import get_installation_config  # type: ignore
except Exception:

    def get_installation_config():  # type: ignore
        raise RuntimeError("installation config unavailable")


def send_telemetry_ping(event_type: str = "install", extra_data: Optional[dict] = None) -> bool:
    """
    Send an install census ping when sharing is enabled.

    ``install`` maps to first_seen (idempotent); other types map to heartbeat.
    ``extra_data`` is ignored for the fixed census schema (kept for API compat).
    """
    if not is_telemetry_enabled():
        return False

    try:
        from app.config.analytics_defaults import has_census_configured
        from app.telemetry.service import send_base_first_seen, send_base_heartbeat

        if not has_census_configured():
            return False
        if event_type == "install":
            return bool(send_base_first_seen() or send_base_heartbeat())
        return bool(send_base_heartbeat())
    except Exception:
        return False


def send_install_ping() -> bool:
    """Send first_seen (or heartbeat) when telemetry is first enabled."""
    return send_telemetry_ping(event_type="install")


def send_census_on_opt_in() -> bool:
    """
    Send census events immediately after sharing is enabled.

    Tries first_seen (idempotent), then upgraded-if-needed, then always a
    heartbeat so the install appears in the census without waiting for the
    daily job or being blocked by a legacy /data/telemetry_sent marker.
    """
    if not is_telemetry_enabled():
        return False

    try:
        from app.config.analytics_defaults import has_census_configured
        from app.telemetry.service import send_base_first_seen, send_base_heartbeat, send_base_upgraded_if_needed

        if not has_census_configured():
            return False

        send_base_first_seen()
        send_base_upgraded_if_needed()
        return bool(send_base_heartbeat())
    except Exception:
        return False


def send_update_ping(old_version: str, new_version: str) -> bool:
    """Send an upgraded census event when the app version changes (when sharing)."""
    if not is_telemetry_enabled():
        return False
    try:
        from app.config.analytics_defaults import has_census_configured
        from app.telemetry.service import send_base_upgraded_if_needed
        from app.utils.installation import get_installation_config

        if not has_census_configured():
            return False
        # Ensure previous version is stored so upgraded can fire (compat with callers)
        inst = get_installation_config()
        if old_version and not inst.get_last_reported_version():
            inst.set_last_reported_version(str(old_version)[:64])
        return bool(send_base_upgraded_if_needed())
    except Exception:
        return False


def send_health_ping() -> bool:
    """Send a periodic census heartbeat."""
    return send_telemetry_ping(event_type="health")


def should_send_telemetry(marker_file: str = "/data/telemetry_sent") -> bool:
    """
    Check if telemetry should be sent based on marker file.

    Args:
        marker_file: Path to the marker file

    Returns:
        True if telemetry should be sent (not sent before or file doesn't exist)
    """
    if not is_telemetry_enabled():
        return False

    return not os.path.exists(marker_file)


def mark_telemetry_sent(marker_file: str = "/data/telemetry_sent") -> None:
    """
    Create a marker file indicating telemetry has been sent.

    Args:
        marker_file: Path to the marker file
    """
    try:
        # Ensure directory exists
        marker_dir = os.path.dirname(marker_file)
        if marker_dir and not os.path.exists(marker_dir):
            os.makedirs(marker_dir, exist_ok=True)

        # Create marker file with metadata
        # Read version from setup.py via analytics config
        from app.config.analytics_defaults import get_analytics_config

        analytics_config = get_analytics_config()
        app_version = analytics_config.get("app_version")
        with open(marker_file, "w") as f:
            json.dump({"version": app_version, "fingerprint": get_telemetry_fingerprint(), "sent_at": time.time()}, f)
    except Exception:
        # Silently fail - marker file is not critical
        pass


def check_and_send_telemetry() -> bool:
    """
    Check if telemetry should be sent and send it if appropriate.

    This is a convenience function that:
    1. Checks if telemetry is enabled
    2. Checks if telemetry has been sent before
    3. Sends telemetry if appropriate
    4. Marks telemetry as sent

    Returns:
        True if telemetry was sent, False otherwise
    """
    if not is_telemetry_enabled():
        return False

    marker_file = os.getenv("TELEMETRY_MARKER_FILE", "/data/telemetry_sent")

    if should_send_telemetry(marker_file):
        success = send_install_ping()
        if success:
            mark_telemetry_sent(marker_file)
        return success

    return False
