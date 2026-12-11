# Telemetry quick start

## Opt-out install census (new installs)

1. Official release images embed a `CENSUS_URL` at build time (`CENSUS_URL` GitHub secret).
2. During setup, **Share anonymous usage statistics** is checked by default (uncheck to opt out). You can also change it later in **Admin → Usage statistics** / Settings.
3. When sharing is on, the server sends `first_seen` once and a daily `heartbeat` to `{CENSUS_URL}/v1/ping` (`schema_version` 3). Optional: `upgraded` when the version changes, `goodbye` when you turn sharing off.

Nothing is sent while sharing is off. Source builds without a census URL never phone home. Existing installs that previously declined see a one-time re-consent card and are not auto-enabled.

## What is sent

Fixed allowlisted JSON only — no PII. Undeclared keys are dropped on the client before send. Schema 3 includes:

- **Top level:** install ID, `app` (`timetracker`), version, `install_method` (`compose` / `k8s` / `docker` / `native`), platform, architecture, channel, locale
- **`dims`:** user-count bucket of *active* local accounts (e.g. `6-20`) — never an exact headcount; auth mode enum; database backend; deploy target; Python runtime major.minor; **features** — subset of `invoicing`, `kanban`, `api`, `webhooks`, `reports`, `integrations`

See [telemetry-architecture.md](telemetry-architecture.md) and [admin/monitoring/README_TELEMETRY_POLICY.md](admin/monitoring/README_TELEMETRY_POLICY.md).

## Operator monitoring (separate)

- Prometheus: scrape `/metrics` on your instance
- Optional OTLP to **your** collector: `OTEL_EXPORTER_OTLP_ENDPOINT` + `OTEL_EXPORTER_OTLP_TOKEN`

Official release images already point at the project’s census service. New installs share by default; disable anytime under Admin → Usage statistics.
