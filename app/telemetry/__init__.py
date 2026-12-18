"""
Privacy-aware install census (opt-out for new installs) and local helpers.

- Census ping (first_seen / heartbeat / upgraded / goodbye): when sharing is enabled.
- Detailed product event streaming: no-op in v1 (helpers retained for API stability).
"""

from app.telemetry.service import (
    is_census_enabled,
    is_detailed_analytics_enabled,
    send_analytics_event,
    send_base_first_seen,
    send_base_goodbye,
    send_base_heartbeat,
    send_base_telemetry,
    send_base_upgraded_if_needed,
)

__all__ = [
    "is_census_enabled",
    "is_detailed_analytics_enabled",
    "send_analytics_event",
    "send_base_first_seen",
    "send_base_goodbye",
    "send_base_heartbeat",
    "send_base_telemetry",
    "send_base_upgraded_if_needed",
]
