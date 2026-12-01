# Telemetry Architecture

TimeTracker uses an **opt-in install census** (Home Assistant style). There is **no Grafana / OTLP phone-home** for product telemetry.

## Overview

| Layer | When | Purpose | Data |
|-------|------|---------|------|
| **Install census** | Only when admin opts in | Active installs, version/platform mix | Fixed JSON to first-party `POST /v1/ping` |
| **Operator OTLP** | Only if operator sets `OTEL_EXPORTER_OTLP_*` | Their own traces/metrics | Operator-owned collector |
| **Prometheus** | Local scrape `/metrics` | Instance health | Stays on the install |

- **Consent:** `installation.json` (`telemetry_enabled`) and Admin → Settings / Usage statistics. Env `ENABLE_TELEMETRY` overrides for tests/ops.
- **Identifier:** Random `install_id` UUID in installation config.

## Install census (opt-in)

- **Schema:** `install_id`, `event` (`first_seen` \| `heartbeat`), `app_version`, `deployment_type`, `platform`, `architecture`, `release_channel`, `locale`, `schema_version` (1).
- **Sink:** Baked-in `CENSUS_URL` at release build → `{CENSUS_URL}/v1/ping`.
- **Client:** [`app/telemetry/service.py`](../app/telemetry/service.py) — gated by opt-in; logs exact payload; 5s timeout; fail-open.
- **Receiver:** project-hosted census service — upsert one row per install, 60-day idle TTL, auth-gated aggregates.
- **No PII:** No emails, hostnames, URLs, project/time content. Country (if any) is derived server-side from edge headers; raw IP is not stored on the install record.

## What was removed

- Baked-in Grafana Cloud OTLP endpoint/token
- Always-on “base telemetry” to a vendor sink
- Detailed product event streaming over OTLP (v1 census-only)

## Implementation map

| Area | Path |
|------|------|
| Census client | `app/telemetry/service.py` |
| Build-time URL | `app/config/analytics_defaults.py` (`CENSUS_URL`) |
| Consent helpers | `app/utils/telemetry.py`, `app/utils/installation.py` |
| Daily job | `app/utils/scheduled_tasks.py` (`send_base_telemetry_heartbeat`) |
| Admin UI | `app/templates/admin/telemetry.html`, Settings → Privacy |
| Receiver | Project-hosted census service (not part of this repo) |

## Operator observability

Set `OTEL_EXPORTER_OTLP_ENDPOINT` + `OTEL_EXPORTER_OTLP_TOKEN` to export traces/metrics to **your** collector. That path is independent of the install census opt-in.
