# Telemetry Architecture

TimeTracker uses an **opt-in install census** (Home Assistant style). There is **no Grafana / OTLP phone-home** for product telemetry.

## Overview

| Layer | When | Purpose | Data |
|-------|------|---------|------|
| **Install census** | Only when admin opts in | Active installs, version/platform mix, coarse scale/stack dims | Fixed JSON to first-party `POST /v1/ping` |
| **Operator OTLP** | Only if operator sets `OTEL_EXPORTER_OTLP_*` | Their own traces/metrics | Operator-owned collector |
| **Prometheus** | Local scrape `/metrics` | Instance health | Stays on the install |

- **Consent:** `installation.json` (`telemetry_enabled`) and Admin → Settings / Usage statistics. Env `ENABLE_TELEMETRY` overrides for tests/ops.
- **Identifier:** Random `install_id` UUID in installation config.

## Install census (opt-in)

- **Schema version:** `2` (receiver also accepts legacy `1` during rollout).
- **Base fields:** `install_id`, `event` (`first_seen` \| `heartbeat`), `app_version`, `deployment_type` (`docker` \| `native`), `platform`, `architecture`, `release_channel`, `locale`, `schema_version`.
- **Schema v2 dims (enums / buckets only):**
  - `user_count_bucket` — active account seats on this instance: `0`, `1`, `2-5`, `6-20`, `21-50`, `51-100`, `101+`, or `unknown` (never an exact integer)
  - `auth_mode` — `local`, `oidc`, `ldap`, `saml`, `none`, `local+oidc`, `local+ldap`, `oidc+ldap`, `all`, `unknown` (from `AUTH_METHOD`; `both` → `local+oidc`)
  - `db_backend` — `sqlite`, `postgres`, `mysql`, `other`, `unknown`
  - `deploy_target` — `docker`, `compose`, `k8s`, `native`, `unknown` (finer than `deployment_type`)
  - `runtime` — Python `major.minor` (e.g. `3.12`) or `unknown`
- **Sink:** Baked-in `CENSUS_URL` at release build → `{CENSUS_URL}/v1/ping`.
- **Client:** [`app/telemetry/service.py`](../app/telemetry/service.py) — gated by opt-in; logs exact payload; 5s timeout; fail-open (dim helpers return `unknown` on error).
- **Receiver:** project-hosted census service — upsert one row per install, 60-day idle TTL, auth-gated aggregates.
- **No PII:** No emails, hostnames, URLs, OIDC issuer URLs, LDAP hosts, exact user counts, or project/time content. Country (if any) is derived server-side from edge headers; raw IP is not stored on the install record.

### Release order

Deploy a census receiver that accepts **schema 1 and 2** **before** shipping a TimeTracker release that sends `schema_version: 2`. Older images keep sending v1 until upgraded.

## What was removed

- Baked-in Grafana Cloud OTLP endpoint/token
- Always-on “base telemetry” to a vendor sink
- Detailed product event streaming over OTLP (census-only)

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
