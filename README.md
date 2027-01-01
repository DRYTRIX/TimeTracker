# TimeTracker



<div align="center">

<img src="app/static/images/timetracker-logo.svg" alt="TimeTracker" width="120">

### Self-hosted time tracking, invoicing and Peppol e-invoicing for freelancers and teams — with no per-seat fees.

[![GitHub stars](https://img.shields.io/github/stars/drytrix/TimeTracker?style=social)](https://github.com/drytrix/TimeTracker)
[![Docker Pulls](https://img.shields.io/docker/pulls/drytrix/timetracker)](https://hub.docker.com/r/drytrix/timetracker)
[![Latest Release](https://img.shields.io/github/v/release/drytrix/TimeTracker)](https://github.com/drytrix/TimeTracker/releases/latest)
[![License: GPL-3.0](https://img.shields.io/github/license/drytrix/TimeTracker)](LICENSE)

<img src="docs/assets/demo.gif" alt="TimeTracker: login, dashboard, log time, invoices" width="800">

**[Live demo](https://timetracker-demo.drytrix.com)** (login `test` / `test123!`) · **[Website](https://timetracker.drytrix.com)** · **[Docs](docs/README.md)** · **[Changelog](CHANGELOG.md)**

Demo login: **`test`** / **`test123!`** (standard user role; no admin settings).

</div>

---

## Quick start (60 seconds)

No git clone, no certificate warning — plain HTTP on port 8080 with bundled PostgreSQL:

```bash
curl -fsSLO https://raw.githubusercontent.com/drytrix/TimeTracker/main/docker-compose.nas.yml
echo "SECRET_KEY=$(openssl rand -hex 32)" > .env
docker compose -f docker-compose.nas.yml up -d
# open http://localhost:8080 — first login creates the admin
```

**Latest release: v5.26.0** — see [CHANGELOG.md](CHANGELOG.md).

### First 5 minutes

1. Open [http://localhost:8080](http://localhost:8080) and create the admin account.
2. [Add a client](docs/CLIENT_MANAGEMENT_README.md) under **Clients → Create Client**.
3. Create a project under that client (**Projects → Create Project**).
4. Start a timer or [log time](docs/GETTING_STARTED.md) against the project.
5. Optional: [generate a draft invoice](docs/INVOICE_FEATURE_README.md) under **Invoices**.

More install paths (HTTPS production, NAS UI paste, cloud): [Install options](#install-options).

---

## Why TimeTracker?

- **Peppol & EN 16931 e-invoicing** — Send invoices yourself via the bundled [Peppol Bridge](docs/admin/configuration/PEPPOL_BRIDGE.md); embed Factur-X / ZUGFeRD XML in PDFs. No paid SaaS middleman for e-invoicing.
- **Self-hosted** — Your timers, clients, and invoices stay on your server (Docker, NAS, VPS, or Raspberry Pi).
- **GPL-3.0 open source** — Free to use, modify, and run commercially; features are never locked behind a paywall.
- **No per-user pricing** — Unlimited users and projects; optional one-time supporter key only hides donate prompts.

| Feature | TimeTracker | Toggl Track | Clockify | Harvest |
|---------|-------------|-------------|----------|---------|
| **Self-hosted** | ✅ Full control | ❌ Cloud only | ❌ Cloud only | ❌ Cloud only |
| **Open source** | ✅ GPL-3.0 | ❌ | ❌ | ❌ |
| **Built-in invoicing** | ✅ PDF + Peppol / Factur-X | ⚠️ Limited / paid add-ons | ⚠️ Limited | ✅ |
| **Peppol / EN 16931** | ✅ Bundled bridge | ❌ | ❌ | ❌ |
| **Per-seat pricing** | ✅ Unlimited users | ❌ Paid seats | ⚠️ Free tier limits | ❌ Paid seats |
| **Persistent server timers** | ✅ | ⚠️ Client-side | ⚠️ Client-side | ⚠️ Client-side |

---

## What is TimeTracker?

TimeTracker is a **self-hosted, web-based time tracking application** for freelancers, teams, and agencies who need professional time management with complete control over their data — an open-source alternative to Toggl Track, Clockify, and Harvest.

**Perfect for:**
- **Freelancers** tracking billable hours across multiple clients
- **Small teams** managing projects and productivity
- **Agencies** needing reporting and client billing
- **EU businesses** that must send Peppol / EN 16931 e-invoices
- **Privacy-focused organizations** that want self-hosted tooling

UI layout and navigation conventions: [UI Guidelines](docs/UI_GUIDELINES.md).

---

## Features

Timers, projects, clients, CRM pipeline, PDF + Peppol invoicing, expenses, reports, OIDC/SSO, REST API, and optional mobile/desktop apps — full catalog in the docs:

- [Complete features list](docs/FEATURES_COMPLETE.md)
- [Time tracking](docs/FEATURES_COMPLETE.md#time-tracking-features) · [Projects & tasks](docs/FEATURES_COMPLETE.md#project-management) · [Invoicing](docs/INVOICE_FEATURE_README.md)
- [Financial management](docs/FEATURES_COMPLETE.md#financial-management) · [Reporting](docs/FEATURES_COMPLETE.md#reporting--analytics)
- [Peppol e-invoicing setup](docs/admin/configuration/PEPPOL_EINVOICING.md)

---

## Screenshots

<div align="center">

### Login & profile
<div>
  <img src="docs/assets/screenshots/Login.png" alt="Login" width="45%">
  <img src="docs/assets/screenshots/Profile.png" alt="Profile" width="45%">
</div>

### Projects & tasks
<div>
  <img src="docs/assets/screenshots/Projects.png" alt="Projects" width="45%">
  <img src="docs/assets/screenshots/Tasks.png" alt="Tasks" width="45%">
</div>

### Kanban
<img src="docs/assets/screenshots/Kanban.png" alt="Kanban Board" width="700">

### Time tracking
<div>
  <img src="docs/assets/screenshots/LogTime.png" alt="Log Time" width="45%">
  <img src="docs/assets/screenshots/TimeEntryTemplates.png" alt="Time Entry Templates" width="45%">
</div>

### Invoicing & clients
<div>
  <img src="docs/assets/screenshots/Invoices.png" alt="Invoices" width="45%">
  <img src="docs/assets/screenshots/Clients.png" alt="Client Management" width="45%">
</div>

### Reports
<div>
  <img src="docs/assets/screenshots/Reports.png" alt="Reports" width="45%">
  <img src="docs/assets/screenshots/UserReports.png" alt="User Reports" width="45%">
</div>

### Admin
<img src="docs/assets/screenshots/AdminDashboard.png" alt="Admin Dashboard" width="700">

### Create flows
<div>
  <img src="docs/assets/screenshots/CreateProject.png" alt="Create Project" width="30%">
  <img src="docs/assets/screenshots/CreateTask.png" alt="Create Task" width="30%">
  <img src="docs/assets/screenshots/CreateClient.png" alt="Create Client" width="30%">
</div>

</div>

---

## Install options

| Method | Best for | Get started |
|--------|----------|-------------|
| **One-command (above)** | Homelab, quick try | `docker-compose.nas.yml` + `SECRET_KEY` |
| **Docker image** | Servers, VPS | `docker pull ghcr.io/drytrix/timetracker:latest` or [Docker Hub](https://hub.docker.com/r/drytrix/timetracker) |
| **NAS compose** | QNAP, Synology, Portainer | Paste [`docker-compose.nas.yml`](docker-compose.nas.yml) — [NAS guide](docs/admin/deployment/NAS_DEPLOYMENT.md) |
| **GitHub Release** | Compose files + desktop/mobile | [Releases](https://github.com/drytrix/TimeTracker/releases) |
| **Cloud (Render)** | Managed hosting | [![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/drytrix/TimeTracker) |
| **Cloud (DigitalOcean)** | Managed hosting | [![Deploy to DigitalOcean](https://www.deploytodo.com/do-btn-blue.svg)](https://cloud.digitalocean.com/apps/new?repo=https://github.com/DRYTRIX/TimeTracker/tree/develop) |
| **Railyard** | Managed hosting | [![Deploy to Railyard](https://app.railyard.run/deploy/badge)](https://app.railyard.run/deploy?repo=https://github.com/DRYTRIX/TimeTracker) |
| **Cloud (RepoCloud)** | Managed hosting | <a href="https://repocloud.io/details/TimeTracker/"><img src="https://d16t0pc4846x52.cloudfront.net/deploylobe.svg" alt="Deploy on RepoCloud" height="32"></a> |
| **Simafri** | Managed VPS | [![Self-host on Simafri](https://www.simafri.com/assets/img/self-host-on-simafri.svg)](https://www.simafri.com/en/guides/self-host-timetracker/) |
| **PlayNHost** | Managed hosting | [TimeTracker on PlayNHost](https://playnhost.com/apps/timetracker/) |

**Full list of install paths:** [Distribution Guide](docs/admin/deployment/DISTRIBUTION.md) (Portainer templates, Unraid, Railway, Dockhold, Fly.io, Coolify, DigitalOcean, [Docker Hub](https://hub.docker.com/r/drytrix/timetracker))

> **Docker Hub namespace:** images are published at [`drytrix/timetracker`](https://hub.docker.com/r/drytrix/timetracker) (formerly `driesp/timetracker`).

For a full step-by-step guide, see **[INSTALLATION.md](INSTALLATION.md)**.

### Prerequisites

- **Docker** (20.10+) and **Docker Compose** (2.0+)
- **2GB+ RAM** available for Docker containers
- **Port 8080** (HTTP) or **80/443** (HTTPS production)

> **New to Docker?** See [Docker Installation Guide](https://docs.docker.com/get-docker/) for your platform.

### Option 1: NAS / one-file compose (recommended for first try)

Same stack as [Quick start](#quick-start-60-seconds). Paste [`docker-compose.nas.yml`](docker-compose.nas.yml) into Container Station, Synology Container Manager, or Portainer; set `SECRET_KEY`; open `http://<host>:8080`.

Works on **QNAP**, **Synology**, **Unraid/Portainer**, and other Docker-capable NAS devices (amd64 and arm64).

**Full guide:** [NAS Deployment Guide](docs/admin/deployment/NAS_DEPLOYMENT.md)

### Option 2: Production with HTTPS

Clone the repo and use the root compose file (nginx + self-signed cert):

```bash
git clone https://github.com/drytrix/TimeTracker.git
cd TimeTracker
cp env.example .env
# Set a strong SECRET_KEY, TZ, and CURRENCY in .env
docker compose up -d
# Access at https://localhost — accept the self-signed certificate warning
```

**First login creates the admin account.** For setup problems, see [INSTALLATION.md](INSTALLATION.md).

**Default install (no bundled AI):** the main `docker-compose.yml` starts the app and PostgreSQL only. Optional Ollama: see [AI Helper](#ai-helper-ollama-or-hosted).

**Complete setup guide:** [`docs/admin/configuration/DOCKER_COMPOSE_SETUP.md`](docs/admin/configuration/DOCKER_COMPOSE_SETUP.md) · **Uninstall:** [UNINSTALL.md](UNINSTALL.md)

**Troubleshooting:** [Docker Startup](docs/admin/configuration/DOCKER_STARTUP_TROUBLESHOOTING.md) · [CSRF](docs/admin/security/CSRF_TROUBLESHOOTING.md) · [Database](docker/TROUBLESHOOTING_DB_CONNECTION.md)

### Option 3: Docker with plain HTTP (development)

```bash
git clone https://github.com/drytrix/TimeTracker.git
cd TimeTracker
docker compose -f docker-compose.example.yml up -d
# Access at http://localhost:8080
```

### Option 4: Quick test with SQLite

```bash
git clone https://github.com/drytrix/TimeTracker.git
cd TimeTracker
docker compose -f docker/docker-compose.local-test.yml up --build
# Access at http://localhost:8080
```

No PostgreSQL or `.env` required. SQLite is not recommended for production.

**Need help?** [Getting Started Guide](docs/GETTING_STARTED.md)

---

## 💻 System Requirements

### Minimum Requirements

**For Small Teams (1-5 users):**
- **CPU**: 1 core (2.0 GHz+)
- **RAM**: 2 GB
- **Storage**: 10 GB free space
- **OS**: Linux, macOS, or Windows (with Docker)
- **Docker**: 20.10+ and Docker Compose 2.0+

**For Production (5+ users):**
- **CPU**: 2+ cores (2.4 GHz+)
- **RAM**: 4 GB
- **Storage**: 20 GB free space (SSD recommended)
- **OS**: Linux (Ubuntu 20.04+, Debian 11+, or similar)
- **Docker**: 20.10+ and Docker Compose 2.0+
- **PostgreSQL**: 13+ (included in Docker Compose)

### Recommended Requirements

**For Optimal Performance:**
- **CPU**: 4+ cores (3.0 GHz+)
- **RAM**: 8 GB
- **Storage**: 50+ GB SSD
- **Network**: Stable internet connection (for updates and optional telemetry)
- **Backup**: Automated backup solution for database

### Platform Support

- ✅ **Linux** (Ubuntu, Debian, CentOS, RHEL, etc.)
- ✅ **macOS** (Intel and Apple Silicon)
- ✅ **Windows** (Windows 10/11 with WSL2 or Docker Desktop)
- ✅ **Raspberry Pi** (Raspberry Pi 4 with 2GB+ RAM)
- ✅ **Cloud Platforms** (AWS, Azure, GCP, DigitalOcean, etc.)

### Database Options

- **PostgreSQL** (Recommended for production)
  - Version 13+ required
  - Included in Docker Compose setup
  - Supports all features including full-text search

- **SQLite** (Development/Testing only)
  - No setup required
  - Suitable for single-user or testing
  - Limited concurrent write performance

### Browser Support

TimeTracker works with all modern browsers:
- ✅ Chrome/Edge 90+
- ✅ Firefox 88+
- ✅ Safari 14+
- ✅ Opera 76+

**📖 For detailed requirements, see [Requirements Documentation](docs/REQUIREMENTS.md)**

---

## 💡 Use Cases

### For Freelancers
Track time across multiple client projects, generate professional invoices, and understand where your time goes. TimeTracker helps you bill accurately and identify your most profitable clients.

### For Teams
Assign tasks, track team productivity, and generate reports for stakeholders. See who's working on what, identify bottlenecks, and optimize team performance.

### For Agencies
Manage multiple clients and projects simultaneously. Track billable hours, generate client invoices, and analyze project profitability — all in one place.

### For Personal Projects
Even if you're not billing anyone, understanding where your time goes is valuable. Track personal projects, hobbies, and learning activities to optimize your time.

---

## 📚 Documentation

Comprehensive documentation is available in the [`docs/`](docs/) directory. See the [Documentation Index](docs/README.md) for a complete overview.

### 📖 Documentation by Use Case

**For New Users:**
- **[Getting Started Guide](docs/GETTING_STARTED.md)** — Complete beginner's tutorial (⭐ Start here!)
- **[Installation Guide](INSTALLATION.md)** — Step-by-step installation (Docker, SQLite test)
- **[Docker Public Setup](docs/admin/configuration/DOCKER_PUBLIC_SETUP.md)** — Production deployment
- **[Quick Start Guide](docs/guides/QUICK_START_GUIDE.md)** — Get up and running quickly

**For Administrators:**
- **[Docker Compose Setup](docs/admin/configuration/DOCKER_COMPOSE_SETUP.md)** — Production deployment guide
- **[Configuration Guide](docs/admin/configuration/DOCKER_COMPOSE_SETUP.md)** — All configuration options
- **[Uninstall / remove data](UNINSTALL.md)** — Tear down Docker, volumes, and optional AI (Ollama); [AI helper only](UNINSTALL.md#disabling-or-removing-the-ai-helper)
- **[OIDC/SSO Setup](docs/admin/configuration/OIDC_SETUP.md)** — Enterprise authentication
- **[Email Configuration](docs/admin/configuration/EMAIL_CONFIGURATION.md)** — Email setup
- **[Release Process](docs/admin/deployment/RELEASE_PROCESS.md)** — Prepare/Finalize releases and version bumps

**For Developers:**
- **[Contributing](CONTRIBUTING.md)** — How to contribute (quick link)
- **[Contributing Guidelines (full)](docs/development/CONTRIBUTING.md)** — Setup, standards, PR process
- **[Development Guide](docs/DEVELOPMENT.md)** — Run locally, test, release process
- **[Architecture](docs/ARCHITECTURE.md)** — System overview and design
- **[Project Structure](docs/development/PROJECT_STRUCTURE.md)** — Codebase layout
- **[API Documentation](docs/API.md)** — API quick reference · [Full REST API](docs/api/REST_API.md)
- **[Database Migrations](migrations/README.md)** — Schema management
- **[CI/CD Documentation](docs/cicd/CI_CD_DOCUMENTATION.md)** — Build and deployment

**For Troubleshooting:**
- **[Docker Startup Issues](docs/admin/configuration/DOCKER_STARTUP_TROUBLESHOOTING.md)** — Common startup problems
- **[CSRF Token Issues](docs/admin/security/CSRF_TROUBLESHOOTING.md)** — Fix CSRF errors
- **[Database Connection](docker/TROUBLESHOOTING_DB_CONNECTION.md)** — Database issues
- **[Solution Guide](docs/SOLUTION_GUIDE.md)** — General problem solving

### 🎯 Feature Documentation

**Core Features:**
- **[📋 Complete Features Overview](docs/FEATURES_COMPLETE.md)** — All 130+ features (⭐ Complete reference!)
- **[Time Tracking](docs/FEATURES_COMPLETE.md#time-tracking-features)** — Timer and entry features
- **[Task Management](docs/TASK_MANAGEMENT_README.md)** — Task tracking system
- **[Client Management](docs/CLIENT_MANAGEMENT_README.md)** — Client relationships
- **[Invoice System](docs/INVOICE_FEATURE_README.md)** — Invoice generation
- **[Overdue reminders & recurring invoices](docs/features/INVOICE_REMINDERS_AND_RECURRING.md)** — Daily overdue check and recurring billing

**Advanced Features:**
- **[Calendar & Bulk Entry](docs/CALENDAR_FEATURES_README.md)** — Calendar view and bulk operations
- **[Bulk Time Entry](docs/BULK_TIME_ENTRY_README.md)** — Create multiple entries
- **[Time Entry Templates](docs/TIME_ENTRY_TEMPLATES.md)** — Reusable templates
- **[Expense Tracking](docs/EXPENSE_TRACKING.md)** — Business expenses
- **[Payment Tracking](docs/PAYMENT_TRACKING.md)** — Invoice payments
- **[Budget Alerts & Forecasting](docs/BUDGET_ALERTS_AND_FORECASTING.md)** — Budget monitoring
- **[Weekly Time Goals](docs/WEEKLY_TIME_GOALS.md)** — Weekly targets

**Productivity:**
- **[Command Palette](docs/COMMAND_PALETTE_USAGE.md)** — Keyboard shortcuts
- **[Role-Based Permissions](docs/ADVANCED_PERMISSIONS.md)** — Access control
- **[Multiple instances (independent companies)](docs/MULTI_INSTANCE_SETUP.md)** — One deployment per company

**Integrations & Apps:**
- **[Mobile & Desktop Apps](docs/mobile-desktop-apps/README.md)** — Flutter mobile and Electron desktop apps
- **[Build Guide (Mobile & Desktop)](scripts/README-BUILD.md)** — Build scripts for Android, iOS, Windows, macOS, Linux
- **[Peppol & ZugFerd e-Invoicing](docs/admin/configuration/PEPPOL_EINVOICING.md)** — Peppol sending and ZugFerd/Factur-X PDF embedding (EN 16931)
- **[API Documentation](docs/api/REST_API.md)** — REST API reference
- **[API Token Scopes](docs/api/API_TOKEN_SCOPES.md)** — Token permissions

### 🔧 Technical Documentation

- **[Project Structure](docs/development/PROJECT_STRUCTURE.md)** — Codebase architecture
- **[Database Migrations](migrations/README.md)** — Schema management
- **[Release Process](docs/admin/deployment/RELEASE_PROCESS.md)** — Version bumps and publishing · [Version details](docs/admin/deployment/VERSION_MANAGEMENT.md)
- **[CSRF Configuration](docs/admin/security/CSRF_CONFIGURATION.md)** — Security setup
- **[CI/CD Setup](docs/cicd/CI_CD_DOCUMENTATION.md)** — Continuous integration

### 🔒 Security & Configuration

- **[HTTPS Setup (Auto)](docs/admin/security/README_HTTPS_AUTO.md)** — Automatic HTTPS
- **[HTTPS Setup (mkcert)](docs/admin/security/README_HTTPS.md)** — Manual HTTPS
- **[CSRF Troubleshooting](docs/admin/security/CSRF_TROUBLESHOOTING.md)** — CSRF issues
- **[CSRF IP Access Fix](docs/admin/security/CSRF_IP_ACCESS_FIX.md)** — IP access issues
- **[OIDC/SSO Setup](docs/admin/configuration/OIDC_SETUP.md)** — Enterprise auth

### 🤝 Contributing

- **[Contributing Guidelines](docs/development/CONTRIBUTING.md)** — How to contribute
- **[Code of Conduct](docs/development/CODE_OF_CONDUCT.md)** — Community standards
- **[Development Setup](docs/development/LOCAL_TESTING_WITH_SQLITE.md)** — Local development

### 📋 Reference

- **[📋 Changelog](CHANGELOG.md)** — Complete release history (⭐ See what's new!)
- **[Requirements](docs/REQUIREMENTS.md)** — System requirements
- **[Documentation Index](docs/README.md)** — Complete documentation overview

---

## 🐳 Deployment

### Local Development
```bash
# Start with HTTPS (recommended)
docker-compose up -d

# Or use plain HTTP for development
docker-compose -f docker-compose.example.yml up -d
```

### Production Deployment

#### Option 1: Build from Source
```bash
# Clone the repository
git clone https://github.com/drytrix/TimeTracker.git
cd TimeTracker

# Configure your .env file
cp env.example .env
# Edit .env with production settings:
# - Set a strong SECRET_KEY: python -c "import secrets; print(secrets.token_hex(32))"
# - Configure TZ (timezone) and CURRENCY
# - Set PostgreSQL credentials (POSTGRES_PASSWORD, etc.)

# Start the application
docker-compose up -d
```

#### Option 2: Use Pre-built Images
```bash
# Use the remote compose file with published images
docker-compose -f docker/docker-compose.remote.yml up -d
```

> **⚠️ Security Note:** Always set a unique `SECRET_KEY` in production! See [CSRF Configuration](docs/admin/security/CSRF_CONFIGURATION.md) for details.

## AI Helper (Ollama or hosted)

TimeTracker includes an optional **server-side AI helper** for the web app and API clients. **New installs default to AI off** (`AI_ENABLED=false` in `env.example` and in the root `docker-compose.yml` app service) so time tracking works without downloading a large language model.

- **Enable (any setup)**: set `AI_ENABLED=true` (environment or **Admin → System Settings → AI Helper**).
- **Ollama**: set `AI_PROVIDER=ollama`, `AI_MODEL=...`, and `AI_BASE_URL` to `http://ollama:11434` when Ollama runs in Docker on the same Compose network, or `http://127.0.0.1:11434` when Ollama runs on the host.
- **OrcaRouter** (hosted multi-model gateway): set `AI_PROVIDER=orcarouter`, `AI_BASE_URL=https://api.orcarouter.ai`, and `AI_API_KEY=...`. [Sign up for an API key](https://www.orcarouter.ai/ref/ref_984e584cb4cd86485a8c).
- **Cheaper Inference**: select it under **Admin → System Settings → AI Helper** and enter a [Cheaper Inference API key](https://platform.cheaperinference.com/dashboard/keys) before saving. For environment setup, set `AI_PROVIDER=cheaperinference`, `AI_BASE_URL=https://api.cheaperinference.com`, `AI_MODEL=gpt-4.1-mini` and `AI_API_KEY`.
- **Infer** (hosted OpenAI-compatible API for GPT, Claude, Gemini and Grok models): select it under **Admin → System Settings → AI Helper** and enter an [Infer API key](https://infer.flow7.org/app#/keys) before saving. For environment setup, set `AI_PROVIDER=infer`, `AI_BASE_URL=https://infer.flow7.org`, `AI_MODEL=infer/claude-opus-5-5:low-cost` and `AI_API_KEY`. Model IDs have the form `infer/<model>:<route>`, where the route is `low-cost`, `balanced`, `stable` or `official`; models, routes and prices are listed at https://infer.flow7.org/models.
- **MartLLM** (hosted OpenAI-compatible API for chat models from many makers): select it under **Admin → System Settings → AI Helper** and enter a [MartLLM API key](https://martllm.com/signup?ref=agent:timetracker&next=/dashboard/keys) before saving. For environment setup, set `AI_PROVIDER=martllm`, `AI_BASE_URL=https://api.martllm.com`, `AI_MODEL=deepseek/deepseek-v4.1-flash` and `AI_API_KEY`. Model IDs have the form `<maker>/<model>`; the full list is at https://api.martllm.com/v1/models (no key needed).
- **Anubis Router** (hosted OpenAI-compatible gateway for Claude, GPT, Gemini, Grok, DeepSeek and uncensored open-weight models): select it under **Admin → System Settings → AI Helper** and enter an [Anubis Router API key](https://anubisrouter.com/console/keys) before saving. For environment setup, set `AI_PROVIDER=anubisrouter`, `AI_BASE_URL=https://api.anubisrouter.com`, `AI_MODEL=deepseek/deepseek-v4.1-flash` and `AI_API_KEY`. Model IDs have the form `<maker>/<model>`; the full list is at https://anubisrouter.com/models.
- **TrustedRouter** (hosted OpenAI-compatible router for chat models from many makers): select it under **Admin → System Settings → AI Helper** and enter a [TrustedRouter API key](https://trustedrouter.com/console/api-keys?utm_source=timetracker) before saving. For environment setup, set `AI_PROVIDER=trustedrouter`, `AI_BASE_URL=https://api.trustedrouter.com`, `AI_MODEL=deepseek/deepseek-v4-flash` and `AI_API_KEY`. Model IDs have the form `<maker>/<model>`; besides the suggestions you can type any chat model from https://api.trustedrouter.com/v1/models (no key needed). AI Helper sends `temperature`, so prefer models that list it in `supported_parameters`.
- **Atlas Cloud** (hosted multi-model gateway): set `AI_PROVIDER=atlascloud`, `AI_BASE_URL=https://api.atlascloud.ai`, `AI_MODEL=deepseek-ai/deepseek-v4.1-flash`, and `AI_API_KEY=...`. [Get an API key](https://console.atlascloud.ai/api-keys?utm_source=github&utm_medium=link&utm_campaign=TimeTracker).
- **GMI Cloud** (hosted OpenAI-compatible API): select it under **Admin → System Settings → AI Helper** and enter a [GMI Cloud API key](https://console.gmicloud.ai/user-setting/api-keys) before saving. For environment setup, set `AI_PROVIDER=gmicloud`, `AI_BASE_URL=https://api.gmi-serving.com`, `AI_MODEL=deepseek-ai/DeepSeek-V4.1-Flash` and `AI_API_KEY`. Model IDs are listed at https://docs.gmicloud.ai/model-quickstarts/text/overview.
- **Xindu** (hosted OpenAI-compatible multi-model gateway): select it under **Admin → System Settings → AI Helper** and enter a [Xindu API key](https://xindu.xyz) before saving. For environment setup, set `AI_PROVIDER=xindu`, `AI_BASE_URL=https://xindu.xyz/v1`, `AI_MODEL=deepseek-v3.2` and `AI_API_KEY`.
- **AI API (aiapi.network)** (hosted OpenAI-compatible API for models from several labs): select it under **Admin → System Settings → AI Helper** and enter an [AI API key](https://aiapi.network/keys) before saving. For environment setup, set `AI_PROVIDER=aiapi_network`, `AI_BASE_URL=https://api.aiapi.network`, `AI_MODEL=gpt-6.1-terra` and `AI_API_KEY`. Model IDs are listed at https://aiapi.network/models/text.
- **Voight** (hosted OpenAI-compatible API for open and commercial models): select it under **Admin → System Settings → AI Helper** and enter a [Voight API key](https://dashboard.voight.xyz/keys) before saving. For environment setup, set `AI_PROVIDER=voight`, `AI_BASE_URL=https://gateway.voight.xyz`, `AI_MODEL=qwen/qwen4-35b-a3b` and `AI_API_KEY`. Model IDs have the form `<maker>/<model>`; the full list is at https://voight.xyz/models.
- **Hosted OpenAI-compatible**: set `AI_PROVIDER=openai_compatible` and `AI_API_KEY=...`

The AI helper is exposed as:

- Session web UI JSON: `POST /api/ai/chat` (same-origin, login required)
- REST API v1: `POST /api/v1/ai/chat` (API token required, scopes `read:ai`/`write:ai`)

**Time entry suggestions** (when `AI_ENABLED=true`):

- `GET /api/ai/suggest` — deterministic suggestions from recent patterns and active tasks; optional `?q=` filters by notes/project name; `?rich=true` merges LLM suggestions when configured. AI failures return deterministic results only.
- **Start Timer** modal: horizontal suggestion chips above the project field (refresh for LLM-enhanced suggestions).
- **Log Time** form: “✦ Autofill” popover and ghost-text autocomplete on the notes field (`app/static/js/ai_autocomplete.js`).

All suggestion UI is hidden when AI is disabled (`ai_enabled` in template context).

### Bundled Ollama service (Docker Compose, opt-in)

The root `docker-compose.yml` defines a CPU-only **`ollama`** service and a one-shot **`ollama-init`** sidecar that pulls `AI_MODEL` (default `llama3.1`, ~4.7 GB) into the `ollama_data` volume. These services use the Compose **`ai`** profile so they **do not start by default**.

**Enable bundled Ollama:**

1. In `.env`, set `AI_ENABLED=true`, `AI_PROVIDER=ollama`, `AI_BASE_URL=http://ollama:11434`, and your desired `AI_MODEL`.
2. Start the stack with the profile:

   ```bash
   docker compose --profile ai up -d
   ```

- The app reaches Ollama at `http://ollama:11434` over the Docker network — no host ports need to be opened.
- Change the model by setting `AI_MODEL` in `.env` (e.g. `AI_MODEL=qwen2.5:3b` for lighter hardware) and re-running `docker compose --profile ai up -d`; the init sidecar will pull the new model when needed.
- Pulled models are cached in the `ollama_data` named volume, so subsequent boots are faster.
- Verify in the UI: **Admin → System Settings → AI helper**, then click *Test connection*.
- To pull additional models manually: `docker compose exec ollama ollama pull <model>` (with the `ai` profile active).
- **Hosted provider only (no Ollama containers):** set `AI_PROVIDER=orcarouter` (or `openai_compatible`), `AI_BASE_URL`, and `AI_API_KEY` in `.env`; keep `docker compose up -d` without the `ai` profile. For OrcaRouter, [sign up here](https://www.orcarouter.ai/ref/ref_984e584cb4cd86485a8c).

**Disable or remove AI** (turn off LLM calls, stop Ollama, revoke tokens, delete `ollama_data` safely): [UNINSTALL.md](UNINSTALL.md#disabling-or-removing-the-ai-helper).

### Encrypting stored secrets (recommended)

To store sensitive settings (OAuth secrets, mail password, AI API key, Peppol token, 2FA secret) encrypted at rest, set:

- `SETTINGS_ENCRYPTION_KEY` (Fernet key), or
- `SETTINGS_ENCRYPTION_KEY_FILE` (file path with the key on the first line)

### Raspberry Pi Deployment
TimeTracker runs perfectly on Raspberry Pi 4 (2GB+ RAM):
```bash
# Same Docker commands work on ARM architecture
docker-compose up -d
```

### HTTPS Configuration

#### Automatic HTTPS (Easiest)
```bash
# Uses self-signed certificates (generated automatically)
docker-compose up -d
# Access at https://localhost (accept browser warning)
```

#### Manual HTTPS with mkcert (No Browser Warnings)
```bash
# Use mkcert for locally-trusted certificates
docker-compose -f docker/docker-compose.https-mkcert.yml up -d
```
**📖 See [HTTPS Setup Guide](docs/admin/security/README_HTTPS.md) for detailed instructions.** HTTPS helper scripts live in `scripts/` (e.g. from project root: `bash scripts/setup-https-mkcert.sh`, `bash scripts/start-https.sh`).

### Monitoring & Analytics
```bash
# Alternate compose files (local-test, remote, analytics, https) are in docker/; use -f docker/docker-compose.xxx.yml

# Deploy with full monitoring stack (Prometheus, Grafana, Loki)
docker-compose -f docker-compose.yml -f docker/docker-compose.analytics.yml --profile monitoring up -d
# Grafana: http://localhost:3000
# Prometheus: http://localhost:9090
```

**📖 See [Deployment Guide](docs/admin/configuration/DOCKER_PUBLIC_SETUP.md) for detailed instructions**  
**📖 See [Docker Compose Setup](docs/admin/configuration/DOCKER_COMPOSE_SETUP.md) for configuration options**

---

## 🔧 Configuration

TimeTracker is highly configurable through environment variables. For a comprehensive list and recommended values, see:

- [`docs/admin/configuration/DOCKER_COMPOSE_SETUP.md`](docs/admin/configuration/DOCKER_COMPOSE_SETUP.md)
- [`env.example`](env.example)

Common settings:

```bash
# Timezone and locale
TZ=America/New_York
CURRENCY=USD

# Timer behavior
SINGLE_ACTIVE_TIMER=true
IDLE_TIMEOUT_MINUTES=30
ROUNDING_MINUTES=1

# User management
# Note: Only the first username in ADMIN_USERNAMES is auto-created during initialization.
# Additional usernames must self-register (if ALLOW_SELF_REGISTER=true) or be created manually.
ADMIN_USERNAMES=admin,manager
ALLOW_SELF_REGISTER=false

# Security (production)
SECRET_KEY=your-secure-random-key
SESSION_COOKIE_SECURE=true
```

---

## 📊 Analytics & Telemetry

TimeTracker includes **optional** analytics and monitoring features to help improve the application and understand how it's being used. All analytics features are:

- ✅ **Privacy-first** — No personally identifiable information (PII) is collected
- ✅ **Disable anytime** — Install census is on by default for new installs; uncheck in setup or Admin → Usage statistics to opt out
- ✅ **Self-hostable** — Run your own analytics infrastructure
- ✅ **Transparent** — All data collection is documented

### What We Collect (When Enabled)

#### 1. **Structured Logs** (Always On, Local Only)
- Request logs and error messages stored **locally** in `logs/app.jsonl`
- Used for troubleshooting and debugging
- **Never leaves your server**

#### 2. **Prometheus Metrics** (Always On, Self-Hosted)
- Request counts, latency, and performance metrics
- Exposed at `/metrics` endpoint for your Prometheus server
- **Stays on your infrastructure**

#### 3. **Error Monitoring** (Optional - Sentry)
- Captures uncaught exceptions and performance issues
- Helps identify and fix bugs quickly
- **Opt-in:** Set `SENTRY_DSN` environment variable

#### 4. **Install census** (Optional, anonymous)
- Daily phone-home to the project’s first-party census (`POST /v1/ping`, `schema_version` 3) when sharing is enabled
- Fixed allowlisted schema: install UUID, app (`timetracker`), version, install method, locale; product fields under `dims` (seat bucket, auth/db/runtime enums, feature allowlist). Undeclared keys are dropped.
- Optional events: `upgraded` / `goodbye` in addition to `first_seen` / `heartbeat`
- **No Grafana / vendor OTLP phone-home**
- **No PII:** no emails, hostnames, project/time content
- **Opt-out for new installs:** setup wizard checkbox is checked by default; disable via Admin → Usage statistics (leave `ENABLE_TELEMETRY` unset). Optional ops override: `ENABLE_TELEMETRY=true|false`
- Hosted by the project when sharing is on · architecture: [`docs/telemetry-architecture.md`](docs/telemetry-architecture.md)

**Rollouts and kill switches** use **environment variables** and [`app/config.py`](app/config.py) (for example `DEMO_MODE`, `ALLOW_SELF_REGISTER`, `ENABLE_TELEMETRY`, `SINGLE_ACTIVE_TIMER`). **Per-user UI visibility** preferences are stored on the user record. With **`DEMO_MODE`**, the auto-created login is a standard **user** (no admin or settings access); see [`docs/deploy/RENDER.md`](docs/deploy/RENDER.md).

### How to Enable Analytics

```bash
# Enable Sentry error monitoring (optional)
SENTRY_DSN=https://your-sentry-dsn@sentry.io/project-id
SENTRY_TRACES_RATE=0.1  # 10% sampling for performance traces

# Prefer Admin → Usage statistics. Optional ops override / kill-switch:
# ENABLE_TELEMETRY=true   # force on
# ENABLE_TELEMETRY=false  # force off (suppresses UI preference)

# Optional: export traces/metrics to YOUR OpenTelemetry collector
OTEL_EXPORTER_OTLP_ENDPOINT=https://your-collector.example/otlp
OTEL_EXPORTER_OTLP_TOKEN=your-token
```

### Self-Hosting Monitoring

You can self-host Prometheus (and optional dashboards) for complete control:

```bash
# Use docker-compose with monitoring profile
docker-compose --profile monitoring up -d
```

This starts:
- **Prometheus** — Metrics collection and storage
- **Local Grafana** (optional profile) — Visualization of *your* Prometheus data
- **Loki** / **Promtail** (optional) — Log aggregation

### Privacy & Data Protection

> **Telemetry**: TimeTracker can send an anonymous install census ping (version/platform). Sharing is **on by default for new installs** (opt-out); disable anytime via Admin → Usage statistics. No personal data is collected. Leave `ENABLE_TELEMETRY` unset unless you need an ops override.

**What we DON'T collect:**
- ❌ Email addresses or usernames
- ❌ Stored IP addresses (the census receiver looks up a country from the address and stores only the country)
- ❌ Project names or descriptions
- ❌ Time entry notes or client data
- ❌ Any personally identifiable information (PII)

**Your rights:**
- 📥 **Access**: View all collected data
- ✏️ **Rectify**: Correct inaccurate data
- 🗑️ **Erase**: Delete your data at any time
- 📤 **Export**: Export your data in standard formats

**📖 See [Privacy Policy](docs/privacy.md) for complete details**  
**📖 See [Analytics Documentation](docs/analytics.md) for configuration**  
**📖 See [Events Schema](docs/events.md) for tracked events**

---

## 🛣️ Roadmap

### Shipped (no longer “planned”)
- **Push notifications** — Browser/PWA web push + optional FCM device registration (VAPID / Firebase env)
- **Automation / workflows** — Rule engine, admin UI, and API (`workflows`)
- **Forecasting** — Budget/project forecasting + CRM deal forecast (optional LLM narrative)
- **FatturaPA / SDI** — Italian e-invoicing XML + intermediary adapter ([docs](docs/admin/configuration/FATTURAPA_SDI.md))
- **Credit notes, dunning & line tax** — Credit notes, reminder policies/late fees, per-line tax/discounts

### Planned Features
- 📊 **Advanced Analytics** — Deeper charts, insights, and cross-module reporting options
- 🔌 **API Extensions** — Additional RESTful API endpoints for niche integrations and client parity
- 📱 **Mobile & Desktop App Enhancements** — CRM pipeline boards, finance extras, and OIDC browser redirect
- 📈 **Advanced Forecasting** — Richer AI-powered timeline and capacity predictions


---

## Technology stack

Flask, SQLAlchemy, PostgreSQL/SQLite, Tailwind CSS, Docker — see [Architecture](docs/ARCHITECTURE.md) · [Project Structure](docs/development/PROJECT_STRUCTURE.md) · [UI Guidelines](docs/UI_GUIDELINES.md).

---

## 🤝 Contributing

We welcome contributions! Whether it's:

- 🐛 **Bug Reports** — Help us identify issues
- 💡 **Feature Requests** — Share your ideas
- 📝 **Documentation** — Improve our docs
- 💻 **Code Contributions** — Submit pull requests

### Quick Start for Contributors

1. **Fork and Clone**
   ```bash
   git clone https://github.com/your-username/TimeTracker.git
   cd TimeTracker
   ```

2. **Set Up Development Environment**
   ```bash
   # Use SQLite for quick local testing
   docker-compose -f docker/docker-compose.local-test.yml up -d
   ```

3. **Make Your Changes**
   - Follow the [Contributing guidelines](CONTRIBUTING.md) and [full Contributing doc](docs/development/CONTRIBUTING.md)
   - Write tests for new features
   - Update documentation as needed

4. **Submit a Pull Request**
   - Create a clear description of your changes
   - Reference any related issues
   - Ensure all tests pass

**📖 [CONTRIBUTING.md](CONTRIBUTING.md)** — Quick contributing overview  
**📖 [Full Contributing Guidelines](docs/development/CONTRIBUTING.md)** — Setup, standards, PR process  
**📖 [DEVELOPMENT.md](docs/DEVELOPMENT.md)** — Run locally, tests, releases  
**📖 [Local Testing with SQLite](docs/development/LOCAL_TESTING_WITH_SQLITE.md)** — Docker SQLite setup

---

## 📄 License

TimeTracker is licensed under the **GNU General Public License v3.0**.

This means you can:
- ✅ Use it commercially
- ✅ Modify and adapt it
- ✅ Distribute it
- ✅ Use it privately

**See [LICENSE](LICENSE) for full details**

---

## Support

If TimeTracker saves you money, **[a star on GitHub](https://github.com/drytrix/TimeTracker) helps others find it.**

- **Support the project / hide donate prompts:** [Support & Purchase Key](https://timetracker.drytrix.com/support) — donate or buy a one-time key to remove donate prompts in your instance
- **Documentation:** [`docs/`](docs/)
- **Bug reports:** [Open an issue](https://github.com/drytrix/TimeTracker/issues)
- **Discussions:** [GitHub Discussions](https://github.com/drytrix/TimeTracker/discussions)

---

<div align="center">

**[★ Star on GitHub](https://github.com/drytrix/TimeTracker)**

Built with care for the time-tracking community

</div>

---

<p align="center">
  <a href="https://drytrix.com/?utm_source=github&amp;utm_medium=readme&amp;utm_campaign=timetracker">
    <picture>
      <source media="(prefers-color-scheme: dark)" srcset="https://drytrix.com/assets/images/drytrix-logo-dark.svg?v=2">
      <img src="https://drytrix.com/assets/images/drytrix-logo.svg?v=2" alt="DryTrix" height="32">
    </picture>
  </a>
  <br>
  <sub>Made in Belgium by <a href="https://drytrix.com/?utm_source=github&amp;utm_medium=readme&amp;utm_campaign=timetracker">DryTrix</a>: free, open-source software.</sub>
</p>
