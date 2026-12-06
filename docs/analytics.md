# Analytics and Monitoring

TimeTracker provides privacy-aware monitoring locally, plus an **opt-in install census** to the first-party receiver. There is **no Grafana Cloud OTLP phone-home**.

## Overview

1. **Structured JSON Logging** — Application event logs in `logs/app.jsonl`
2. **Sentry Integration** — Error monitoring (optional; DSN)
3. **Prometheus Metrics** — Runtime metrics at `/metrics`
4. **Install census** — Opt-in anonymous `POST /v1/ping` to the project census URL
5. **Operator OTLP** — Optional export when *you* set `OTEL_EXPORTER_OTLP_*`

## Install census (opt-in)

When an admin enables “Share anonymous usage statistics”:

- `first_seen` once per install, then a daily `heartbeat`
- Payload (`schema_version` 2): `install_id`, `app_version`, `deployment_type`, `platform`, `architecture`, `release_channel`, `locale`, plus `user_count_bucket`, `auth_mode`, `db_backend`, `deploy_target`, `runtime`
- Official release images embed `CENSUS_URL`; source builds without it never phone home
- Census receiver must accept schema 2 before this client ships in a release image

See [telemetry-architecture.md](telemetry-architecture.md). The census service is hosted by the project; installs only opt in — they do not run a census server.

## Configuration

```bash
# Prefer Admin → Settings / Usage statistics for opt-in.
# Optional ops override / kill-switch (when set, overrides UI preference):
# ENABLE_TELEMETRY=true
# ENABLE_TELEMETRY=false

# Optional error monitoring
SENTRY_DSN=
SENTRY_TRACES_RATE=0.1

# Optional: your own OTLP collector (not required for census)
OTEL_EXPORTER_OTLP_ENDPOINT=
OTEL_EXPORTER_OTLP_TOKEN=

# Support / checkout links (optional; defaults in app/config.py)
SUPPORT_PURCHASE_URL=https://timetracker.drytrix.com/support
SUPPORT_PORTAL_BASE=https://timetracker.drytrix.com
```

## Troubleshooting

- No census pings: confirm opt-in is enabled, the image has a baked `CENSUS_URL`, and egress to that host is allowed
- Check app logs for `census.send` / `census.fail` lines (exact payload is logged on send)
- Operator OTLP not exporting: set both `OTEL_EXPORTER_OTLP_ENDPOINT` and `OTEL_EXPORTER_OTLP_TOKEN`
