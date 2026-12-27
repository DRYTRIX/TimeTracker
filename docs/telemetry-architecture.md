# Telemetry Architecture

TimeTracker uses an **opt-out install census** for new installs (Home Assistant style phone-home; sharing can be disabled anytime). There is **no Grafana / OTLP phone-home** for product telemetry.

## Overview

| Layer | When | Purpose | Data |
|-------|------|---------|------|
| **Install census** | When sharing is enabled (on by default for new installs) | Active installs, version/platform mix, coarse scale/stack dims | Fixed JSON to first-party `POST /v1/ping` |
| **Operator OTLP** | Only if operator sets `OTEL_EXPORTER_OTLP_*` | Their own traces/metrics | Operator-owned collector |
| **Prometheus** | Local scrape `/metrics` | Instance health | Stays on the install |

- **Consent:** `installation.json` (`telemetry_enabled` + `census_consent_version`) and Admin → Settings / Usage statistics. Leave `ENABLE_TELEMETRY` **unset** so the Admin/setup preference applies; set it only as an ops override or kill-switch (when set, it wins and the re-consent card is suppressed).
- **Identifier:** Random `install_id` UUID in installation config.

### Upgrading from older versions

Before the opt-in census, `telemetry_enabled: false` only meant “no detailed analytics”; the base heartbeat was always sent. After the census change, that flag gated sharing, so most upgrades went silent until re-consent. This release switches **new installs to opt-out** (sharing on by default) and bumps `CENSUS_CONSENT_VERSION` to **3**.

- Installs with `census_consent_version` behind the current `CENSUS_CONSENT_VERSION` (and sharing still off) get a **one-time admin re-consent card** (Share / No thanks / Ask me later). Answering stamps the current version so the prompt does not return. Version **3** re-asks installs that declined under version 1 or 2; installs already sharing are not prompted and are **not** auto-enabled if they previously declined.
- New installs that answer the setup wizard already stamp the consent version and are never prompted again (checkbox checked by default; uncheck to opt out).
- Enabling sharing (wizard, Admin toggle, Settings, or the re-consent card) sends census events immediately (`first_seen` if needed, `upgraded` if needed, then `heartbeat`), so the install does not wait for the 03:00 job.
- On scheduler leadership startup, if `first_seen` was already sent, a heartbeat is sent so restarts/upgrades register without waiting until 03:00.
- Compose files leave `ENABLE_TELEMETRY` unset by default so the Admin/setup preference applies; set `true`/`false` only when you need an explicit override.

## Install census (opt-out for new installs)

- **Schema version:** `3` (receiver should also accept legacy `1`/`2` during rollout).
- **Top-level fields:** `schema_version`, `app` (`timetracker`), `install_id`, `event` (`first_seen` \| `heartbeat` \| `upgraded` \| `goodbye`), `app_version`, `install_method` (`compose` \| `k8s` \| `docker` \| `native` \| `unknown`), `platform`, `architecture`, `release_channel`, `locale`, and (on `upgraded` only) `previous_version`.
- **`dims` (enums / buckets / allowlisted features only):**
  - `user_count_bucket` — active account seats on this instance: `0`, `1`, `2-5`, `6-20`, `21-50`, `51-100`, `101+`, or `unknown` (never an exact integer)
  - `auth_mode` — `local`, `oidc`, `ldap`, `saml`, `none`, `local+oidc`, `local+ldap`, `oidc+ldap`, `all`, `unknown` (from `AUTH_METHOD`; `both` → `local+oidc`)
  - `db_backend` — `sqlite`, `postgres`, `mysql`, `other`, `unknown`
  - `deploy_target` — same enum as `install_method`
  - `runtime` — Python `major.minor` (e.g. `3.12`) or `unknown`
  - `features` — sorted subset of `invoicing`, `kanban`, `api`, `webhooks`, `reports`, `integrations` (module enabled and/or existence of an active token/webhook/integration; never counts). Empty list when nothing is detected.
- **Undeclared keys are dropped** on the client before POST (top-level and inside `dims`; unknown feature strings filtered).
- **Events:** `first_seen` once; daily `heartbeat`; `upgraded` when the reported version changes; `goodbye` when sharing is turned off (best-effort, while still sharing).
- **Sink:** Baked-in `CENSUS_URL` at release build → `{CENSUS_URL}/v1/ping`.
- **Client:** [`app/telemetry/service.py`](../app/telemetry/service.py) — gated by sharing preference; logs exact payload; 5s timeout; fail-open (dim helpers return `unknown` on error; feature checks omit on failure).
- **Receiver:** project-hosted census service — upsert one row per install, 60-day idle TTL, auth-gated aggregates.
- **No PII:** No emails, hostnames, URLs, OIDC issuer URLs, LDAP hosts, exact user counts, or project/time content. The receiver looks up a country code from the IP address of the ping, on the server itself; the IP address is not stored.

### Release order

Deploy a census receiver that accepts **schema 3** (and preferably still accepts `1`/`2`) **before** shipping a TimeTracker release that sends `schema_version: 3`. Older images keep sending earlier schemas until upgraded.

## What was removed

- Baked-in Grafana Cloud OTLP endpoint/token
- Always-on “base telemetry” to a vendor sink
- Detailed product event streaming over OTLP (census-only)
- Flat schema v2 fields at the top level (`deployment_type`, product dims without a `dims` object)

## Implementation map

| Area | Path |
|------|------|
| Census client | `app/telemetry/service.py` |
| Build-time URL | `app/config/analytics_defaults.py` (`CENSUS_URL`) |
| Consent helpers | `app/utils/telemetry.py`, `app/utils/installation.py` (`set_census_consent`, `needs_census_consent`) |
| Daily job | `app/utils/scheduled_tasks.py` (`send_base_telemetry_heartbeat`) |
| Re-consent UI | `app/templates/partials/_census_consent.html`, `POST /admin/telemetry/consent` |
| Admin UI | `app/templates/admin/telemetry.html`, Settings → Privacy |
| Receiver | Project-hosted census service (not part of this repo) |

## Operator observability

Set `OTEL_EXPORTER_OTLP_ENDPOINT` + `OTEL_EXPORTER_OTLP_TOKEN` to export traces/metrics to **your** collector. That path is independent of the install census preference.
