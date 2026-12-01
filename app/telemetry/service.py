"""
Consent-aware install census client (Home Assistant–style).

- Opt-in only: nothing is sent unless the admin enabled anonymous usage statistics.
- Fixed JSON schema posted to the first-party census receiver (no Grafana/OTLP).
- Detailed product event streaming is a no-op (local consent helpers retained).
"""

from __future__ import annotations

import json
import logging
import os
import platform
import sys
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from urllib import error as urlerror
from urllib import request
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

CENSUS_SCHEMA_VERSION = 2
CENSUS_PAYLOAD_KEYS = frozenset(
    {
        "install_id",
        "event",
        "app_version",
        "deployment_type",
        "platform",
        "architecture",
        "release_channel",
        "locale",
        "schema_version",
        "user_count_bucket",
        "auth_mode",
        "db_backend",
        "deploy_target",
        "runtime",
    }
)

# Backward-compatible name used by older tests/docs
BASE_SCHEMA_KEYS = CENSUS_PAYLOAD_KEYS

_AUTH_MODE_MAP = {
    "local": "local",
    "oidc": "oidc",
    "ldap": "ldap",
    "saml": "saml",
    "none": "none",
    "all": "all",
    "both": "local+oidc",
}


def is_detailed_analytics_enabled() -> bool:
    """Historical name: same opt-in gate as install census sharing."""
    from app.utils.telemetry import is_telemetry_enabled

    return is_telemetry_enabled()


def is_census_enabled() -> bool:
    """True when the admin opted in to share anonymous usage statistics."""
    from app.utils.telemetry import is_telemetry_enabled

    return is_telemetry_enabled()


def _census_debug_logging_enabled() -> bool:
    return (os.getenv("CENSUS_DEBUG_LOGGING", "") or os.getenv("OTEL_DEBUG_LOGGING", "false")).strip().lower() in {
        "1",
        "true",
        "yes",
        "on",
    }


def _normalize_locale() -> str:
    raw = (os.getenv("LANG") or os.getenv("LC_ALL") or "unknown").strip()
    if not raw or raw == "unknown":
        return "unknown"
    # Strip encoding suffix (en_US.UTF-8 -> en_US) and keep up to 16 chars
    base = raw.split(".", 1)[0].replace("-", "_")
    return (base or "unknown")[:16]


def _bucket_user_count(n: int) -> str:
    if n <= 0:
        return "0"
    if n == 1:
        return "1"
    if n <= 5:
        return "2-5"
    if n <= 20:
        return "6-20"
    if n <= 50:
        return "21-50"
    if n <= 100:
        return "51-100"
    return "101+"


def _user_count_bucket() -> str:
    """Active account seats on this instance, as a coarse bucket (never an exact count)."""
    try:
        from app.models import User

        n = User.query.filter_by(is_active=True).count()
        return _bucket_user_count(int(n))
    except Exception:
        return "unknown"


def _auth_mode() -> str:
    """Map AUTH_METHOD to census enum; never include issuer URL or LDAP host."""
    try:
        from flask import current_app

        from app.utils.auth_method import normalize_auth_method

        raw = current_app.config.get("AUTH_METHOD", "local")
        method = normalize_auth_method(raw)
        return _AUTH_MODE_MAP.get(method, "unknown")
    except Exception:
        return "unknown"


def _db_backend() -> str:
    """SQLAlchemy dialect name mapped to a coarse backend enum."""
    try:
        from app import db

        name = (db.session.get_bind().dialect.name or "").strip().lower()
        if name in ("sqlite",):
            return "sqlite"
        if name in ("postgresql", "postgres"):
            return "postgres"
        if name in ("mysql", "mariadb"):
            return "mysql"
        if name:
            return "other"
        return "unknown"
    except Exception:
        return "unknown"


def _deploy_target() -> str:
    """Finer deploy signal than deployment_type (docker|native)."""
    try:
        if os.environ.get("KUBERNETES_SERVICE_HOST"):
            return "k8s"
        in_docker = os.path.exists("/.dockerenv")
        if in_docker and (os.environ.get("COMPOSE_PROJECT_NAME") or os.environ.get("COMPOSE_FILE")):
            return "compose"
        if in_docker:
            return "docker"
        return "native"
    except Exception:
        return "unknown"


def _runtime() -> str:
    try:
        return f"{sys.version_info.major}.{sys.version_info.minor}"
    except Exception:
        return "unknown"


