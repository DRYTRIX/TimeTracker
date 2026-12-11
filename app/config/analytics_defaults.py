"""
Analytics / census configuration for TimeTracker.

Census URL is embedded at build time for official release images so
installations can phone home to the first-party install census. Values cannot
be overridden via environment for the baked-in URL (operators who want zero
egress disable sharing in Admin or set ENABLE_TELEMETRY=false).

Key Privacy Protections:
- Telemetry / census is OPT-OUT for new installs (on by default; disable anytime)
- No personally identifiable information is ever collected
- Users can disable anytime via admin dashboard
- Payload schema is fixed and documented

DO NOT commit a production census URL unless intentional for official builds —
placeholders are injected at release build time only.
"""

# Install census receiver base URL (no trailing slash), e.g. https://analytics.timetracker.drytrix.com
# Replaced by GitHub Actions: CENSUS_URL_PLACEHOLDER
CENSUS_URL_DEFAULT = "%%CENSUS_URL_PLACEHOLDER%%"

# Sentry Configuration
# Replaced by GitHub Actions: SENTRY_DSN_PLACEHOLDER
SENTRY_DSN_DEFAULT = "%%SENTRY_DSN_PLACEHOLDER%%"
SENTRY_TRACES_RATE_DEFAULT = "0.1"

# Telemetry Configuration (new installs; Admin/setup preference still gates sends)
TELE_ENABLED_DEFAULT = "true"

# Dockerfile default ARG APP_VERSION=dev-0; treat as unset so setup.py is used in generic images.
_DOCKER_DEFAULT_APP_VERSION_PLACEHOLDER = "dev-0"


def get_version_from_setup():
    """
    Get the application version from setup.py.

    setup.py is the SINGLE SOURCE OF TRUTH for version information.
    Override at runtime with TIMETRACKER_VERSION or APP_VERSION (e.g. CI/containers).
    The Docker build default ``dev-0`` is ignored so the version from setup.py is shown
    when no real override is set.
    """
    import os
    import re

    tt = (os.environ.get("TIMETRACKER_VERSION") or "").strip()
    app_v = (os.environ.get("APP_VERSION") or "").strip()
    ph = _DOCKER_DEFAULT_APP_VERSION_PLACEHOLDER
    if tt and tt != ph:
        return tt
    if app_v and app_v != ph:
        return app_v

    possible_paths = []

    try:
        base_path = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
        possible_paths.append(os.path.join(base_path, "setup.py"))
    except Exception:
        pass

    try:
        possible_paths.append(os.path.join(os.getcwd(), "setup.py"))
    except Exception:
        pass

    try:
        project_root = os.getenv("PROJECT_ROOT") or os.getenv("APP_ROOT")
        if project_root:
            possible_paths.append(os.path.join(project_root, "setup.py"))
    except Exception:
        pass

    try:
        current = os.path.dirname(__file__)
        for _ in range(5):
            current = os.path.dirname(current)
            setup_path = os.path.join(current, "setup.py")
            if os.path.exists(setup_path):
                possible_paths.append(setup_path)
                break
    except Exception:
        pass

    for setup_path in possible_paths:
        try:
            if os.path.exists(setup_path):
                with open(setup_path, "r", encoding="utf-8") as f:
                    content = f.read()
                version_match = re.search(r'version\s*=\s*[\'"]([^\'"]+)[\'"]', content)
                if version_match:
                    return version_match.group(1)
        except Exception:
            continue

    return "unknown"


_get_version_from_setup = get_version_from_setup


def _is_placeholder(value: str) -> bool:
    return bool(value) and value.startswith("%%") and value.endswith("%%")


def get_analytics_config():
    """
    Get analytics / census configuration.

    Census URL is embedded at build time for official images. Users control
    whether anything is sent via the Admin/setup preference (on by default for
    new installs; disable anytime).
    """
    census_url = CENSUS_URL_DEFAULT if not _is_placeholder(CENSUS_URL_DEFAULT) else ""
    census_url = (census_url or "").rstrip("/")

    sentry_dsn = SENTRY_DSN_DEFAULT if not _is_placeholder(SENTRY_DSN_DEFAULT) else ""
    app_version = get_version_from_setup()

    return {
        "census_url": census_url,
        "sentry_dsn": sentry_dsn,
        "sentry_traces_rate": float(SENTRY_TRACES_RATE_DEFAULT),
        "app_version": app_version,
        "telemetry_enabled_default": True,
        # Legacy keys kept empty so old callers do not see baked-in Grafana OTLP
        "otel_exporter_otlp_endpoint": "",
        "otel_exporter_otlp_token": "",
    }


def has_census_configured() -> bool:
    """True if a census base URL was embedded at build time."""
    return not _is_placeholder(CENSUS_URL_DEFAULT) and bool(CENSUS_URL_DEFAULT.strip())


def has_analytics_configured() -> bool:
    """Backward-compatible alias: census URL present."""
    return has_census_configured()
