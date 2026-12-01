"""
Privacy-aware install census (opt-in) and local helpers.

- Census ping (first_seen / heartbeat): only when the admin opts in.
- Detailed product event streaming: no-op in v1 (helpers retained for API stability).
"""

from app.telemetry.service import (
    is_census_enabled,
    is_detailed_analytics_enabled,
    send_analytics_event,
    send_base_first_seen,
    send_base_heartbeat,
    send_base_telemetry,
)

__all__ = [
    "is_census_enabled",
    "is_detailed_analytics_enabled",
    "send_analytics_event",
    "send_base_first_seen",
    "send_base_heartbeat",
    "send_base_telemetry",
]