def _build_census_payload(event_kind: str) -> Dict[str, Any]:
    from app.config.analytics_defaults import get_analytics_config
    from app.utils.installation import get_installation_config

    if event_kind not in ("first_seen", "heartbeat"):
        raise ValueError(f"invalid census event: {event_kind}")

    config = get_analytics_config()
    inst = get_installation_config()
    locale = _normalize_locale()
    # Prefer en_US style (5 chars) when available
    if len(locale) >= 5 and locale[2:3] in ("_", "-"):
        locale = locale[:5].replace("-", "_")

    payload = {
        "install_id": str(inst.get_install_id()),
        "event": event_kind,
        "app_version": str(config.get("app_version") or "unknown")[:64],
        "deployment_type": "docker" if os.path.exists("/.dockerenv") else "native",
        "platform": (platform.system() or "unknown")[:64],
        "architecture": (platform.machine() or "unknown")[:64],
        "release_channel": (os.getenv("RELEASE_CHANNEL") or "default")[:32],
        "locale": locale,
        "schema_version": CENSUS_SCHEMA_VERSION,
        "user_count_bucket": _user_count_bucket(),
        "auth_mode": _auth_mode(),
        "db_backend": _db_backend(),
        "deploy_target": _deploy_target(),
        "runtime": _runtime(),
    }
    return {k: payload[k] for k in sorted(CENSUS_PAYLOAD_KEYS)}


# Alias for older call sites / tests
def _build_base_telemetry_payload(event_kind: str) -> Dict[str, Any]:
    return _build_census_payload(event_kind)


def _census_ping_url() -> Optional[str]:
    from app.config.analytics_defaults import get_analytics_config

    base = (get_analytics_config().get("census_url") or "").strip().rstrip("/")
    if not base:
        return None
    return f"{base}/v1/ping"


def _post_census_payload(payload: Dict[str, Any]) -> bool:
    """POST fixed census JSON. Fail-open: never raise to callers."""
    url = _census_ping_url()
    if not url:
        if _census_debug_logging_enabled():
            logger.info("census.skip reason=missing_census_url event=%s", payload.get("event"))
        return False

    body = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    # Log exact payload for admin transparency (no secrets in schema)
    logger.info("census.send url=%s payload=%s", urlparse(url)._replace(query="", fragment="").geturl(), payload)

    req = request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": f"TimeTracker-Census/{payload.get('app_version', 'unknown')}",
        },
    )
    try:
        with request.urlopen(req, timeout=5) as response:
            status = getattr(response, "status", None) or response.getcode()
            ok = int(status) in (200, 204)
            if _census_debug_logging_enabled() or ok:
                logger.info("census.ok event=%s status=%s", payload.get("event"), status)
            return ok
    except urlerror.HTTPError as exc:
        logger.warning("census.fail event=%s status=%s", payload.get("event"), exc.code)
        return False
    except Exception as exc:
        logger.warning("census.fail event=%s error=%s", payload.get("event"), exc)
        return False


def send_base_telemetry(payload: Dict[str, Any]) -> bool:
    """
    Send a census payload.

    Accepts either the new schema or a legacy base_telemetry dict (maps ``_event``).
    """
    if not is_census_enabled():
        return False

    data = dict(payload)
    if "_event" in data and "event" not in data:
        raw = str(data.pop("_event"))
        if raw.endswith("first_seen"):
            data["event"] = "first_seen"
        else:
            data["event"] = "heartbeat"

    # Rebuild to guarantee allowlisted keys only when possible
    event = data.get("event")
    if event in ("first_seen", "heartbeat") and set(data.keys()) >= CENSUS_PAYLOAD_KEYS:
        clean = {k: data[k] for k in CENSUS_PAYLOAD_KEYS}
        return _post_census_payload(clean)

    if event in ("first_seen", "heartbeat"):
        try:
            return _post_census_payload(_build_census_payload(event))
        except Exception:
            return False

    if data.get("install_id"):
        # Legacy callers: force rebuild as heartbeat
        return _post_census_payload(_build_census_payload("heartbeat"))
    return False


def send_base_first_seen() -> bool:
    """Send first_seen once per install when census is opted in."""
    if not is_census_enabled():
        return False

    from app.utils.installation import get_installation_config

    inst = get_installation_config()
    if inst.get_base_first_seen_sent_at():
        return False

    payload = _build_census_payload("first_seen")
    if _post_census_payload(payload):
        inst.set_base_first_seen_sent_at(datetime.now(timezone.utc).isoformat())
        return True
    return False


def send_base_heartbeat() -> bool:
    """Daily heartbeat when census is opted in."""
    if not is_census_enabled():
        return False
    payload = _build_census_payload("heartbeat")
    return _post_census_payload(payload)


def identify_user(user_id: Any, properties: Optional[Dict[str, Any]] = None) -> None:
    """No-op: detailed product analytics streaming removed (census-only)."""
    return


def send_analytics_event(user_id: Any, event_name: str, properties: Optional[Dict[str, Any]] = None) -> None:
    """No-op: detailed product analytics streaming removed (census-only)."""
    return


def event_category_for_event_name(event_name: str) -> str:
    """Kept for callers that categorize event names locally."""
    if event_name.startswith("$"):
        return "analytics"
    if "." in event_name:
        return event_name.split(".", 1)[0]
    return "general"
