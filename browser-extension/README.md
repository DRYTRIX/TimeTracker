# TimeTracker Browser Extension

Manifest V3 browser extension for everyday time tracking against a self-hosted TimeTracker instance. Built with a clean, Apple-inspired 3-tab popup (**Timer / Recents / Insights**), keyboard-first workflows, manual time entry, and zero backend changes — uses the same `/api/v1` surface as the [desktop](../desktop/) and [mobile](../mobile/) apps (no session cookies or Socket.IO).

## Features

### Timer
- **Unified search**: one search bar (`/` to focus, arrows + `Enter` to select, `Shift+Enter` for instant start) across projects, clients, and open tasks
- **Quick picks**: Favorites (with inline ★ star/unstar) and Recent chips; restores both your last-used project and task
- **Quick create**: inline **New project** sheet (with client picker & `+ Client`) and inline **Create task** right inside the task menu
- **Notes, billable & tags**: recent-note suggestion chips, `$ Billable` toggle pill, and inline `# tags`
- **Manual time entry**: 1-click `Manual` pill inside the Timer tab with presets (`15m`, `30m`, `45m`, `1h`, `2h`) or free-text durations (`1h 30m`, `1:30`, `1.5`, `45m`) and live parsed preview
- **Running view**: large live `tabular-nums` clock, always-visible auto-saving note, live `$ Billable` toggle, live task switcher, `-5m` / `-15m` start-time backdate, pause / resume / stop, 2-click **Discard** (stops & deletes accidental timers), and **Quick switch** chips below
- **Subtle tab URL suggestion**: quiet 1-click suggestion banner when the active tab matches a project (toggleable in Settings)

### Recents
- Last 7 days grouped by day with daily totals (`Today · 4h 15m`)
- True **1-click resume / switch** (auto-stops a running timer and starts the clicked entry)
- Click any entry to expand an **inline quick-editor** (edit note, toggle billable, or delete)
- Direct link to full history on your server

### Insights
- Today's tracked total (including running timer), billable total, and entry count (plus live `Today` pill in the popup header)
- Weekly goal progress from `/api/v1/weekly-goals`
- Last-7-days bar chart and clickable Top Projects (jump straight to Timer)

### Everywhere
- Global keyboard shortcuts: `Alt+Shift+S` start/stop timer, `Alt+Shift+T` open popup (customizable at `chrome://extensions/shortcuts`)
- Right-click any selected text → *Track time: "…"* — starts the last-used project with the selection as note
- Live toolbar badge with elapsed time (red while recording, gray while paused; toggleable)
- Server-authoritative idle flow (Issue #722): the server arms the "Still working?" prompt, all devices share one check (first answer wins), and the extension never stops the timer itself. Idle timeout and unanswered action are shown read-only in Settings
- Auto light/dark design system (`styles/tokens.css`) and `prefers-reduced-motion` support

## Load unpacked (development)

1. Open Chrome / Brave / Edge → **Extensions** → enable **Developer mode**.
2. Click **Load unpacked** and select this `browser-extension/` directory.
3. Open **Options** (or click the gear icon in the popup).
4. Enter your TimeTracker **base URL** (e.g. `https://timetracker.example.com` or `http://localhost:8080`).
5. Sign in with username + password (2FA supported) or paste an API token from **Admin → API tokens**.
6. Allow host access when prompted.

### Preview the UI without the extension runtime

The popup and options pages run in a plain browser with demo data via `dev/mock.js` (a no-op inside the real extension):

```bash
cd browser-extension
python -m http.server 8090
# open http://localhost:8090/popup/popup.html
# hash options: #idle (idle view), #paused (paused timer)
```

## Test & package

```bash
cd browser-extension
npm test
npm run zip          # Chromium / Chrome Web Store
npm run zip:firefox  # Firefox
```

`npm run zip` creates `dist/timetracker-extension-vX.Y.Z.zip`.

## Required API scopes

Password login mints a broad app token. For manual API tokens, include:

| Scope | Purpose |
|-------|---------|
| `read:time_entries` / `write:time_entries` | Timer status, start/stop/pause/resume, manual log, inline edit/delete, recents |
| `read:projects` / `write:projects` | Project list, favorites toggle, quick-create |
| `read:tasks` / `write:tasks` | Task search/picker + quick-create |
| `read:clients` / `write:clients` | Client names, inline create |
| `read:users` | Session check (`users/me`) + weekly goals |
| `read:reports` | Insights tab (summary report) |

Without `read:reports` / `read:users`, the Insights tab degrades gracefully.

## Layout

```
browser-extension/
  manifest.json        # MV3, commands, contextMenus, activeTab
  background.js        # poll, badge, icons, idle grace (#722), heartbeat, shortcuts, context menu
  popup/               # popup.html/css + main.js, timer-tab.js, recents-tab.js,
                       # insights-tab.js, search.js, text.js
  options/             # options.html/css/js — connect (password+2FA / token),
                       # read-only server policy, badge & URL-suggest preferences
  styles/tokens.css    # shared Apple-style design tokens (light/dark)
  lib/api.js           # /api/v1 client
  lib/messages.js      # centralized English message catalog
  lib/url_suggest.js   # tab URL -> project suggestion matcher
  lib/format.js        # UTC-safe formatting, grouping & duration parser (tested)
  lib/icons.js         # inline SVG icon set
  dev/mock.js          # browser-preview shim with demo data (no-op in production)
  icons/               # toolbar icons (idle + running)
  build/               # packager (zip.js) + Firefox manifest
  test/                # node --test suite (api, helpers, messages)
```
