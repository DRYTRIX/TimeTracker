# Privacy Policy - Analytics & Telemetry

This document describes how TimeTracker collects, uses, and protects data through its analytics and telemetry features.

## Overview

TimeTracker is designed with privacy as a core principle. All analytics features are either:
1. **Local-only** (structured logging)
2. **Self-hosted** (Prometheus metrics)
3. **Optional and opt-in** (install census, Sentry)

## Data Collection

### What We Collect

#### 1. Structured Logs (Always Enabled)
Logs are stored **locally on your server only** in `logs/app.jsonl`.

**Data collected:**
- Request timestamps and durations
- HTTP methods and response codes
- Endpoint paths
- User IDs (internal database references)
- Error messages and stack traces
- Request IDs for tracing

**Not collected:**
- Passwords or authentication tokens
- Email addresses
- Personal notes or time entry descriptions
- IP addresses (unless explicitly configured in your logging setup)

**Storage:** Local filesystem only  
**Retention:** Based on your logrotate configuration  
**Access:** Only system administrators with access to the server

#### 2. Prometheus Metrics (Always Enabled, Self-Hosted)
Metrics are exposed at `/metrics` endpoint for scraping by your Prometheus server.

**Data collected:**
- Request counts by endpoint and status code
- Request latency histograms
- Active timer counts
- Database connection pool metrics

**Not collected:**
- User-identifying information
- Personal data
- Business data

**Storage:** Your Prometheus server  
**Retention:** Based on your Prometheus configuration  
**Access:** Only users with access to your Prometheus/Grafana instance

#### 3. Error Monitoring (Sentry) - Optional
**Default:** Disabled  
**Enable by setting:** `SENTRY_DSN`

When enabled, sends error reports to Sentry.

**Data collected:**
- Error messages and stack traces
- Request context (URL, method, headers)
- User ID (internal reference)
- Application version
- Server environment information

**Not collected:**
- Passwords or tokens
- Request/response bodies (by default)
- Email addresses (unless in error message)

**Storage:** Sentry servers (or your self-hosted Sentry instance)  
**Retention:** Based on your Sentry plan (typically 90 days)  
**Access:** Team members with Sentry access

#### 4. Install census - Optional & Opt-Out (new installs)
**Default:** Enabled for new installs (setup wizard checkbox checked; uncheck to opt out). Leave `ENABLE_TELEMETRY` unset unless you need an ops override. Existing installs that previously declined stay off until an admin answers the one-time re-consent card.  
**Purpose:** Anonymous active-install counts and version/platform mix for the TimeTracker project.

**Data collected (no PII):**
- Install ID (random UUID), `app` (`timetracker`), app version, platform, architecture (`schema_version` 3)
- Install method (`compose` / `k8s` / `docker` / `native`), release channel, locale
- Under `dims`: user-count **bucket** of active account seats (`0`, `1`, `2-5`, `6-20`, `21-50`, `51-100`, `101+`, or `unknown`) — never an exact integer; auth mode enum; database backend enum; deploy target; Python major.minor runtime; **features** — allowlisted subset of `invoicing`, `kanban`, `api`, `webhooks`, `reports`, `integrations`
- Events: `first_seen` once, daily `heartbeat`, `upgraded` (with `previous_version`) when the version changes, `goodbye` when sharing is turned off
- Undeclared keys are dropped on the client before send

**Not collected:** Email, usernames, hostnames, URLs, OIDC issuer URLs, LDAP hosts, exact user counts, feature usage paths, project/time content, stored IP  
**Note:** The census receiver looks up a country code from the IP address of the ping, on the server itself, and stores only the country. The IP address is not stored.

**Storage:** Project-operated census service  
**Retention:** Idle installs purged after ~60 days  
**Access:** Project maintainers only (aggregates; not your business data)

**Consent:** New installs share by default; uncheck during setup or turn off anytime in Admin → Settings or Usage statistics. Nothing is sent while sharing is off.

## Anonymization & Hashing

### Installation Fingerprint

The telemetry fingerprint is generated as:
```
SHA256(server_hostname + TELE_SALT)
```

- Cannot be reversed to identify the server
- Unique per installation
- Changes if `TELE_SALT` changes
- No correlation to user data

### User IDs

All analytics use internal database IDs (integers), never:
- Email addresses
- Usernames
- Real names
- External identifiers

## Data Sharing

### Third-Party Services

When you enable optional services, data is sent to:

| Service | Data Sent | Purpose | Control |
|---------|-----------|---------|---------|
| Sentry | Errors, request context | Error monitoring | Set `SENTRY_DSN` |
| Install census | Anonymous install heartbeat | Field install overview | Disable via Admin / `ENABLE_TELEMETRY=false` |

### Self-Hosting

You can self-host optional operational services:
- **Sentry**: https://develop.sentry.dev/self-hosted/
- **Prometheus**: Already self-hosted by default
- **Operator OTLP**: Point `OTEL_EXPORTER_OTLP_*` at your own collector

The install census (when sharing is enabled) is received by the TimeTracker project’s hosted service. You do not install or run a census server.

