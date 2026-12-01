# Telemetry Policy for TimeTracker

## Quick Summary

- Telemetry / install census is **OPT-IN** (disabled by default)
- Official builds may embed a **census URL** (public; no client secret)
- You control sharing in setup and Admin → Usage statistics
- **No PII** collected
- **No Grafana Cloud OTLP phone-home**

## Policy Statement

TimeTracker can share an anonymous install heartbeat with the project’s first-party census so maintainers understand how many installs are active and which versions run in the field. Sharing is **strictly opt-in**.

## What We Collect (only if you opt in)

```
✅ install_id (random UUID)
✅ app_version, platform, architecture
✅ deployment_type, release_channel, locale
✅ first_seen / daily heartbeat

❌ NO usernames, emails, or real names
❌ NO project names, time notes, or client data
❌ NO hostnames, domains, or request URLs
❌ NO stored IP addresses on the install record
```

## How It Works

1. Release builds may embed `CENSUS_URL` (injected at build time).
2. When you opt in, the server `POST`s a fixed JSON schema to `{CENSUS_URL}/v1/ping`.
3. The exact payload is written to the application log on send.
4. Opting out stops all further census pings immediately.

Operator-owned OpenTelemetry (`OTEL_EXPORTER_OTLP_*`) is separate and only talks to **your** collector.

## Your Rights

- Disable sharing anytime
- Review [`docs/telemetry-architecture.md`](../../telemetry-architecture.md)
- Audit open-source client code in `app/telemetry/service.py`

## GDPR

- Consent-based (opt-in)
- Data minimization (fixed schema)
- Right to withdraw (disable anytime)
- Transparency (documented + logged payloads)

**Last updated:** December 2025
