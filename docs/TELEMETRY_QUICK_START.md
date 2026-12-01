# Telemetry quick start

## Opt-in install census

1. Official release images embed a `CENSUS_URL` at build time (`CENSUS_URL` GitHub secret).
2. During setup (or later in **Admin → Usage statistics** / Settings), enable **Share anonymous usage statistics**.
3. The server sends `first_seen` once and a daily `heartbeat` to `{CENSUS_URL}/v1/ping` (`schema_version` 2).

Nothing is sent while sharing is off. Source builds without a census URL never phone home.

## What is sent

Fixed allowlisted JSON only — no PII. In addition to install ID, version, platform, architecture, deployment type, channel, and locale, schema v2 includes:

- **User-count bucket** of *active* local accounts (e.g. `6-20`) — never an exact headcount
- **Auth mode** enum (never issuer URL / LDAP host)
- **Database backend** (`sqlite` / `postgres` / `mysql` / …)
- **Deploy target** (`docker` / `compose` / `k8s` / `native`)
- **Python runtime** major.minor

See [telemetry-architecture.md](telemetry-architecture.md) and [admin/monitoring/README_TELEMETRY_POLICY.md](admin/monitoring/README_TELEMETRY_POLICY.md).

## Operator monitoring (separate)

- Prometheus: scrape `/metrics` on your instance
- Optional OTLP to **your** collector: `OTEL_EXPORTER_OTLP_ENDPOINT` + `OTEL_EXPORTER_OTLP_TOKEN`

Official release images already point at the project’s census service. You only need to opt in (or leave sharing off).
