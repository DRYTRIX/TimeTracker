# Telemetry Policy for TimeTracker

## Quick Summary

- Telemetry / install census is **OPT-OUT for new installs** (on by default; disable anytime)
- Official builds may embed a **census URL** (public; no client secret)
- You control sharing in setup and Admin → Usage statistics
- **No PII** collected
- **No Grafana Cloud OTLP phone-home**

## Policy Statement

TimeTracker can share an anonymous install heartbeat with the project’s first-party census so maintainers understand how many installs are active, which versions run in the field, and coarse product-shape signals (scale buckets, stack enums, and a fixed feature allowlist). New installs share by default; you can opt out during setup or later in Admin. Existing installs that previously declined are re-prompted once and are not auto-enabled.

## What We Collect (only when sharing is enabled)

```
✅ schema_version (3), app (timetracker)
✅ install_id (random UUID)
✅ app_version, platform, architecture
✅ install_method / deploy_target (compose|k8s|docker|native|unknown)
✅ release_channel, locale
✅ dims.user_count_bucket — active account seats: 0 | 1 | 2-5 | 6-20 | 21-50 | 51-100 | 101+ | unknown
✅ dims.auth_mode — local | oidc | ldap | saml | none | local+oidc | local+ldap | oidc+ldap | all | unknown
✅ dims.db_backend — sqlite | postgres | mysql | other | unknown
✅ dims.runtime — Python major.minor (e.g. 3.12) or unknown
✅ dims.features — subset of invoicing | kanban | api | webhooks | reports | integrations
✅ events: first_seen / daily heartbeat / upgraded (+ previous_version) / goodbye when sharing is turned off
✅ country (two letters), looked up by the receiver from the IP address of the ping; the address is not stored
✅ Undeclared keys are dropped on the client before send

❌ NO usernames, emails, or real names
❌ NO project names, time notes, or client data
❌ NO hostnames, domains, request URLs, OIDC issuer URLs, or LDAP hosts
❌ NO exact user counts (integers) or feature usage paths
❌ NO stored IP addresses
```

`user_count_bucket` counts **active** local user accounts on that instance (`is_active=True`). It is a seat bucket for the install, not identified people.

## How It Works

1. Release builds may embed `CENSUS_URL` (injected at build time).
2. When sharing is enabled, the server `POST`s a fixed JSON schema to `{CENSUS_URL}/v1/ping`.
3. The exact payload is written to the application log on send.
4. Turning sharing off sends a best-effort `goodbye`, then stops all further census pings.
5. Dim helpers fail open: if counting users or reading config fails, that field is sent as `"unknown"` (features omit the failed check) and the ping still proceeds.

Operator-owned OpenTelemetry (`OTEL_EXPORTER_OTLP_*`) is separate and only talks to **your** collector.

## Your Rights

- Disable sharing anytime
- Review [`docs/telemetry-architecture.md`](../../telemetry-architecture.md)
- Audit open-source client code in `app/telemetry/service.py`

## GDPR

- Consent-based (opt-out for new installs; re-consent for prior declines)
- Data minimization (fixed schema; enums/buckets only for scale; allowlisted features)
- Right to withdraw (disable anytime; `goodbye` then silence)
- Transparency (documented + logged payloads)

**Last updated:** December 2026
