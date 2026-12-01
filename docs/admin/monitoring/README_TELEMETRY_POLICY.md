# Telemetry Policy for TimeTracker

## Quick Summary

- Telemetry / install census is **OPT-IN** (disabled by default)
- Official builds may embed a **census URL** (public; no client secret)
- You control sharing in setup and Admin → Usage statistics
- **No PII** collected
- **No Grafana Cloud OTLP phone-home**

## Policy Statement

TimeTracker can share an anonymous install heartbeat with the project’s first-party census so maintainers understand how many installs are active, which versions run in the field, and coarse product-shape signals (scale buckets and stack enums). Sharing is **strictly opt-in**.

## What We Collect (only if you opt in)

```
✅ install_id (random UUID)
✅ app_version, platform, architecture
✅ deployment_type (docker|native), deploy_target (docker|compose|k8s|native|unknown)
✅ release_channel, locale, schema_version (2)
✅ user_count_bucket — active account seats: 0 | 1 | 2-5 | 6-20 | 21-50 | 51-100 | 101+ | unknown
✅ auth_mode — local | oidc | ldap | saml | none | local+oidc | local+ldap | oidc+ldap | all | unknown
✅ db_backend — sqlite | postgres | mysql | other | unknown
✅ runtime — Python major.minor (e.g. 3.12) or unknown
✅ first_seen / daily heartbeat

❌ NO usernames, emails, or real names
❌ NO project names, time notes, or client data
❌ NO hostnames, domains, request URLs, OIDC issuer URLs, or LDAP hosts
❌ NO exact user counts (integers)
❌ NO stored IP addresses on the install record
```

`user_count_bucket` counts **active** local user accounts on that instance (`is_active=True`). It is a seat bucket for the install, not identified people.

## How It Works

1. Release builds may embed `CENSUS_URL` (injected at build time).
2. When you opt in, the server `POST`s a fixed JSON schema to `{CENSUS_URL}/v1/ping`.
3. The exact payload is written to the application log on send.
4. Opting out stops all further census pings immediately.
5. Dim helpers fail open: if counting users or reading config fails, that field is sent as `"unknown"` and the ping still proceeds.

Operator-owned OpenTelemetry (`OTEL_EXPORTER_OTLP_*`) is separate and only talks to **your** collector.

## Your Rights

- Disable sharing anytime
- Review [`docs/telemetry-architecture.md`](../../telemetry-architecture.md)
- Audit open-source client code in `app/telemetry/service.py`

## GDPR

- Consent-based (opt-in)
- Data minimization (fixed schema; enums/buckets only for scale)
- Right to withdraw (disable anytime)
- Transparency (documented + logged payloads)

**Last updated:** April 2026