## Your Rights (GDPR Compliance)

TimeTracker is designed to be GDPR-compliant. You have the right to:

### 1. Access Your Data
- **Logs**: Access files in `logs/` directory
- **Metrics**: Query your Prometheus instance
- **Sentry**: Export data from Sentry UI
- **Install census**: Project maintainers see aggregates only; contact them with your `install_id` if you need erasure help

### 2. Rectify Your Data
Contact your TimeTracker administrator to correct inaccurate data.

### 3. Erase Your Data
To delete your data:

#### Local Logs
```bash
# Delete logs
rm -f logs/app.jsonl*
```

#### Prometheus
Data automatically expires based on retention settings.

#### Sentry
Use Sentry's data deletion features or contact support.

#### Install census
Disable in Admin → Usage statistics (or set `ENABLE_TELEMETRY=false` as an ops kill-switch) to stop sending. Idle census rows expire after ~60 days; contact the project with your `install_id` for earlier deletion.

### 4. Export Your Data
All data can be exported:
- **Logs**: Copy files from `logs/` directory
- **Metrics**: Query and export from Prometheus
- **Sentry**: Use Sentry export features

### 5. Opt-Out
To opt out of all optional analytics:

```bash
# .env file
SENTRY_DSN=
ENABLE_TELEMETRY=false
```

Also uncheck **Share anonymous usage statistics** in Admin → Settings.

## Data Security

### In Transit
- Logs: Local filesystem only (no transit)
- Metrics: Scraped via HTTP/HTTPS (configure TLS in Prometheus)
- Sentry: HTTPS only
- Install census: HTTPS only

### At Rest
- **Logs**: Protected by filesystem permissions (use encryption at rest if required)
- **Metrics**: Protected by Prometheus access controls
- **Sentry**: Protected by Sentry (encrypted at rest)
- **Install census**: Protected by the census host (admin token for aggregates)

### Access Controls
- Logs: Require server filesystem access
- Metrics: Require Prometheus access
- Sentry: Require Sentry account with appropriate permissions
- Install census: Require census `ADMIN_TOKEN` for stats (no public raw install list)

## Data Minimization

TimeTracker follows data minimization principles:

1. **Only collect what's necessary** for functionality or debugging
2. **No PII in events** unless absolutely required
3. **Aggregate when possible** instead of individual records
4. **Short retention** periods for detailed logs
5. **Local-first** storage when possible

## Consent & Transparency

### Explicit Consent Required
- Install census (`ENABLE_TELEMETRY` / Admin toggle)
- Error monitoring (`SENTRY_DSN`)

### Implicit Consent
- Local logs (essential for operation)
- Prometheus metrics (essential for monitoring)

### Transparency
- This documentation is always available
- Configuration is explicit in environment variables
- No hidden data collection

## Children's Privacy

TimeTracker is not intended for use by children under 16. We do not knowingly collect data from children.

## International Data Transfers

If you enable optional services hosted outside your region:
- **Sentry**: Data may be transferred to US/EU Sentry servers
- **Install census**: Data is stored where the project hosts the census receiver

Use self-hosted Sentry / your own OTLP collector to keep operational data in your region.

## Changes to This Policy

This privacy policy may be updated. Changes will be:
1. Documented in git commit history
2. Announced in release notes
3. Reflected in this document

Last updated: 2025-12-01

## Contact

For privacy-related questions:
1. Check this documentation
2. Contact your TimeTracker administrator
3. For SaaS deployments, contact the service provider

## Compliance Summary

| Regulation | Status | Notes |
|------------|--------|-------|
| GDPR | Compliant | Supports all data subject rights |
| CCPA | Compliant | Opt-out available for all optional features |
| HIPAA | Not applicable | TimeTracker is not a healthcare application |
| SOC 2 | Depends on deployment | Use encrypted logs, secure credentials |

## Frequently Asked Questions

### Can I disable all analytics?
You can disable optional analytics (Sentry and install census). Local logs and Prometheus metrics are essential for operation but stay on your infrastructure.

### Where is my data stored?
- **Logs**: Your server's filesystem
- **Metrics**: Your Prometheus server
- **Optional services**: Depends on your configuration (self-hosted or cloud)

### Can someone else see my data?
Only if you:
1. Enable optional cloud services (Sentry) or share the install census
2. Grant them access to your infrastructure

Self-hosted deployments with census disabled are completely private from the project maintainers.

### How do I delete all analytics data?
```bash
# Stop application
docker-compose down

# Delete logs
rm -rf logs/*.jsonl*

# Remove optional service configurations
# Edit .env and remove:
# - SENTRY_DSN
# - ENABLE_TELEMETRY

# Restart application
docker-compose up -d
```

### Is my business data collected?
No. The install census collects only anonymous install dimensions (version/platform and coarse enum/bucket stack signals). Local metrics stay on your server.

Not collected:
- Project names or descriptions
- Time entry descriptions
- Client information
- Invoice details
- Task descriptions

---

**Version**: 1.0  
**Effective Date**: 2025-10-20  
**Document Owner**: Privacy & Security Team
