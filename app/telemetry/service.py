"""
Consent-aware install census client (Home Assistant–style).

- Preference-gated: nothing is sent unless sharing is enabled (new installs
  default on; Admin/setup can disable anytime).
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
from typing import Any, Dict, List, Optional
from urllib import error as urlerror
from urllib import request
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

CENSUS_SCHEMA_VERSION = 3
CENSUS_APP = "timetracker"

CENSUS_EVENTS = frozenset({"first_seen", "heartbeat", "upgraded", "goodbye"})

CENSUS_FEATURES = ("invoicing", "kanban", "api", "webhooks", "reports", "integrations")
CENSUS_FEATURES_SET = frozenset(CENSUS_FEATURES)

CENSUS_DIMS_KEYS = frozenset(
    {
        "user_count_bucket",
        "auth_mode",
        "db_backend",
        "deploy_target",
        "runtime",
        "features",
    }
)

# previous_version is optional (only on upgraded); sanitizer drops it otherwise
CENSUS_TOP_LEVEL_KEYS = frozenset(
    {
        "schema_version",
        "app",
        "install_id",
        "event",
        "app_version",
        "install_method",
        "platform",
        "architecture",
        "release_channel",
        "locale",
        "previous_version",
        "dims",
    }
)

# Backward-compatible names used by older tests/docs
CENSUS_PAYLOAD_KEYS = CENSUS_TOP_LEVEL_KEYS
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
    """Historical name: same preference gate as install census sharing."""
    from app.utils.telemetry import is_telemetry_enabled

    return is_telemetry_enabled()


def is_census_enabled() -> bool:
    """True when anonymous usage statistics sharing is enabled."""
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
    """The app's language. The container's LANG is always C.UTF-8 and says nothing."""
    raw = ""
    try:
        from flask import current_app, has_app_context

        if has_app_context():
            raw = str(current_app.config.get("BABEL_DEFAULT_LOCALE") or "").strip()
    except Exception:
        pass
    raw = raw or (os.getenv("LANG") or os.getenv("LC_ALL") or "unknown").strip()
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
    """Deploy / install method signal (compose|k8s|docker|native|unknown)."""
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


def _module_not_disabled(module_id: str) -> bool:
    """True when module_id is not in Settings.disabled_module_ids (fail-closed on error)."""
    try:
        from app.models import Settings

        settings = Settings.get_settings()
        disabled = getattr(settings, "disabled_module_ids", None) or []
        if not isinstance(disabled, list):
            return True
        return module_id not in disabled
    except Exception:
        return False


def _features() -> List[str]:
    """
    Detect enabled feature areas (hybrid). Existence / module-enabled only — never counts.
    Each check is isolated; failures omit that feature only.
    """
    found: List[str] = []

    # Module-based: invoicing, kanban, reports
    for feature, module_id in (
        ("invoicing", "invoices"),
        ("kanban", "kanban"),
        ("reports", "reports"),
    ):
        try:
            if _module_not_disabled(module_id):
                found.append(feature)
        except Exception:
            pass

    # Existence-based: api, webhooks, integrations
    try:
        from app.models.api_token import ApiToken

        if ApiToken.query.filter_by(is_active=True).first() is not None:
            found.append("api")
    except Exception:
        pass

    try:
        from app.models.webhook import Webhook

        if Webhook.query.filter_by(is_active=True).first() is not None:
            found.append("webhooks")
    except Exception:
        pass

    try:
        from app.models.integration import Integration

        if Integration.query.filter_by(is_active=True).first() is not None:
            found.append("integrations")
    except Exception:
        pass

    # Allowlist + stable order
    allowed = [f for f in CENSUS_FEATURES if f in found]
    return allowed


def _sanitize_census_payload(data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """
    Drop undeclared keys; enforce feature allowlist; strip previous_version unless upgraded.
    Returns None if event is unknown / missing.
    """
    if not isinstance(data, dict):
        return None

    event = data.get("event")
    if event not in CENSUS_EVENTS:
        return None

    clean: Dict[str, Any] = {}
    for key in CENSUS_TOP_LEVEL_KEYS:
        if key == "previous_version":
            continue
        if key == "dims":
            continue
        if key in data:
            clean[key] = data[key]

    clean["event"] = event
    clean["schema_version"] = CENSUS_SCHEMA_VERSION
    clean["app"] = CENSUS_APP

    if event == "upgraded":
        prev = data.get("previous_version")
        if prev is not None and str(prev).strip():
            clean["previous_version"] = str(prev)[:64]

    raw_dims = data.get("dims")
    dims_in = raw_dims if isinstance(raw_dims, dict) else {}
    dims: Dict[str, Any] = {}
    for key in CENSUS_DIMS_KEYS:
        if key == "features":
            continue
        if key in dims_in:
            dims[key] = dims_in[key]

    raw_features = dims_in.get("features", [])
    if not isinstance(raw_features, (list, tuple)):
        raw_features = []
    seen = set()
    features: List[str] = []
    for f in raw_features:
        if f in CENSUS_FEATURES_SET and f not in seen:
            seen.add(f)
            features.append(f)
    # Stable order matching CENSUS_FEATURES
    dims["features"] = [f for f in CENSUS_FEATURES if f in seen]

    clean["dims"] = dims
    # Return with sorted top-level keys for stable JSON
    return {k: clean[k] for k in sorted(clean.keys())}


def _build_census_payload(event_kind: str, previous_version: Optional[str] = None) -> Dict[str, Any]:
    from app.config.analytics_defaults import get_analytics_config
    from app.utils.installation import get_installation_config

    if event_kind not in CENSUS_EVENTS:
        raise ValueError(f"invalid census event: {event_kind}")

    config = get_analytics_config()
    inst = get_installation_config()
    locale = _normalize_locale()
    # Prefer en_US style (5 chars) when available
    if len(locale) >= 5 and locale[2:3] in ("_", "-"):
        locale = locale[:5].replace("-", "_")

    install_method = _deploy_target()
    payload: Dict[str, Any] = {
        "schema_version": CENSUS_SCHEMA_VERSION,
        "app": CENSUS_APP,
        "install_id": str(inst.get_install_id()),
        "event": event_kind,
        "app_version": str(config.get("app_version") or "unknown")[:64],
        "install_method": install_method,
        "platform": (platform.system() or "unknown")[:64],
        "architecture": (platform.machine() or "unknown")[:64],
        "release_channel": (os.getenv("RELEASE_CHANNEL") or "default")[:32],
        "locale": locale,
        "dims": {
            "user_count_bucket": _user_count_bucket(),
            "auth_mode": _auth_mode(),
            "db_backend": _db_backend(),
            "deploy_target": install_method,
            "runtime": _runtime(),
            "features": _features(),
        },
    }
    if event_kind == "upgraded" and previous_version:
        payload["previous_version"] = str(previous_version)[:64]

    sanitized = _sanitize_census_payload(payload)
    if sanitized is None:
        raise ValueError(f"invalid census event: {event_kind}")
    return sanitized


# Alias for older call sites / tests
def _build_base_telemetry_payload(event_kind: str) -> Dict[str, Any]:
    return _build_census_payload(event_kind)


def _census_ping_url() -> Optional[str]:
    from app.config.analytics_defaults import get_analytics_config

    base = (get_analytics_config().get("census_url") or "").strip().rstrip("/")
    if not base:
        return None
    return f"{base}/v1/ping"


def _record_reported_version(app_version: str) -> None:
    """Persist last successfully reported app version (best-effort)."""
    try:
        from app.utils.installation import get_installation_config

        get_installation_config().set_last_reported_version(str(app_version)[:64])
    except Exception:
        pass


def _post_census_payload(payload: Dict[str, Any]) -> bool:
    """POST fixed census JSON. Fail-open: never raise to callers."""
    clean = _sanitize_census_payload(payload)
    if not clean:
        if _census_debug_logging_enabled():
            logger.info("census.skip reason=invalid_payload event=%s", (payload or {}).get("event"))
        return False

    url = _census_ping_url()
    if not url:
        if _census_debug_logging_enabled():
            logger.info("census.skip reason=missing_census_url event=%s", clean.get("event"))
        return False

    body = json.dumps(clean, separators=(",", ":"), sort_keys=True).encode("utf-8")
    # Log exact payload for admin transparency (no secrets in schema)
    logger.info("census.send url=%s payload=%s", urlparse(url)._replace(query="", fragment="").geturl(), clean)

    req = request.Request(
        url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            "User-Agent": f"TimeTracker-Census/{clean.get('app_version', 'unknown')}",
        },
    )
    try:
        with request.urlopen(req, timeout=5) as response:
            status = getattr(response, "status", None) or response.getcode()
            ok = int(status) in (200, 204)
            if _census_debug_logging_enabled() or ok:
                logger.info("census.ok event=%s status=%s", clean.get("event"), status)
            if ok:
                _record_reported_version(str(clean.get("app_version") or "unknown"))
            return ok
    except urlerror.HTTPError as exc:
        logger.warning("census.fail event=%s status=%s", clean.get("event"), exc.code)
        return False
    except Exception as exc:
        logger.warning("census.fail event=%s error=%s", clean.get("event"), exc)
        return False


def send_base_telemetry(payload: Dict[str, Any]) -> bool:
    """
    Send a census payload.

    Accepts either the new schema or a legacy base_telemetry dict (maps ``_event``).
    Always rebuilds from the event name so undeclared caller fields are never posted.
    """
    if not is_census_enabled():
        return False

    data = dict(payload) if payload else {}
    if "_event" in data and "event" not in data:
        raw = str(data.pop("_event"))
        if raw.endswith("first_seen"):
            data["event"] = "first_seen"
        elif "goodbye" in raw:
            data["event"] = "goodbye"
        elif "upgraded" in raw:
            data["event"] = "upgraded"
        else:
            data["event"] = "heartbeat"

    event = data.get("event")
    if event not in CENSUS_EVENTS:
        if data.get("install_id"):
            event = "heartbeat"
        else:
            return False

    previous_version = data.get("previous_version") if event == "upgraded" else None
    try:
        return _post_census_payload(_build_census_payload(event, previous_version=previous_version))
    except Exception:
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


def send_base_upgraded_if_needed() -> bool:
    """
    Send upgraded when the stored last-reported version differs from the current version.

    First run with no stored version only records the version (no event — previous unknown).
    """
    if not is_census_enabled():
        return False

    try:
        from app.config.analytics_defaults import get_analytics_config
        from app.utils.installation import get_installation_config

        config = get_analytics_config()
        current = str(config.get("app_version") or "unknown")[:64]
        inst = get_installation_config()
        previous = (inst.get_last_reported_version() or "").strip()

        if not previous:
            # Bootstrap: remember version without claiming an upgrade from unknown
            inst.set_last_reported_version(current)
            return False

        if previous == current:
            return False

        payload = _build_census_payload("upgraded", previous_version=previous)
        return _post_census_payload(payload)
    except Exception:
        return False


def send_base_goodbye() -> bool:
    """
    Send goodbye when the user opts out. Call while census is still enabled
    (before clearing the preference). Fail-open / best-effort.
    """
    if not is_census_enabled():
        return False
    try:
        payload = _build_census_payload("goodbye")
        return _post_census_payload(payload)
    except Exception:
        return False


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
