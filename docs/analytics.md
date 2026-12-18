# Analytics and Monitoring

TimeTracker provides privacy-aware monitoring locally, plus an **opt-out install census** (on by default for new installs) to the first-party receiver. There is **no Grafana Cloud OTLP phone-home**.

## Overview

1. **Structured JSON Logging** — Application event logs in `logs/app.jsonl`
2. **Sentry Integration** — Error monitoring (optional; DSN)
3. **Prometheus Metrics** — Runtime metrics at `/metrics`
4. **Install census** — Anonymous `POST /v1/ping` to the project census URL when sharing is enabled
5. **Operator OTLP** — Optional export when *you* set `OTEL_EXPORTER_OTLP_*`

## Install census (opt-out for new installs)

When sharing is enabled (“Share anonymous usage statistics”):

- `first_seen` once per install, then a daily `heartbeat`
- Payload (`schema_version` 3): `install_id`, `app`, `app_version`, `install_method`, `platform`, `architecture`, `release_channel`, `locale`, plus `dims` (`user_count_bucket`, `auth_mode`, `db_backend`, `deploy_target`, `runtime`, `features`)
- Official release images embed `CENSUS_URL`; source builds without it never phone home
- New installs default to sharing on; uncheck in setup or disable under Admin → Usage statistics
- Existing installs that declined under an older consent version see a one-time re-consent card (not auto-enabled)

See [telemetry-architecture.md](telemetry-architecture.md). The census service is hosted by the project; installs do not run a census server.

## Configuration

```bash
# Prefer Admin → Settings / Usage statistics for the share preference.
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

- No census pings: confirm sharing is enabled, the image has a baked `CENSUS_URL`, and egress to that host is allowed
- Check app logs for `census.send` / `census.fail` lines (exact payload is logged on send)
- Operator OTLP not exporting: set both `OTEL_EXPORTER_OTLP_ENDPOINT` and `OTEL_EXPORTER_OTLP_TOKEN`
