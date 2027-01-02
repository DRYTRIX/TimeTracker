# Changelog

All notable changes to TimeTracker will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- **Payments** — Nano (XNO) is a payment method when recording a payment by hand (create and edit forms), for XNO received outside the gateway checkout; it is labelled "Nano (XNO)" in payment lists.
- **AI Helper** now offers AI API (aiapi.network) (`aiapi_network`) in the provider list, with endpoint auto-fill, suggested chat models and the stored-key switch guard.
- **AI Helper** now offers Voight (`voight`) in the provider list, with endpoint auto-fill, suggested chat models and the stored-key switch guard.
- **Workforce** — Optional admin-only [Base USDC payroll CSV review](docs/USDC_PAYROLL.md). Match a separate net payment file to approved weekly timesheets, check available funds and export only addresses and amounts for manual review on Bitpont. Disabled by default.
- **Browser extension** — New popup with three tabs: Timer (one search for projects and tasks, favorites, manual entry, editing the running timer), Recents (continue, edit or delete entries of the last 7 days) and Insights (today, weekly goal, top projects). Shortcuts: `Alt+Shift+S` starts or stops the timer, `Alt+Shift+T` opens the popup.

### Fixed

- **Analytics** — The "Payments Over Time" chart and the revenue in project profitability count completed payments only. Until now pending, failed and refunded payments were added too (#1201).
- **Integrations** — The DATEV, Dexxter, QuickBooks and Xero exports include overdue invoices. Until now an invoice was left out from the day it became overdue until it was paid.
- **API** — Time entries sent with a UTC offset or `Z` are now stored at the right time in the app's timezone. Until now `09:00Z` was stored as 09:00, whatever the timezone, so entries could land on another day or month. Times without an offset are stored as sent, as before (#1183).
- **API and web** — Answering the idle check with "keep until" and a time with a UTC offset or `Z` no longer fails with a server error.
- **PDF designer** — Text is exported where the canvas shows it, for invoices and quotes; before, it sat a little too high in the PDF. Saved templates keep their look until you save them in the designer again, so check the preview then. The logo keeps its proportions, and an imported JSON template appears on the canvas with all its elements and its own table columns. Tables no longer move when you save while zoomed.
- **Docker** — `docker-compose.example.yml` starts without the settings of the optional Peppol bridge.
- **AI Helper** — the Anubis Router suggestions list `deepseek/deepseek-v4.1-flash-1214-abliterated` instead of `deepseek/deepseek-v4.1-flash-1017-abliterated`, which is no longer in the provider's model list.

## [5.26.0] - 2026-12-30

### Added

- **Payment gateways** — Nano (XNO) provider: invoices in XNO, EUR or USD get an exact XNO quote, a pay page with a `nano:` QR code, and automatic confirmation from the Nano ledger (pay page polling plus a scheduled check). The gateway only reads the ledger and never holds a key. See `docs/PAYMENT_TRACKING.md`.
- **AI Helper** now offers Xindu (`xindu`) in the provider list, with a direct link to https://xindu.xyz, endpoint auto-fill (`https://xindu.xyz/v1`), suggested chat models, and the stored-key switch guard.
- **Android closed test** — A public `/testers` page explains step by step how to join the Google Play test, with a share button. Phone browsers on Android get a "become a tester" banner (hidden for 30 days with "Not now") and the footer links to the page. Everything is off until `TESTER_GROUP_URL` names the tester group. In English, Dutch, German and French.
- **Mobile app** — "Try the demo" on the sign-in screen, for people without a server of their own.

### Changed

- **Mobile app** — New look that matches the web app: its fonts (now part of the app instead of downloaded from Google), colours, copper for a running timer, and even cards and buttons, in light and dark. Home starts with the running timer or a "Start timer" button. The bar at the bottom has five tabs; Settings moved to the top of Home and to More, together with signing out. API token sign-in is behind "Use an API token instead". Android shows the logo while the app starts.

### Security

- Only administrators can connect, test, sync or download the export of a global integration (accounting, Slack, mailbox and others). Until now any signed-in user could download the export with the company's invoices, or connect the integration to an account of their own.
- E-mails synced from the company's mailbox are shown on clients, leads and deals only to administrators and to roles with the new permission "view_synced_emails". The mailbox's own address no longer links an e-mail to a lead or client.
- SSO: an address that the identity provider marks as unverified no longer gives the admin role through `OIDC_ADMIN_EMAILS` or `SAML_ADMIN_EMAILS`.
- The client import checks for each row whether the user may create or edit that client. Until now any signed-in user could overwrite existing clients.
- The activity feed and its live updates show users only their own activities. Administrators still see all of them.
- Live team chat checks the membership in the right way. Until now users could follow channels they are not in, and members did not get new messages live.
- A deal can only be linked to clients, contacts, leads, quotes and projects that the user can open, in the web form and in the API. Only administrators can assign a deal to somebody else through the API.

### Fixed

- MCP `list_my_projects` and `find_project` now return project tasks (#1170).
- **AI Helper** now deduplicates full `/chat/completions` base URLs, rejects non-HTTP(S) schemes and whitespace-only or `Bearer`-prefixed keys cleanly, surfaces HTTP-200 `{"error": ...}` gateway error envelopes and non-object JSON payloads instead of reporting false-positive connections, supports list-formatted content blocks, and keeps named provider presets from inheriting `AI_BASE_URL` / `AI_MODEL` configured for a different `AI_PROVIDER` in `.env`.
- **Project health** — Rejected expenses no longer count towards the budget burn on a project's health page and in `/api/v1/projects/<project_id>/health`. Until now a rejected expense could turn a project from "Healthy" to "Critical". Pending, approved and reimbursed expenses count as before.
- **Inventory turnover** — The report and its API now use the average stock during the period, over all warehouses, with each level weighted by how long it lasted. Until now they used today's stock, so a sold-out item showed a turnover of 0 and "Very Slow".
- **Scheduled reports** — "Custom (Cron)" schedules now run at the times entered. Until now they were sent every day at 08:00, whatever the expression. An invalid expression is refused when the schedule is created. All schedules now run at their time in the app's timezone instead of UTC.
- **Scheduled reports** — "Use previous calendar month as date range" now also works for a monthly report that is not split by a custom field. Until now such a report covered the 30 days before it was sent, or the dates saved in the view every time. Reports split by a custom field are sent again: they failed as soon as a project had time in the period.
- **Invoice and quote PDFs** — A long items table now continues on the next page with its header, and the totals and notes follow below it. Until now the rows ran over the page number and out of the first page (#1172).
- **QuickBooks and Xero** — Invoices of clients without a mapping are sent again. Until now each of them failed, although the sync reported success.
- **Update notice** — The release notes in it can be scrolled with the keyboard.
- **Mobile app** — The Finance tab and the date format now work for users who are not administrators. Until now the app's sign-in was refused at `/api/v1/users/me`. A part of the Finance tab that cannot be loaded no longer blocks the rest.
- **Mobile app** — "This month" on the Finance tab shows the tracked hours instead of dashes, and amounts show their currency.
- **Mobile app** — It now notices that the phone is offline and queues changes right away, and it stops asking for the timer after signing out.

## [5.25.2] - 2026-12-28

### Security

- Payment totals on the Reports page and in the payment analytics include only payments on invoices the user created, as on the payments list. Until now they covered every project the user had logged time on, and counted a payment once per time entry. The payment method filter lists only methods from the user's own payments.
- The project profitability API gave every signed-in user the payments, expenses and costs of all projects. Users who are not admins now get only their own figures. The overdue invoice banner on the dashboard counts only invoices the user can open.

### Fixed

- **Budget cost trend showed steady spending as a fall** — "Change" on a project's budget page compared the running week with a first week cut off by the 90-day window, so 200 on every working day read as -75% on a Monday. The change and the trend now compare whole weeks only (whole days or months in the API). The chart, the average and the weeks listed are calculated as before, but "today" is now the date in the time zone from Settings. With fewer than two whole weeks the page shows "N/A" and `/api/budget/cost-trends/<project_id>` returns `null` instead of 0.
- The iOS app builds again; it now needs iOS 15 or newer.
- Desktop: updated the bundled `semver` 7 dependency to 7.8.6 to resolve a reported vulnerability.

### Added

- The About page shows "Made in Belgium by DryTrix" with a link.

## [5.25.1] - 2026-12-27

### Security

- Closed open authorization and IDOR reports: invoice SDI send, inventory API role checks, workflow actions, time-entry reassignment, invoicing from time entries, deal contacts, Peppol inbox, API comments, kiosk project lists, lead conversion, report builder lists, invoice pay, and quote comments.
- Hardened the same class of gaps on invoice approval, invoice-unbilled, API project/client create, recurring invoices, expenses, mileage, quotes, kanban reads, report dropdowns, and kiosk inventory reads.
- Quote, filter-chip, Gantt, search, mention, report, kiosk, purchase-order, and client-message XSS sinks now keep untrusted values as text.
- CSV and Excel exports neutralize formula injection through shared helpers. Text that starts with `=`, `+`, `-`, `@`, tab, or a line break is stored as text; plain numbers are kept.
- SSO account matching is issuer + subject only. Optional verified-email linking is behind `SSO_LINK_BY_VERIFIED_EMAIL` (default off) and never auto-links admin accounts.
- SAML SP-initiated login binds ACS responses to the AuthnRequest ID. IdP-initiated login requires `SAML_ALLOW_IDP_INITIATED=true`. Consumed assertion IDs are tracked to block replay.
- Kiosk login goes through the same 2FA, forced password change and rate limit as the normal login.
- Scheduled reports can only use report views their creator may open, are generated with the creator's rights, and check this again at every run. Shared report links use the rights of the report's owner.
- Only approvers can change the status of expenses, mileage and per diem claims, in bulk and through the API. Until now owners could approve their own.
- Team chat shows only raster images and PDF files inline; SVG files are downloaded.
- Comments, inline button handlers, notifications, calendar colours and several admin pages now escape user text.
- Workflow rules of non-admins can only email their owner, and webhook actions need an admin rule.
- Client-portal-only accounts have no inventory API access.
- Project and client lists in forms and filters show only what the user may see. A record keeps the project and client it already has.
- OIDC login requires a verified ID token, nonce on the fallback parse path, and matching `userinfo.sub`. SAML and OIDC logins use the same 2FA gate as local login.

### Added

- **Loss reason for deals** — The deal form asks for an optional loss reason when the stage is Closed Lost, and suggests the reasons already used in the lost deals the user may see. After a deal is dragged to Closed Lost on the pipeline board, the notification links to that field; the board itself asks nothing. A lost deal's page shows its reason, or "No reason given", with a link to add or change it. Until now a reason could only be sent through the API.

- **Deal results page** — CRM → Deal Results (`/deals/results`) shows, for the deals won or lost in a chosen period, the win rate (won out of won and lost; open deals are not counted), the median days from creation to close for won deals, and the loss reasons with "No reason given" as its own row. The win rate by value and the lost amounts are kept per currency. Admins see all deals, other users their own, as on the Deal Forecast page.

- **Receivables aging report** — Reports → Receivables Aging (`/reports/receivables-aging`) shows what each client still owes, per currency, split into not due, 1-30, 31-60, 61-90 and over 90 days past due, with CSV export. Amounts are net of payments and credits and include late fees; different currencies are never added together. Admins see all invoices, other users the ones they created.

- **Quote to invoice comparison** — Accepted quotes show the gross total of linked issued invoices, with invoice links and the difference from the quote when all amounts use its currency.

- **AI Helper** now offers Cheaper Inference in the provider list. Selecting it fills in the API endpoint and suggests chat models.

- **AI Helper** now offers Infer in the provider list. Selecting it fills in the API endpoint and suggests chat models; switching to or from it with a saved key asks for a new key first, as for Cheaper Inference.

- **AI Helper** now offers MartLLM in the provider list. Selecting it fills in the API endpoint and suggests chat models; switching to or from it with a saved key asks for a new key first, as for Cheaper Inference and Infer.

- **AI Helper** now offers Anubis Router in the provider list. Selecting it fills in the API endpoint and suggests chat models; switching to or from it with a saved key asks for a new key first, as for Cheaper Inference, Infer and MartLLM.

- **AI Helper** now offers GMI Cloud in the provider list. Selecting it fills in the API endpoint and suggests chat models; switching to or from it with a saved key asks for a new key first, as for Cheaper Inference, Infer and MartLLM.

- **AI Helper** now offers TrustedRouter in the provider list. Selecting it fills in the API endpoint and suggests chat models; switching to or from it with a saved key asks for a new key first, as for Cheaper Inference, Infer and MartLLM.

### Fixed

- Links, the active menu item and other blue text are readable in dark mode.
- The sign-in card is centred in the window again.
- iPhones and iPads get a proper home-screen icon from the kiosk, client portal and setup pages.
- **Estimates vs Actuals left out time without a task** — A project's actual hours added up its tasks only, so 100 hours estimated with 60 logged on tasks and 70 on the project itself read as 40 under the estimate instead of 30 over. The report page, its API routes and the MCP tool `report_budget` now count all finished time of the project, as the project list and dashboard do. A project without its own estimate is still compared by its tasks: the sum of their estimates against the time on them.
- **Bank reconciliation misread CSV files from many banks** — A line dated 14.03.2026 or with an amount such as 1'250.00 was dropped without a word, 1,500 was imported as 1.50, and a file with semicolons gave "No transactions found in file". Dates, amounts and separators are now read as banks write them, including (50.00) and 50.00- for money out, and whether day or month comes first is decided once per file. The page lists the lines it could not read, and the dates and amounts the file leaves in doubt. Lines imported earlier are not changed.
- **Bank reconciliation took money out for money received** — A supplier payment of -500.00 was suggested for a customer's open invoice of 500.00, and Confirm recorded it as received and marked the invoice paid. A line of USD 500 did the same for a EUR 500 invoice. Now only money received, in the invoice's currency, is suggested and can be confirmed; other lines stay in the queue and can be ignored. A CAMT.053 receipt with a bank charge in its details is no longer read as money out, and lines from a file without a currency get the currency from Settings instead of EUR. Payments already recorded are not changed: look under Matched for negative amounts and other currencies and compare them with the bank statement, since a CAMT.053 receipt with a charge was stored as negative too. Refund Payment on a wrong payment reopens its invoice.
- **Calendar opened a day early west of UTC** — The calendar page read its start date as midnight UTC. In the Americas the day view showed yesterday, the month view opened on the previous month on the 1st, and a click on a day in the month view started a new event on the day before. The date is now read in the browser's time zone.
- **Editing a deal changed fields nobody touched** — Saving the deal form unchanged turned a deal in CHF, or any currency but EUR, USD and GBP, into EUR, wrote "None" into an empty description or notes, cleared a value of 0, and removed the project, an accepted or expired quote and an inactive client or contact. An admin who edited a colleague's deal became its owner. The form now keeps these values and still offers the deal's own currency, stage, client, contact and quote when the lists no longer do. Every field can still be changed or cleared on purpose.
- **Deals closed in the form stayed open** — Setting a deal to Closed Won or Closed Lost in the create or edit form changed only its stage: the deal stayed open without a close date, was still counted on the Deal Forecast page and was missing under the Won or Lost filter. The form now closes the deal, and reopens it when it moves back to an open stage, as dragging it on the pipeline board does. `POST /api/v1/deals` with a closed stage now closes the deal too.
- **Budget used now includes project costs** — The budget used on the project list, project page, budget pages and budget alerts counted hours only, although the burn rate next to it and the docs include project costs. A EUR 10,000 project with EUR 6,000 of time and a EUR 5,000 subcontractor showed 60% used and raised no alert; it now shows 110%. Billable costs in the default currency count; costs in other currencies are listed on the project's budget page instead of being added, also in the burn rate and cost trend.
- **Overdue banner with several currencies** — The dashboard banner added the outstanding amount of every overdue invoice into one number and labelled it with the default currency, so EUR 2,500 and USD 4,000 overdue read as 6,500 euros. It now shows one amount per currency (`EUR 2,500.00 + USD 4,000.00`), each with its currency code.
- **Invoice totals with several currencies** — The cards above the invoice list (Total Invoiced, Total Paid, Outstanding, Overdue) and the client portal report, with its CSV export, added invoices in different currencies into one number, and the report labelled it with one of them. They now show one amount per currency, for example "EUR 3000.00" and "USD 5000.00". With a single currency nothing changes.
- **Outstanding amounts with several currencies** — The Outstanding card on the client portal dashboard and the summary below the invoice Excel export added invoices in different currencies into one number, so EUR 600 and USD 5,000 to pay read as 5600.00 EUR. The card now shows one amount per currency, and the export has one row per currency with its code in the third column. With a single currency both look the same as before.
- **Payment totals with several currencies** — The cards above the payments list (Total Amount, Completed, Gateway Fees) and the summary below the payments Excel export added payments in different currencies into one number, so EUR 1,000 and USD 5,000 read as €6000.00. The cards now show one amount per currency, and the export has one row per currency with its code in the third column. With a single currency nothing changes.
- **Refunded payment left the invoice paid** — Refunding an invoice's only payment, with the Refund button or through `PUT`/`PATCH /api/v1/payments/<id>`, cleared the amount paid but left the invoice status "paid", so an invoice with EUR 1,000 outstanding was never treated as overdue. The invoice now goes back to "sent", as it does when the payment is edited in the web form or deleted. The same applies to a payment set to failed or pending through the API.
- **Late interest counted the same days several times** — With more than one annual-interest level in a reminder policy, each level charged interest from the due date again. Levels at 7, 14 and 30 days added interest for 51 days to an invoice that was 30 days overdue, or for 90 days when all three were due in the same run. Each level now charges only the days since the previous interest level. Late fees already on invoices are not changed.
- **Desktop Kanban translations** — The Kanban view's title, filters, buttons, toasts and empty state now follow the selected desktop language (#1075).
- **Milestone popup, contextual help and mobile getting-started sheet open above the top bar** — These three overlays used Tailwind classes (`z-[110]`, `z-[2000]`, `z-[9998]`/`z-[9999]`) that were never generated, because their scripts were not in the Tailwind content scan. They sat below the top bar and bottom navigation, so their backdrops and buttons could be covered; the script files are now scanned and the overlays open above both.
- **Calendar agenda translations** — Duration units and billable/non-billable badges now follow the selected UI language (#1073).
- **Burn rate window off by one** — `calculate_burn_rate` queried a 31-day window for "last 30 days" (both ends inclusive) but divided the total by 30, so activity on the oldest boundary day inflated the daily/weekly/monthly burn rate and the estimated completion date built from it. The query window now spans exactly the requested number of days.
- **Weekend overtime day count** — A day with weekend overtime hours (when weekends are excluded from standard hours) wasn't counted in `days_with_overtime` on the overtime report, analytics dashboard and Excel export, even though its hours were correctly added to total overtime. Such days are now counted correctly.
- **Budget alerts near 100%** — A project at, for example, 99.96% of its budget was rounded to 100.0% for display and then compared against that rounded value, so it incorrectly fired a "budget limit reached" alert while still genuinely under budget. Alert thresholds now compare the raw, unrounded percentage; the rounded value is still shown in the alert.
- **Deal forecast with several currencies** — The Deal Forecast page and `GET /api/v1/deals/forecast` no longer add EUR, USD and GBP deal values into one total. The page shows the open and weighted value per currency, in the cards and in each stage row; the API adds `currency` and `by_currency` (overall and per stage) and returns `null` for the single-number totals when open deals use more than one currency. Single-currency pipelines show the same numbers as before.
- **AI forecast and AI helper replies** — A forecast reply whose `risks` or `recommendations` is a single string now shows as one item instead of one item per character, and other non-list values no longer crash the forecast or show object keys as risks. An unfenced actions block whose payload contains a list (for example `tags`) is no longer dropped. Offline tests pin how both parsers read well-formed and malformed replies.
- **Lapsed quotes now expire** — A sent quote stayed "sent" after its valid-until date because nothing marked it expired, so the expired-quote email was never sent. A daily job (09:15) now marks sent quotes past their valid-until date as expired, releases their stock reservations and notifies the creator and admins once. A quote stays valid through its valid-until date.
- **Quote acceptance rate** — The quotes list divided accepted quotes by quotes still awaiting an answer, so 3 accepted, 1 rejected and 2 still sent (one of them past its date) showed 150%; once the lapsed quote is expired it now shows 60%. It now shows accepted quotes as a share of decided ones (accepted, rejected or expired); drafts and open quotes are not counted, and it shows 0% until a quote is decided.
- **Help shortcut wording** — The help page now lists Ctrl+K / Cmd+K for the command palette and Shift+? for the shortcut list, instead of saying a bare `?` opens the palette.
- **API token dialog translations** — The Create Token button and the labels, hints and buttons of the create-token dialog on Admin → API Tokens now follow the selected UI language (#1072).
- **PDF layout layer buttons** — The visibility, lock and layer order buttons in the invoice and quote PDF layout editors now have translatable labels, so screen readers can announce them.
- **Delete confirmation opens on top of the edit dialog** — The shared confirm dialog's overlay class (`z-[2000]`) was never generated, because Tailwind did not scan its file. Deleting from the time entry edit dialog therefore opened the confirmation behind it; the file is now in the Tailwind content scan, so the confirmation appears on top.
- **Client filter includes project time** — Choosing a client on the Time Entries page, its CSV and PDF exports, or the Unpaid Hours report only found time logged directly on the client, so a client whose time is on projects showed 0 hours. Time on the client's projects is now included.
- **Overpaid invoice left the paid status** — Editing a payment in the web form so that the invoice was overpaid set a paid invoice back to "sent" and left an open one open, so an invoice of EUR 1,210 with EUR 1,500 received could show as overdue. Deleting one of several payments, or changing its status in bulk, did the same when the remaining payments still exceeded the total. The invoice is now "paid", as it already was when the payment was recorded or changed through the API.
- **Completing payments in bulk marks the invoice paid** — Changing pending payments to "completed" from the payments list added them to the invoice but left its status alone, so an invoice paid in full stayed "sent" and, past its due date, the client portal still told the client it was overdue. The invoice now becomes "paid" when the payments cover it, as when a payment is recorded or edited; a draft then gets its number and its time entries are billed. If the draft cannot get its number, that payment is left as it was and the others are updated.

### Changed

- New logo: a T built from time blocks, with the running one in copper. It replaces the old clock and check in the web app, favicons, browser extension, desktop and mobile apps, and link previews. The extension icon turns copper while a timer runs.
- Buttons, links, checkboxes and charts that still used the old indigo now use the steel blue brand colour. The desktop app, mobile app and browser extension use the same palette.
- **Usage statistics: country** — The census receiver now looks up a country from the IP address of the ping, on the server itself, and stores only the country, never the address. The Usage statistics page and the privacy pages say so.
- **Time entries inline edit errors** — When toasts are unavailable, duration and notes errors on the time entries list now use the shared `ttAlert` dialog instead of the browser's native `alert()` (#1077).

## [5.25.0] - 2026-12-18
### Added

- **Atlas Cloud AI helper provider** — Added `atlascloud` as a named AI provider option (OpenAI-compatible endpoint, Bearer-token auth). Select it in Admin → System Settings → AI Helper or set `AI_PROVIDER=atlascloud` with `AI_BASE_URL=https://api.atlascloud.ai`.
- **LiteLLM AI helper provider** — Admin → Settings can select LiteLLM so the AI helper reaches Bedrock, Vertex AI, Azure, Anthropic and other backends via a provider-prefixed model string (`bedrock/...`, `vertex_ai/...`, …). Leave the base URL blank to call the provider directly (using server env vars) or point it at a LiteLLM proxy.

### Changed

- **Census opt-out default** — New installs share anonymous usage statistics by default (setup checkbox checked; uncheck to opt out). Consent version bumped to **3** so admins on installs that previously declined (or never answered) see the re-consent card once; already-sharing installs are not prompted and prior declines are not auto-enabled. Disable anytime under Admin → Usage statistics; `ENABLE_TELEMETRY` remains an ops override / kill-switch.

### Fixed

- **Stripe Checkout on API 2026-09-30.endive** — Invoice Checkout Sessions send `allowed_payment_method_types: ["card"]` instead of `payment_method_types`, which Stripe removed in that API version (the pinned `stripe==17.1.0` uses `2026-11-18.endive`). Checkout stays card-only.
- **Top bar menus open again** — The user, language and More tools menus did nothing when clicked since the sidebar rework in 5.24.0, because the click handler only matched buttons inside the sidebar. They now open with the sidebar expanded or collapsed, and no longer close an open sidebar section.

## [5.24.1] - 2026-12-11
### Fixed

- **Security advisories (authz / fail-closed)** — Task report and Excel export honor `view_all_time_entries` and project scope; report builder unpaid filter is scoped; project sub-pages and recurring-cost / time-entry APIs enforce project access; Kanban column mutations require `manage_kanban`; CRM deal/lead/activity lists default to the caller's ownership; reserved `ADMIN_USERNAMES` cannot be claimed via user edit; PayPal webhooks fail closed when verification is unconfigured; open redirect via control characters / `%09` in `next` is rejected.

## [5.24.0] - 2026-12-06
### Added

- **Census consent v2 re-ask** — Admins who previously declined anonymous usage statistics (or never answered after the opt-in switch) see the share card again once. Installs already sharing are not prompted. Compose no longer injects `ENABLE_TELEMETRY=false` by default, so Admin → Usage statistics opt-in works without an env override; set `ENABLE_TELEMETRY` only as an ops kill-switch. Toggle also syncs `Settings.allow_analytics`.
- **Census re-consent for legacy installs** — After the switch from always-on base telemetry to an opt-in census, upgrades that still had `telemetry_enabled: false` stopped reporting. Admins on those installs see a one-time card to share anonymous usage statistics (or decline). Consent is stamped with `census_consent_version` so the prompt does not return. Opting in (or enabling under Admin → Usage statistics) sends a census ping immediately; startups that already sent `first_seen` also send a heartbeat so installs appear without waiting for the daily job.
- **Declarative `data-confirm` dialogs** — Shared `ttConfirm` / `ttAlert` gain a capture-phase handler for `data-confirm` on forms, links and buttons; client portal and kiosk load `confirm-dialog.js`. CI guard `scripts/check_native_dialogs.py` and Playwright smoke `tests/e2e/confirm-dialog.spec.mjs`.

### Fixed

- **Socket.IO through nginx** — Variable `proxy_pass` with a URI path dropped the Engine.IO query string (`?EIO=4&…`), so every handshake returned 400 “unsupported protocol version”. `proxy_pass` now forwards the full request URI.
- **Redis empty `REDIS_URL`** — An empty compose default no longer attempts a connection or warns on every cache call; failures are cached with a 60s retry backoff.
- **Inventory reservation API errors** — Fulfill/cancel `ValueError` responses no longer echo exception text (CodeQL stack-trace exposure).
- **Invoices: step 1 keeps a Printed as typed by hand** — Going back to step 1 of a draft no longer replaces a Printed as typed for that invoice with the series' printed number; the field shows what the invoice prints.
- **Invoices: a two-line template with `{note}`** — Apply to lines no longer fails with a server error when the notes make a line long (the audit log cuts its cached name and request path to their columns); an unknown placeholder or a template over 255 characters, and a database error, answer a fixed text. Step 1 and Generate from Time take the line template in a multi-line field, so a line break is kept; line breaks are stored as `\n` everywhere.
- **Legal entities: Save changes saves the invoice numbering too** — The numbering block is part of the entity form: details and the default series are checked and saved together, an error in either saves nothing and shows the typed values with the error at its field. The separate Save numbering button is gone.
- **Invoices: default due date** — Cancelled invoices and invoices due on their issue date (0 days) no longer give a client's payment period; the latest invoice that does gives it, else 30 days. Terms are not taken from a cancelled invoice. A due date set by hand shows its own period ("Due on the issue date").
- **Invoices: × and Non-billable on a draft entry without a reload** — The draft page swaps in the line, the new entries block and the hours and total figures; scroll and unsaved edits stay. Without JavaScript the forms post and redirect as before.
- **Invoices: Save as draft** — The draft page has Save as draft next to Mark as issued: it saves notes and terms (and, if wanted, line edits not saved yet) and opens the invoice view; the invoice stays a draft.
- **Invoices: no 0.00 h lines; period reads "first – last"** — An entry of a few seconds that would be alone in a 0.00 h line gets no line and stays unbilled, and step 1, Generate from Time and the API say so. A line's period (`{date}`) is joined by a spaced dash, so ISO dates read well.
- **Invoices: fixed texts for time entry errors; no Notes on legal entities** — Step 1, Generate from Time, a status change and Invoice unbilled no longer show the exception text when the time entries refuse (CodeQL); the legal entity's unused Notes default is gone from its page (the column stays).
- **Invoices: draft page fixes** — × on a cost of a line with a price typed by hand no longer loses a cent; the draft's error texts are translatable literals; two "+" on a Not logged yet row at once log the cost once.
- **Invoices: line descriptions without a 500-character limit** — `invoice_items.description` is TEXT (migration 225), so a line built with `{note}` keeps all its notes instead of being cut with an ellipsis; the description fields have no 500-character cap any more.
- **Invoices: HTML invoice rows know their kind** — `rows` carry `row.kind` and `row.is_hours`, and `show_hours` is true when any row bills hours (a 1-hour time line is still hours).

### Changed

- **Gunicorn gevent worker** — Replaced deprecated eventlet with gevent; gunicorn bumped to 26.x. Postgres waits use `psycogreen.gevent`; Socket.IO uses `async_mode=gevent` when patched, and optionally `message_queue=REDIS_URL` for multi-worker setups.
- **Native dialogs removed** — Remaining template/static `alert()` / `confirm()` call sites migrated to `ttAlert` / `ttConfirm` / `data-confirm`.
- **Install census schema 3** — Opt-in phone-home payloads use `schema_version: 3` with `app: "timetracker"`, `install_method` instead of `deployment_type`, and product fields under `dims` (`user_count_bucket`, `auth_mode`, `db_backend`, `deploy_target`, `runtime`, `features`). `features` is an allowlisted subset of `invoicing`, `kanban`, `api`, `webhooks`, `reports`, `integrations`. Undeclared keys are dropped before send. Optional events: `upgraded` (with `previous_version`) when the version changes, and `goodbye` when sharing is turned off. Docs and Admin/setup consent copy updated.
- **Invoices: one way to edit, in the new layout** — `/invoices/<id>/edit` of a draft opens its draft page (Edit in the list, on the full page, after Duplicate); a form posted there changes nothing. An issued, sent, overdue, paid or cancelled invoice opens a short page: its frozen header, lines read-only, **Duplicate**, **Export CSV**, **Cancel and reissue** (when the invoice page offers it) and a form for the due date, notes and terms; `?correct=reissue` / `?correct=credit` open those windows on the invoice page. What only the old edit form had moved to the draft page: **Goods** in Other items — a project's goods not on an invoice yet are moved onto the draft with **Add selected** (only goods of the invoice's projects, billable, in its currency; × gives one back to its project), **More actions → Add goods** adds a good of the invoice in its currency, each good saves on change; a line's **Stock item** and **Warehouse** (Inventory module) in its menu, picking one marks it a stock item and takes the item's price when the line is at 0, with what is left in the warehouse; old project costs without a line are linked to the line that bills it (**Link**, the line becomes a cost line keeping its amount and text) or taken off the invoice; an expense shows its description and the name of its expense category. **More actions** on the draft is a menu (the full page, Add goods, Duplicate). The full invoice page has Duplicate and Export CSV. A project's good is now moved onto an invoice, not copied: deleting the draft gives it back to the project; cancelling the invoice gives the project a copy and the cancelled invoice keeps its rows (its PDF does not change); Cancel and reissue moves it to the new draft; it cannot be edited on the project page while on an invoice that is no longer a draft. The draft page makes no stock reservations: stock goes down when the invoice is sent (or paid), as before. Step 1 changing the currency rewrites it on the invoice's own goods. Duplicate opens the copy's draft page; refusing to delete an invoice that is not a draft goes back to its page.

### Removed

- **Invoices: the old edit form, the old create form and Generate from Time** — `invoices/edit.html` and its draft save (with the stock reservations it created), `POST /invoices/create` and `invoices/create.html` (a form posted there goes to step 1 with its client and project), and `/invoices/<id>/generate-from-time` with its hours-layout preview and `generate_from_time.html` (they go to the draft page). Hours are added from step 1 by period and projects and on the draft page; the API's `POST /api/v1/invoices/{id}/generate-from-time` is unchanged.

## [5.23.0] - 2026-12-01
### Added

- **Legal entities: invoice number series and the printed number** — For sellers whose customers expect their own sequence ("invoice 20", not a company-wide number), without gaps or repeats. The legal entity page has an **Invoice numbering** block in place of the number format and counter (what each token puts in the number, with an example): a **default series** (number format, **Printed as**, **Next {SEQ}**, **Restart every year**) and **Series by client** (**Add series** / **Edit series**, each row saying which invoices it takes): a series for a client ("Any legal entity") or, with the `client_entities` module, for one of its legal entities (Bill to). An invoice takes the series of its Bill to, else of its client, else the default series (`resolve_series`); only active series are picked. Each series has its own counter (`billing_entity_number_counters`, per year of the issue date when it restarts every year; `{YYYY}` / `{YY}` are then the issue date's year and `{MM}` is not allowed). The form refuses a format another active series already makes (of this or another legal entity: numbers are unique across invoices), a restart without `{YYYY}` / `{YY}`, and a Next {SEQ} not above the last number given or on a number already taken (**Use N**); formats that can make the same numbers get a warning. **Printed as** is what the client sees: the series' printed format (tokens plus `{NUMBER}`, the whole number; `{SEQ}` prints "20" for `ACME-20`), or set by hand for one invoice on step 1 and the draft. `Invoice.display_number` (printed number, else number) is printed on PDFs, in invoice and reminder emails, the payment receipt, client notifications, the client portal and the pay page; a PDF with the e-invoice inside (ZUGFeRD / Factur-X) prints both ("20 (ACME-20)"). E-invoices, XML, exports, the PDF file name and the API keep `invoice_number`; `to_dict` adds `printed_number` and `number_series_id`; search finds both. The invoice list, payments and time entry badges show "ACME-20 · No. 20". **Repeated printed number for the client** — the same `coalesce(printed_number, invoice_number)` on another invoice (not cancelled) of the same legal entity and client (and Bill to, when both have one; the same year for a yearly series): a warning on the draft; issuing asks **Issue anyway** / **Change number** (Mark as issued, Send; Escape or a click outside closes the question and nothing happens), the API (`send-email`, `send-peppol`, `send-sdi`) answers `409 duplicate_printed_number` (send again with `confirm_duplicate_printed_number=<the printed number>`), a bulk status change skips it and lists it as not issued, and in the interface the paths without a dialog (a payment on a draft, Peppol, SDI) refuse with "issue it with Mark as issued first"; through the API, Peppol and SDI accept the confirmation. A confirmed repeat is written to the invoice's audit trail. Cancel and reissue keeps the printed number and series, with the first free suffix of the original number (`ACME-20-3`, not `-20-2-2`); a reissue whose Bill to takes another series gets that series' number when issued. Migration `224_add_invoice_number_series`.

- **Invoices: costs not logged yet, recurring costs that ask for their amount, receipts in the PDF** — The draft's Project costs block lists **Not logged yet**: costs billed on the project's last three invoices (not cancelled) that have no cost of the same kind in the period (the same recurring cost, else the same category and description), with last time's amount, an amount field and **+** (logs the cost on the period's last day and bills it, once; **Add bill** attaches the supplier's bill), and **Make it recurring** (monthly, from the next period; refused when the project already has such a recurring cost). **+ Log a cost** has **Repeat: every month, ask for the amount**: such a recurring cost (`recurring_project_costs.ask_amount`) makes no cost on its own; a draft of a period it falls in by its frequency, counted from its start (`recurring_project_costs.start_date`), lists it in Not logged yet with the last amount as a hint, also when drafts are made out of order; logging the amount moves its next date forward, never back. A recurring cost that was switched off or ended is not listed. **Attach receipts to the invoice PDF** and **Attach bills to the invoice PDF** (`invoices.attach_receipts`, `attach_bills`): the invoice PDF — downloaded, previewed, emailed to the client, in the client portal and from the API — is followed by the files (a PDF's pages as they are, an image on its own page); Peppol sends XML without them. A file that is missing or cannot be read is named. Before you issue lists costs not logged yet and expenses or costs without a file to attach. An expense or project cost on an issued invoice keeps its amount, currency, date, project and billable flag and cannot be deleted, nor an expense rejected, in the forms, bulk actions and the API (`409`, `expense_invoiced` / `cost_invoiced`); cancelling the invoice frees it. Migration 222.

### Changed

- **Legal entities: the invoice number is assigned when the invoice is issued** — With the Legal entities module on and an entity that numbers by series, a new draft is `DRAFT-<id>` and gets the series' next free number when it leaves draft, on every path that changes the status (Mark as issued, Send, payments, Peppol, SDI, bulk actions, the API), in a `before_flush` hook under a counter lock (`INSERT … ON CONFLICT DO NOTHING`, then `SELECT … FOR UPDATE`; best effort on SQLite). A deleted draft leaves no gap. Step 1 and the draft show "Will be ACME-20 · assigned when issued"; **Set number now** sets a number by hand (its `{SEQ}` is taken when the invoice is issued; a number held by such a draft is skipped and named when another draft is issued) and **Assign from the series when issued** hands it back, one draft at a time or for selected drafts in the list. A draft with a number already (made before series) is issued with it. Sending a draft (email, Peppol, SDI) first issues it and commits its number, then sends; if sending fails the invoice stays issued with its number ("not sent"), and the client never gets a `DRAFT-` number: a draft of one of our legal entities notifies the client when it is issued, not when it is created (with `DRAFT-`, a number set by hand or an older number alike), with its printed number; a draft deleted before that notifies nobody, and a client already notified about the invoice (a draft from before this change) is not notified again. Change an invoice's status through the object, not a bulk `UPDATE`: the hook does not see bulk updates. Without the module, or for an entity with no series, numbers come as before (Settings, or the entity's number format, when the draft is created). If the module is switched off while drafts are `DRAFT-…`, they get the Settings number when issued.
- **Invoice templates print `invoice.display_number`** — Migration 224 replaces `invoice.invoice_number` with `invoice.display_number` in the saved HTML templates (every version), the visual/JSON templates, the Settings template and design, and the email templates (`invoice_templates`), and the built-in templates use it. Without printed numbers it prints exactly the invoice number, so PDFs do not change; once invoices have printed numbers, templates print them. A template that uses the number as a bank payment reference can be set back to `invoice.invoice_number` by hand. The template editor lists `invoice.display_number`, and "number" suggests it.

### Fixed

- **Invoices: default issue date** — `Invoice(issue_date=None)` and inserts that do not set it get today's date (UTC) from one helper, `default_issue_date()`; the column default had been computed once, when the module was imported.

### Security

- **Approval reject authorization (GHSA-7cx3-pj5m-7982 / #990)** — `reject()` for time-entry and invoice approvals now requires the same approver authorization as `approve()`. Invoice approval detail views and `POST /api/v1/invoices/<id>/request-approval` also enforce requester/approver/admin and invoice-access checks.

## [5.22.0] - 2026-11-25
### Added

- **Invoices: new invoice in two steps, step 1** — **New invoice** opens step 1 (`/invoices/new`; `/invoices/create` redirects there with its `project_id` / `client_id`): the client, then **Who bills whom** (From, Currency, Pay to and Bill to from the legal entities modules, with the number and its "taken" check as before), issue and due date, VAT, and under **More** the rest of the old form (client name, email and address on this invoice, VAT exemption code, buyer reference, CIG / CUP, notes, terms). **Period to bill** is Last month (default), This month, Custom or All unbilled; below it the client's projects, each with its unbilled hours in the period, those with hours selected (only the project you came from, when opened from a project), plus time logged on the client without a project. **Show hours as** and **Line description** work as on Generate from Time, with an example line per layout; a client's prepaid plan shows what is left. **Before you create** lists what to look at, without blocking: hours with no rate (with a link to the project's Rates page), the prepaid plan used up or partly used, a running timer, unbilled hours before and after the period, hours on projects not selected, non-billable entries. **Create draft with N lines** makes the draft and its hours lines in one transaction (prepaid hours applied as on Generate from Time) and opens the invoice. The issue date defaults to the period's last day (today for This month and All unbilled); the invoice keeps `period_start` / `period_end` and the projects remember the layout. A draft's step 1 is at `/invoices/<id>/step-1`, filled from the invoice: saving another period, other projects, layout or template lets go of the draft's hours and collects them again (hours lines are rebuilt, lines added by hand and non-billable marks stay); saving header changes only leaves the lines as they are. Before you save lists the draft's lines that are not hours lines (added by hand, hours typed in); Remove marks one to be deleted when step 1 is saved. The amount is the draft's after Save: its hours lines as they are when the hours do not change (or as collected again), plus the other lines, goods, expenses and the invoice discount. Changing only the currency rewrites the rate in the hours lines' descriptions. With a legal entity's number format, `{YYYY}` / `{YY}` / `{MM}` are the month the invoice bills (the period's last month; for All unbilled, the month of the last entry) and `{DD}` the issue day; the number on the page follows the period and the issue date until typed by hand. Time logged on the client without a project is billed at the client's default rate (also in `resolve_entry_rate`), with a link to the client's settings when it has none; users limited to their own or assigned projects do not see or bill it. The page updates its blocks through `POST /invoices/step-1/summary` (nothing written). `build_time_entry_lines` and `layout_examples` accept a `rate_resolver`, so the page prices many entries with the rates loaded once.
- **Invoices: expenses and project costs on step 1 and the draft** — Step 1 lists the period's expenses and project costs of the selected projects under Hours, all ticked, each with its status: an expense waiting for approval (**Approve** in the row for those who may approve), one that was non-billable (listed but not ticked; ticking it bills it without changing its billable flag), a recurring or logged cost. Rejected expenses are not listed; an expense or cost in another currency than the invoice's is billed as it is, with a warning. **Show costs as**: a line per cost, by category, or one line; the summary shows hours, expenses, costs and the total, which is the created draft's. Creating the draft bills the ticked ones in the same transaction as the hours. Step 1 of a draft with another period or other projects lets go of its expenses and costs and collects them again; other ticks or another layout rebuild the cost lines; a header-only change leaves them. The draft page has an **Expenses** block (date, person, category, amount, status, receipt **View** / **Add receipt** / **Replace**, ×, **+ Log an expense** with **Paid by** and **Reimburse**, approved at once when logged by someone who may approve) and a **Project costs** block: cost lines (kind `cost`) with **N costs · show** (date, category, status, supplier's bill, ×), **Regroup costs** (keep or rebuild lines edited by hand) and **+ Log a cost** with **Repeat: every month, same amount** (creates a monthly recurring cost). × on a cost recalculates its line (an empty line is removed); deleting a cost line, the draft, cancelling, **Edit all fields** and `PUT /api/v1/invoices/{id}/items` let go of the costs a line no longer bills; Cancel and reissue moves them to the copy of their line. Generate from Time writes cost lines linked to their cost and takes only costs and expenses of the invoice's client that are on no other invoice. Before you issue lists expenses waiting for approval and items that were non-billable; the total card shows each block with its number of lines. Project costs get `invoice_item_id` and `recurring_cost_id` (set by the recurring cost generator), invoices `costs_layout`; migration 221 links old invoiced costs to the line Generate from Time wrote for them.
- **Invoices: draft page with each line's time entries** — A draft invoice opens on its own page: the header as it prints (From and Pay to, Bill to, number, period, dates, currency, VAT), the hours lines and, under each, the time entries it bills (date, person, task, note, hours, rate, amount). On an entry, **Non-billable** takes it off the invoice and marks it non-billable; **×** takes it off and leaves it unbilled. The line follows: a line not changed by hand takes the hours of its remaining entries and its text is rewritten from them; a hand-edited quantity goes down by the entry's hours and the text stays; a line left without entries is removed, or stays as a line typed in when it was edited. Taking an entry off a draft (×, Non-billable, deleting its line, or leaving it out of the lines in the edit form, `PUT /api/v1/invoices/{id}/items` or a replacing `from-time-entries`) also gives back the client's prepaid hours it used on that draft, and the page says that prepaid hours were freed. **Add to matching lines** leaves out an entry whose prepaid hours are recorded on another invoice and says so. Lines are edited in place (description, quantity, price; line VAT, discount and position in the line menu) and marked as edited as in the edit form. **Line description** with **Apply to lines** and **Regroup hours** rewrite or rebuild the hours lines and ask whether to keep or rebuild lines edited by hand. **+ Add hours line** adds hours without time entries at the project rate (a new line kind, `manual_hours`, kept by Regroup and by the edit form); **Other items** holds fixed fees and goods. An invoice with a period shows **N new entries in this invoice's period** for entries logged after the draft was created, on the projects the user may see; **Add to matching lines** first applies the client's prepaid hours (an entry they fully cover gets no line, a partly covered one is billed for the rest), then puts each into the line of the same group and rate (an edited line keeps its text and shows "+1.5 h tracked"), or a new line. **Before you issue** lists lines at a rate of 0, running timers and new entries of the period. The total card has Lines and Hours billed, Notes and Terms (saved in place), **+ Add discount**, VAT, Amount Due, Preview PDF and Mark as issued. **Edit all fields** opens the full edit form, which returns to the draft; `?view=full` shows the full invoice page (email, Peppol, approval, payments). The actions are `POST` routes under `/invoices/<id>/…` with CSRF, for drafts only and the invoice's owner or an admin; they answer JSON or redirect back.
- **Invoices: how hours become lines** — Generate from Time has **Show hours as** in place of the "one line per time entry" checkbox: one line per entry, by task, by person, by task and person, one line per project, or don't add any hours; each option shows an example line from the selected entries. **Line description** is a template with `{date}`, `{project}`, `{task}`, `{person}` and `{note}` (a default per layout, with Reset); on a line with several entries `{date}` is the line's period, names are comma-separated and each note is on its own line, and an empty placeholder takes its separator along. Inside every layout the entries are also split by hourly rate, so quantity × unit price is the line amount (as EN 16931 requires); lines that differ only by rate end with it (` – 40.00 EUR/h`). Each entry's hours are rounded to 2 places before a line adds them up, so the total is the same in every layout (three 20-minute entries at 100 are 99.00). Descriptions are cut to 500 characters with an ellipsis. The choice is stored on the invoice and on the project, and the project's last layout and template are the default next time: on the page and in `POST /api/v1/invoices/from-time-entries` and `POST /api/v1/invoices/{id}/generate-from-time`, which take optional `hours_layout` and `line_template` (an unknown layout or `none` is a 400). "Don't add any hours" leaves the invoice's hours alone and is never stored as the project's default. Client "Invoice unbilled" uses each project's last layout, else one line per project; recurring invoices keep the global grouping setting; neither changes the project's default. Invoice lines have a `kind` (`time` or `manual`) and remember what was changed by hand: a time line whose description, quantity or price is changed in the edit form or through `PUT /api/v1/invoices/{id}/items` (rows may carry the line's `id`) is marked as edited, and adding hours again on Generate from Time keeps it as it is, with its entries and their prepaid hours. A time line's quantity follows its linked hours (after prepaid hours, not the entries' full duration) unless it was changed by hand. The description in the edit form is a multi-line text area; line breaks and spaces at the ends do not count as an edit. `InvoiceTimeService` gains `add_entries`, `rebuild_lines` (regroup a draft's hours from the same entries and hours, keeping edited and manual lines in place) and `apply_template` (rewrite descriptions without regrouping). Migration `220_add_invoice_hours_layout` adds the columns (also `invoices.period_start` / `period_end`) and marks lines with time links as `time`.
- **MCP admin billing tools** — Admin toolset covers the monthly billing workflow: get/update/delete any user's time entries (delete refuses invoiced), bulk `billable`/`project`/`task`, invoice header update and draft-only cancel, invoice time-entry listing, invoice PDF as base64, project/task/expense/quote/cost CRUD helpers, expense approve/reject, and reports for expenses, budget vs actuals, and missing hours. API: bulk `set_project`/`set_task`, `GET /api/v1/expense-categories`, `GET /api/v1/reports/expenses`, `GET /api/v1/reports/missing-hours`. Writes still require `confirm=true`; no outbound email/Peppol/payments. See [MCP.md](docs/integrations/MCP.md). (#937)
- **MCP server** — Optional Model Context Protocol sidecar (`mcp_server/`) for AI assistants (stdio + Streamable HTTP). Role-scoped tools over `/api/v1`: personal time tracking for every user; admin CRUD/reports including unbilled amounts. Agent-written entries use `source=agent`; `log_time` previews unless `confirm=true`; optional `unconfirmed` reuses time-entry approvals. API: `POST /api/v1/time-entries/preview`, `GET /api/v1/reports/unbilled`, duration-only create (`date` + `duration_seconds`), RFC 9728 `/.well-known/oauth-protected-resource`, limited `POST /oauth/register` for MCP clients. Compose profile `mcp`, nginx `/mcp`. See [MCP.md](docs/integrations/MCP.md). (#929)
- **Legal entities: several sellers on invoices** — For businesses that invoice from more than one legal entity. **Admin → Legal entities** keeps each entity with its details (the "From" block), payment accounts and invoice defaults (number format, VAT category and rate, exemption code and reason, terms, notes). **Add entity** is its own page and is followed by a step to add the first payment account (or skip it). A payment account is one IBAN and currency with its payment details typed as printed, `{IBAN}` filled in; it can be archived, or deleted while no invoice uses it. The invoice form gets a **From / Currency / Pay to** block: From defaults to the client's last entity; Pay to lists the entity's active accounts, and picking one sets the invoice currency (changing the currency picks the only account in it). The entity's defaults are filled in and a number is suggested from its format (`{YYYY}`, `{YY}`, `{MM}` for the billing period – the month before the issue date – plus `{DD}` and `{SEQ}`; the number can be edited). A draft takes the entity's current details each time it is saved; once it leaves draft, the invoice keeps its copy of the seller details and payment text, and the PDF prints them instead of the company from Settings. Invoices without an entity, and the module switched off, work as before. The page is the `billing_entities` module (Admin → Modules), off in the setup presets except Everything.
- **Client legal entities: Bill to** — For clients that pay from several legal entities, or switch entities over time. With the `client_entities` module on (Admin → Modules, in the Everything preset only), the client page has a **Legal entities** card: each entity has its legal name, registration number, VAT number, country, address, an e-mail for invoices and a status; it can be archived, or deleted while no invoice uses it. The invoice create form and drafts get **Bill to**: the client's active entities, or "Client details" as before. It defaults to the Bill to of the client's latest invoice, else the client's only entity. Picking an entity fills Client Name, Email and Address (still editable) and the invoice keeps a copy of the entity (`invoice.buyer_snapshot`, also offered in the PDF template editor); a draft refreshes the copy on save. The built-in PDF layouts print its registration number and VAT under the client name. Clients without entities, and the module switched off, work as before. E-invoice formats still take the buyer's tax details from the client.
- **Invoice templates: HTML next to the layout designer** — **Admin → Invoice templates** (was "Invoice PDF") has two tabs: **HTML templates** and **Visual layout** (the designer, unchanged). An HTML template is one page with its own `<style>`, written in the app (CodeMirror editor, live preview on a recent invoice or a sample, Preview PDF) or uploaded as an `.html` file; it can be downloaded, duplicated and deleted. Jinja runs in a sandbox and WeasyPrint builds the PDF; the PDF can load only the bundled fonts (Montserrat, OFL), the seller's logo and small `data:` images. Saving and uploading check the syntax, unknown variables (with a "did you mean" hint) and that the PDF builds. Templates keep internal versions. A built-in read-only template `simple` can be duplicated. **Settings → Invoice Defaults → Default invoice template** picks what prints (Visual layout by default, so nothing changes until someone picks a template), and with the `billing_entities` module each legal entity can override it and have its own logo (`seller.logo`); **Preview invoice PDF** on the entity prints its latest invoice with the template chosen in the field. An invoice that leaves draft keeps its template and version, and invoices that left draft before this change keep printing with the Visual layout. Deleting a template moves whatever used it to the Visual layout. The page-size picker on the invoice page shows only for the Visual layout. One hook in `InvoicePDFGenerator.generate_pdf` covers export, e-mail, client portal and PEPPOL. Migration `217_invoice_html_templates`; new npm dependency `codemirror@5.65.21`.
- **Timesheet (day and week)** — **Time → Track** now opens a timesheet for logging your own hours the way people fill a weekly timesheet (with the `timesheet` module off, Track opens the dashboard as before; the dashboard timer is unchanged). **Day:** tabs for the days of the week with their totals, each entry with project, client, task and notes; **Track time** saves hours on a day (placed like other hours-only entries) or, with no hours, starts a timer today; **Start** on a row starts a timer with that row's project, task and notes (a running timer stops first); Edit and Delete. **Week:** one row per project and task, a cell per day; the description of a cell is typed in a panel under the grid, a cell with several entries shows one line per entry, and **+ Add another entry** adds one. Cells without a description are marked. A cell is saved when you leave it (no Save button), one request at a time; a refused cell keeps its value and says why; clearing a cell deletes the entry with Undo. The running timer shows as a clock cell, and × removes a row with its week of entries. When **Require description** is on, the grid shows the length and does not save short ones. **+ New task** next to the task picker opens the shared Create Task window. The page is the `timesheet` module (Admin → Modules), on by default and in every setup preset. `place_duration_entry()` takes an optional `exclude_entry_id`, so an edited entry that grows can move within its day.
- **Time entries: overtime notes** — When your own entry takes the day past your daily norm (`standard_hours_per_day`, 8 h by default), you get a gentle note; past 12 hours, a caring nudge to take a break. The entry is always saved. Three texts per level take turns. Shown after dashboard Log Time, manual entry and stopping the timer. `OVERWORK_NOTES=false` turns them off.
- **Invoices: currency in the forms** — The create and edit forms have a Currency select. A new invoice defaults to the currency of the client's latest invoice, else the global currency setting, and follows the project until the user picks one. Drafts can change the currency; sent and paid invoices show it read-only. The choices are the active currencies, the currencies already used on invoices, and the global setting.
- **Time entries: bulk mark billable / non-billable** — **Bulk Actions** on `/time-entries` has **Mark billable** and **Mark non-billable**, with a confirmation that shows how many entries are selected (`POST /time-entries/bulk-billable`, same permissions as Mark Paid/Unpaid). Entries that are already invoiced (paid) or have a running timer are skipped, and the message says how many and why. The web route uses the same service as `POST /api/v1/time-entries/bulk`; `set_billable` there now skips paid entries too, and the API response has `skipped` and `skipped_reasons` (`already_invoiced`, `timer_running`).
- **Projects: Invoices page** — A project has an **Invoices** button next to Milestones (when the `invoices` module is on). It opens `/projects/<id>/invoices`: the same table as the Invoices page, with the invoices of this project only and the same visibility (admins see all, others their own). **New Invoice** there opens the usual create form with the project already selected, so client details and currency fill in as when you pick it by hand; `/invoices/create?project_id=<id>` does the same. Export on that page exports this project only (`/invoices/export/excel?project_id=<id>`), and Delete and bulk actions return to it. `InvoiceService.list_invoices()` takes an optional `project_id`. The dialogs and scripts of the invoice table moved from `invoices/list.html` into `_invoices_list_dialogs.html` and `_invoices_list_scripts.html`, so both pages share them.
- **Invoices: one record of which hours are billed** — A new table `invoice_time_links` links each time entry to the invoice line that bills it (an entry fully covered by prepaid hours is linked to the invoice without a line). The service `app/services/invoice_time_service.py` is the only place that creates and removes links, and every place that decides whether time is billed asks it: the generate-from-time picker, client "Invoice unbilled", recurring invoices, `GET /api/v1/reports/unbilled`, unpaid hours (salesman reports), the "not on a fully paid invoice" filter of the Unpaid hours report, the "billed" filter of the time entries report, the "paid" filter and the CSV/PDF exports of /time-entries, and the "Billed" column of the Excel export. An entry is billed once: it can be on one line of one invoice (plus a link without a line for prepaid hours), enforced by the service and by partial unique indexes. Generate-from-time, the invoice edit form, `POST /api/v1/invoices/from-time-entries`, `POST /api/v1/invoices/{id}/generate-from-time` (also with `replace_existing=false`) and `PUT /api/v1/invoices/{id}/items` accept only the entries the picker offers (billable, finished, not billed, on the invoice's project or client, or already on this invoice): an entry another invoice or line already bills, an entry covered by this invoice's prepaid hours, a non-billable or running entry, an entry marked paid outside an invoice, another client's entry and one entry on two lines are refused (409 in the API) or, when picking entries, left out. Time, costs and goods are added to draft invoices only. An entry on an invoice, draft included, cannot be edited or deleted, by admins either: the edit form, `PUT`/`PATCH`/`DELETE /api/v1/time-entries/{id}` (409 with the invoice number) and bulk actions (skipped as `already_invoiced`) refuse it, and moving a task to another project leaves its invoiced entries where they are. Cancelling an invoice (status change, `DELETE /api/v1/invoices/{id}`, full credit note) releases its links, keeps them as history, clears paid and the invoice number on the entries it marked paid, and releases its project costs, expenses and prepaid hours; a cancelled invoice cannot change status again (payments on it are refused, in the API with 409), and the bulk status change follows the same transitions as the single one (it no longer moves a draft straight to paid). `invoice_items.time_entry_ids` stays as a cache for the PDF, the API and older reports, written from the links. Migration `219_add_invoice_time_links` builds links from existing lines and the prepaid ledger: an entry on lines of several invoices goes to the latest issued invoice (a draft only when no issued invoice has it) and the rest is logged, an entry on several lines of that invoice keeps the first line, links of cancelled invoices are released. Draft lines drop the entries that went to another invoice or line, so the draft can still be saved. It also fixes old cancelled invoices: their entries are no longer paid (unless another invoice now bills them) and their project costs, expenses and prepaid hours are released. The downgrade drops the table and does not undo these fixes.
- **Invoices: Mark as issued, Cancel and reissue, billing badges** — A draft invoice has **Mark as issued** next to Send: the invoice is ready, its lines and amounts are locked, and its time entries are marked billed (`paid` with the invoice number). The confirmation says how many time entries, expenses and project costs that is. An issued, sent or overdue invoice shows what it bills ("22 time entries (47 h tracked, 58.5 h billed), 5 expenses and 3 project costs") and what is still editable (notes, terms, due date). Its **Correct** menu has **Credit note** (as before) and **Cancel and reissue**, which takes over the **Cancel invoice** button for issued, sent and overdue invoices (a draft keeps the button). It is unavailable once the invoice has payments ("This invoice has payments; use a credit note"): with a required reason, the invoice is cancelled and, by default, copied into a new draft with the next number (of its legal entity, if it has one) with the same header, lines, expenses, project costs, extra goods and time entries with the same hours; the draft says "Reissue of <number> (cancelled: <reason>)". **Only cancel** sends the hours, expenses and costs back to Unbilled and prepaid hours back to their plan, with the real numbers in the dialog. The cancelled invoice stays in the list with its number; the reason is kept in the audit trail. `/time-entries` and the time entry form show a badge per entry: **Billed <number>** and **On draft <number>** (links to the invoice), **Non-billable**, **Marked paid** (paid outside an invoice); the list reads them in one query per page. An entry on an invoice shows why it is locked, and its form hides the manual Paid / Invoice number fields, which stay for entries no invoice bills. The invoice list has an **Issued** filter and badge.

### Fixed

- **Onboarding tour tooltip off-screen on short viewports (#998)** — `positionTooltip()` measured with `transform: scale(0)`, so height fell back to 200px and Next/Back could sit below the fold on laptop heights. Measurement now uses the real size, the tooltip scrolls within `max-height: calc(100vh - 20px)`, and Esc opens the skip confirmation.
- **CalDAV: updating an event with a relative href** — `create_or_update_event` raised `UnboundLocalError` (`urljoin`) when the stored event href was relative, because a later redirect branch imported `urljoin` locally and shadowed the module-level import for the whole function. The redirect branch now imports only `urlparse`.
- **Invoices: generate from time with `replace_existing` keeps prepaid hours** — `POST /api/v1/invoices/{id}/generate-from-time` with `replace_existing=true` rebuilt the lines from each entry's full duration. An entry partly covered by prepaid hours then billed its prepaid hours on the line as well, and the line's quantity no longer matched its links. An entry that stays on the invoice now keeps the hours its old line billed, as Generate from Time on the invoice page does.
- **Invoices: an invoice with payments is not cancelled by a status change** — Bulk status change, the status menu and Cancel invoice on the invoice page, and the API (`DELETE /api/v1/invoices/{id}`) refused nothing: they cancelled an invoice that had payments, which left the money with no invoice. `InvoiceService.transition_status` now refuses Cancelled for such an invoice (`amount_paid` above zero or a completed payment, the same check as Correct) with "This invoice has payments. Use Correct → Credit note, or remove the payments first." Bulk status change skips it, cancels the rest and says how many were skipped. A full credit note cancels it as before.
- **Invoices: Cancel and reissue keeps line kinds and edits** — The new draft gets each line's kind (time, manual) and its hand-edit flags (description, quantity, price), and the invoice's hours layout, line template, period and PDF template. Before, every copied line became a manual line with no edits, so Regroup and Apply to lines could rewrite a line edited by hand, and the draft lost its layout, period and PDF template.
- **Invoices: time entries billed on every way out of draft** — `InvoiceService.transition_status` now marks time entries billed (`paid` with the invoice number) whenever an invoice leaves draft, to Issued, Sent, Overdue or Paid, not only on Sent. Peppol and SDI deliveries, a payment that covers the invoice in full (payment form, payment service, payment gateway) and an email on an Issued invoice now go through it too: a successful email, Peppol or SDI delivery moves a draft or issued invoice to Sent (Peppol and SDI left the status unchanged), a failed one leaves it as it was, and a payment covering a draft makes it Paid. Marking paid after an overpayment keeps the amount paid. The payment form no longer reduces stock itself; `transition_status` does it once, when the invoice becomes paid.
- **Invoices: hourly rate per time entry** — Lines built from time entries take the rate of each entry: the person's rate override for the entry's date, then the project override, the project rate and the client's default rate (`RateOverride.resolve_rate` with the entry's user and start date). This applies everywhere hours go into an invoice: Generate from time, `POST /api/v1/invoices/from-time-entries`, `POST /api/v1/invoices/{id}/generate-from-time`, the client's **Invoice unbilled time** (and its estimate), recurring invoices and the QuickBooks export. Before, these paths used the project rate only, and the API paths did not fall back to the client rate. Each line has one rate: when grouped entries have different rates (for example, a rate change in the middle of the month), they go to separate lines. The quantity is rounded to 2 places before it is multiplied by the rate, so 20 minutes at 100 is 0.33 h and 33.00 (it was 33.33 in the PDF). When no rate is found, the hours are still added at 0 with a warning: a flash message in the web UI, `warnings` in the API responses, and a note in the Invoice unbilled time confirmation. `RateOverride.resolve_rate_with_source()` returns the rate and where it came from.
- **Dashboard: today, week and month hours** — Today's progress and the dashboard stats count whole days in the app timezone. They counted entries from midnight to "now" (in the server's timezone, or UTC in `/api/dashboard/stats`), so an entry logged for later today, such as one from Log Time, was missing, and the live stats counted later days of the week and month. Creating, editing or deleting an entry through API v1 now also refreshes the cached dashboard stats.
- **Time entries: hours without a start time** — Dashboard Log Time and manual entry with only Worked Time no longer make up a fixed time (Log Time ended every entry at 12:00; manual entry ended it "now" and ignored the chosen date), so a second entry on the same day no longer fails with "This time overlaps with an existing entry". The entry is placed right after the user's last entry that day, or at 09:00 on an empty day; on a day too long for that it takes the latest earlier free gap (for example before 09:00). `POST /api/entries` accepts `date` + `duration_seconds` for the same. Entries with explicit times are unchanged.
- **API: time entry create** — `POST /api/v1/time-entries` no longer rejects every `task_id` ("task_id can only be set when project_id is provided") when `project_id` is sent. `"project_id": null` with a `client_id` (and the reverse) is accepted again, and `end_time` before `start_time` is now caught by the schema. The cross-field checks moved from field-level hooks, which never saw the other fields under marshmallow 4, to one schema-level check.
- **Invoices: Add Item row** — A line added with "Add Item" on the invoice edit page no longer collapses into a narrow strip. The new row had the 12-column grid classes on its outer element, so the field grid and the per-line tax/discount strip each took one column.
- **Invoices: currency** — Invoice PDFs (default and fallback generators) print the invoice's own `currency_code` instead of the global currency setting. Invoices without a currency still use the setting, as quotes do. `GET /api/v1/invoices` and `GET /api/v1/invoices/{id}` now return `currency_code`.
- **Admin: PDF layout save errors** — Saving the PDF layout with an empty or invalid template JSON raised `UnboundLocalError` instead of showing the flash message, because `pdf_layout()` re-imported the translation function `_` locally and also used `_` as a throwaway name when reading the default template. Both are removed, so the module-level `_` is used throughout.

### Changed

- **Invoices: defaults of the new invoice form** — A taken invoice number is an error on the form instead of a silent `-2`: with the `billing_entities` module, a typed number or the entity's next number that another invoice already has stops the save and shows "Number already taken by <number> · <client> · <date>" with **Use next free** (the first free `{SEQ}` number, else `-2`, `-3`). The form warns as soon as the entity's next number is taken, and the `{SEQ}` counter moves only when the invoice is saved (a typed number of the format past the counter moves it up to that number). Under the number, two hints: the entity's previous invoice and the client's last invoice. The due date keeps the client's payment period: as many days after the issue date as on the client's latest invoice (30 for a new client), with a hint under the field. Terms come from the client's latest invoice, else the entity's default terms, else Settings. Notes start empty (the entity's default notes are no longer filled in). The client's **Invoice unbilled time** uses the same due date and terms and leaves notes empty. With the `client_entities` module, Bill to defaults to the client's latest invoice whatever its project (it was the project's latest invoice first).
- **Project costs: categories from Expense categories** — Project costs and recurring project costs take their category from **Expense categories** (Admin), the same list expenses use, instead of a fixed list that differed between forms. The add, edit and recurring forms offer the active categories; an existing cost keeps its category in the form even after it is deactivated. The category filter on the Costs page, the category breakdown, the invoice line text for a cost and the inline expense categories on the invoice edit form use the list too. `project_costs` and `recurring_project_costs` get `category_id`; the old `category` string stays for one release and is filled on every write. Migration `218_project_cost_expense_categories` links every category string in use, plus travel, materials, services, equipment, software and other, to an expense category by code or name (ignoring case), and creates a missing one with receipts and approval off. API v1 accepts `category_id` or `category` (a code or name; an unknown string is kept as before) and returns `category` (the stored string, as before), `category_id` and `category_name`.

### Documentation

- **Legal entities** — [LEGAL_ENTITIES.md](docs/LEGAL_ENTITIES.md): the `billing_entities` and `client_entities` modules (our legal entities, payment accounts, invoice defaults, Bill to, Who bills whom), invoice numbering by series (tokens, the default series and series by client, when the number is given, a repeated printed number, cancel and reissue) and known limits: e-invoices take the seller from Settings and the buyer's tax details from the client.
- Refreshed invoice create/lifecycle docs for two-step create, draft time links, Issued / Cancel and reissue, hours/costs layout, and legal entities ([INVOICE_FEATURE_README.md](docs/INVOICE_FEATURE_README.md), [GETTING_STARTED.md](docs/GETTING_STARTED.md), [FEATURES_COMPLETE.md](docs/FEATURES_COMPLETE.md)).
- Invoice expenses and project costs guides now prefer step 1 + draft blocks; FAQ uses **Show hours as**.
- REST API: from-time / layout, duration-only and preview create, bulk `set_project`/`set_task`, invoice cancel-with-payments, reports/expense-categories ([REST_API.md](docs/api/REST_API.md)).
- Docs index links MCP, project costs, and invoice expenses; Invoice templates admin path noted in the PDF editor quick start; MCP admin tool note for `invoice_time_links`.

## [5.21.0] - 2026-11-18
### Added

- **FatturaPA / SDI (Italy)** — FatturaPA 1.2 XML export (`FPR12` / `FPA12`), configurable SDI intermediary HTTP adapter, transmission history, notification handling (`RC`/`NS`/`MC`/`NE`/`DT`/`AT`), and `poll_sdi_status` every 15 minutes. API: `GET /api/v1/invoices/{id}/fatturapa`, `POST .../send-sdi`. See [FATTURAPA_SDI.md](docs/admin/configuration/FATTURAPA_SDI.md).
- **Credit notes** — End-to-end credit notes (web UI, PDF, UBL, FatturaPA for Italian workflows) and `/api/v1/credit-notes` CRUD + downloads.
- **Invoice reminders & dunning** — Configurable reminder policies with multi-step offsets, client email templates, optional late fees (fixed or annual %), and `InvoiceReminderSchedule` tracking. Admin → Reminder policies.
- **Invoicing lines** — Per-line tax rates, discounts, and explicit line ordering on invoices.
- **Payment gateways** — Mollie and PayPal checkout flows completed with gateway refunds and receipt handling.
- **Invoice lifecycle webhooks** — `invoice.sent`, `invoice.paid`, `invoice.overdue`, `credit_note.created`, and payment events (`payment.processed`, `payment.failed`, `payment.refunded`) emitted from invoice, checkout, and scheduled jobs.
- **CRM** — Remaining CRM gaps: API coverage, pipeline drag-and-drop, deal forecast, lead-source analytics, communication templates, activity calendar reminders, and module guards.
- **Time tracking** — Autotracker, Focus session, and Belgium compliance/reporting gap closure across web and clients.
- **GDPR erase UI** — Admin users list **Erase (GDPR)** action; Import/Export self-service account erasure.
- **Client parity** — Mobile CRM deal/lead detail/edit/convert and client notes; reports by-project breakdown; desktop CRM edit/convert + German locale catalog; browser extension manual theme preference.
- **Teams bot** — Per-conversation sliding-window rate limit on bot commands (~20/min per conversation).
- **CI** — Duration-balanced 8-shard pytest split for faster PR feedback.

### Changed

- Client (and related) custom field forms load definitions filtered by `entity_type`.
- Migrated additional native `alert()`/`confirm()` call sites (API tokens, report builder, invoices/expenses/projects lists, import/export) to `ttAlert`/`ttConfirm`.
- Support conversion defaults to **key_first** Supporter CTA; tips route via Buy Me a Coffee and `/support` checkout.
- README roadmap marks push notifications, workflows, base forecasting, and FatturaPA/SDI as shipped.
- **Dependencies** — Pip, npm (root + desktop), and Flutter `flutter_local_notifications` bumps (Dependabot #880–#883).

### Fixed

- **Time rounding** — `nearest` rounding now rounds exact halves up (#874).
- **Import** — Accept CSV files saved with a UTF-8 BOM (#877).
- **Backups & uploads** — Full backups include receipt/avatar files under `UPLOAD_FOLDER` (#885); project attachments persist in the uploads volume (#884).
- **Invoicing** — Payment accounting locked; invoice status transitions clarified.
- **Webhooks** — Delivery statistics work when Settings would otherwise autoflush.
- **Mobile CI** — Unblock Android AGP and iOS CocoaPods release builds.
- **Support** — CodeQL/black fixes for support conversion PR CI.
- **Lint** — Format `tests/test_push_notifications_routes.py` so develop `ci-pass` stays green.

### Security

- Clear CodeQL log-injection findings on credit-note code paths.
- Ignore APScheduler Safety advisory with no 3.x remediation path.

### Documentation

- New [FATTURAPA_SDI.md](docs/admin/configuration/FATTURAPA_SDI.md); Peppol/e-invoicing matrix updated in [PEPPOL_EINVOICING.md](docs/admin/configuration/PEPPOL_EINVOICING.md).
- REST API invoice/credit-note/webhook sections; [webhooks.md](docs/features/webhooks.md); [API_TOKEN_SCOPES.md](docs/api/API_TOKEN_SCOPES.md).
- Refreshed invoice reminder/dunning docs, FEATURES_COMPLETE invoicing notes, payment gateway refund notes, docs indexes, and gap roadmap status.

## [5.20.0] - 2026-11-10
### Added

- **Enterprise identity** — OAuth 2.0 API apps (authorization code + PKCE, admin CRUD), SAML 2.0 login, SCIM Users provisioning, and shared Slack/Teams timer bot commands.
- **Bank reconciliation & payroll** — Bank reconciliation workflows plus payroll/labor export APIs and UI.
- **Inventory** — Stock locations, purchase-order email, and stock-levels CSV export.
- **Invoicing** — XRechnung export and PDF QR/barcode elements on invoice/quote layouts.
- **Peppol bridge: Let’s Peppol + inbox** — `PEPPOL_BRIDGE_PROVIDER=letspeppol` for Belgian access-point delivery, plus inbound Peppol inbox poll/ack in the bridge and admin UI.
- **Kanban & custom fields** — Enforce kanban WIP limits; extend custom fields coverage.
- **Clients** — Mobile sync retry backoff and failed-sync screen; desktop failed offline-sync surfacing and broader i18n; browser extension 2FA login, Firefox packaging, and tab URL suggestions.
- **DigitalOcean one-click** — `.do/deploy.template.yaml` (Docker Hub image + Dev Database) and Deploy to DigitalOcean button in the README / Distribution guide.
- **Unraid CA profile** — Root `ca_profile.xml` (`CommunityApplications` + `<Profile>`) required for Community Applications submission.

### Security

- **CodeQL** — Clear open redirect, stack-trace, weak-hashing, and XML-related alerts on develop paths used by auth/OAuth and related utilities.

### Fixed

- **Invoices** — Generating an invoice from many time entries no longer fails on PostgreSQL: `invoice_items.time_entry_ids` is now `TEXT` (was `VARCHAR(500)`).
- **Report export** — CSV and Excel exports from the report form now apply the client, task, billable, source and tags filters.
- **Payments** — Stripe checkout now sends JPY and other zero-decimal currencies (and three-decimal ones such as KWD) in the unit Stripe expects; before, every amount was multiplied by 100, so a JPY invoice was charged 100 times its balance, and the webhook amount was divided by 100 the same way.
- **Peppol** — The UBL invoice now reports payments already recorded on the invoice as `PrepaidAmount` and sets `PayableAmount` to the total minus those payments (BR-CO-16), never below zero, as the Factur-X/ZUGFeRD export already does; before, a partly paid invoice sent or exported as UBL asked the buyer for the full total.
- **CI / Docker** — Restore gunicorn 25.x (eventlet worker) after a major bump broke image boot; isolate setup-wizard fixture state; use push `before` SHA for migration drift; keep mobile on Riverpod 2.x.

### Changed

- **Mobile Android** — Bump Gradle wrapper to 8.14 so Flutter 3.47 release builds satisfy the minimum Gradle version.
- **Dependencies** — Pip, Actions, npm (root + desktop), and Flutter mobile dependency bumps (with Dependabot major ignores for gunicorn and flutter_riverpod).

### Documentation

- **OrcaRouter** — AI Helper docs and Admin settings include a signup link for an OrcaRouter API key (`https://www.orcarouter.ai/ref/ref_984e584cb4cd86485a8c`).
- **Deploy & discovery** — DigitalOcean and Railway deploy guides; Unraid CA + directory listing submission packages; publishing checklist (`docs/deploy/*`, `docs/marketing/*`).
- **Gap roadmap** — Archive stale gap analyses; Phase 6 marked done for the implementation pass.

## [5.19.1] - 2026-11-07
### Added

- **Peppol bridge: getpeppr preset** — `PEPPOL_BRIDGE_PROVIDER=getpeppr` sends the UBL through getpeppr (`GETPEPPR_API_KEY`), with delivery status for the post-send check and an idempotency key so sending the same invoice twice the same day does not deliver a second copy (#840). See [PEPPOL_BRIDGE.md](docs/admin/configuration/PEPPOL_BRIDGE.md).

### Changed

- **CI / develop image** — **CD - Development Build** no longer runs on every merge into `develop`. Publish `:develop` only via **Actions → CD - Development Build → Run workflow**.

### Fixed

- **Admin** — The sidebar links the Quote PDF designer again, next to Invoice PDF; 5.19.0 left only one PDF Templates link, to the invoice designer (#850).
- **Invoices** — Deleting a draft invoice (single or bulk) now gives back the prepaid hours it used; before, fully prepaid time entries stayed non-billable and invoicing the same entries again failed on a unique constraint (#829).
- **Invoices** — A second generate-from-time pass keeps existing invoice lines instead of replacing them (#851).
- **Payments** — Changing a completed payment to refunded, failed or pending through the API now takes it out of the invoice's amount paid; before, the invoice kept the old amount and could stay fully paid (#830).
- **Socket.IO** — Pass the Flask app into the Socket.IO origin check so CORS validation runs with app context (#849).
- **Security / CodeQL** — Make `sanitize_log_value` visible to the log-injection query so findings clear correctly.
- **Release CD** — Stop the no-op `cp` of `docker-compose.nas.yml` when preparing release artifacts.
- **CI** — Migration drift gate ignores constraint/index rename noise and compares against a models-only base checkout more reliably.

### Documentation

- Peppol Bridge / e-invoicing docs and compose examples cover the getpeppr provider preset.
- Release process docs: `:develop` image is manual-only (no per-merge publish).

## [5.19.0] - 2026-11-05
### Added

- **Public demo (`DEMO_MODE`)** — Skip the setup wizard and seed browseable sample data for public demos; README/demo assets aligned with the live demo.
- **App shell UX** — Improved UI look, information architecture, and brand consistency across the app shell.
- **First-run / contributor UX** — Onboarding, empty states, and i18n improvements for new installs and contributors.

### Security

- **SSRF / XSS / mass-assignment / deploy defaults** — Harden outbound URL validation, CORS/Socket.IO, DOM escaping, attachment path jailing, and compose/env credential defaults.
- **Render health checks** — Tolerate transient connection-refused blips during deploys.
- **CodeQL follow-ups** — Clear property-injection, stack-trace, and log-injection findings; run helper images as non-root; Dependabot overrides for `follow-redirects` and `minimatch`.

### Fixed

- **Timer** — Bulk entry can add a slot that starts when another entry ends (adjacent slots).
- **Projects** — Show the new-install empty state when no status filter is set; wrap filter labels/options in gettext.
- **Web** — Restore `#746` reconnect guards; harden entry/invoice paths; restore curated timezones and template script blocks.
- **Migrations** — Make late SQLite upgrades batch-safe.
- **Mobile** — Use named `flutter_local_notifications` APIs after dependency updates.
- **Docker** — Fix local-test compose build context for the root Dockerfile (#818); restore app boot after Dependabot major bumps.
- **CI / develop image** — Broaden CD-Development path filters for image-affecting trees and stop cancelling in-flight publishes so `:develop` reaches GHCR/Docker Hub more reliably.

### Changed

- **CI / releases** — Consolidated PR checks into a single path-aware `ci.yml` with a required `ci-pass` aggregator; Dependabot + nightly dependency audit; automated Prepare/Finalize release workflows (`rc/v*` → tag → publish) and `scripts/bump_version.py` as the version source of truth.
- **Dependencies** — Large pip, GitHub Actions, npm (root + desktop), and Flutter mobile dependency bumps.

### Documentation

- First-five-minutes checklist after Docker quick start; demo credentials beside the live demo link; refreshed dashboard screenshot; community/discovery funnel tweaks.
- Release and version docs aligned with Prepare/Finalize + `bump_version.py` (superseding manual GitHub Releases / `version-manager.sh` as the primary path).

## [5.18.5] - 2026-10-30

### Security

- **Audit logs / 2FA secret (#801)** — Stop writing `two_factor_secret` (and other secret fields such as Settings API keys/client secrets and client portal credentials) into audit log `old_value`/`new_value`. Existing leaked values are scrubbed by migration `200_scrub_sensitive_audit_log_values`. TOTP remains reversible via optional Fernet encryption at rest, not hashing.

### Added

- **Multi-assignee tasks** — Tasks (and recurring task templates) support multiple equal assignees via `task_assignees` / `recurring_task_assignees`. Create/edit/bulk-assign UI, filters, permissions, kanban, API (`assignee_ids`, legacy `assignee_id`), and workflows updated; existing `assigned_to` values are migrated.
### Fixed

- **Exchange rates** — When exchangerate.host returns no rate (it now requires an access key), try a keyless exchangerate.host-compatible ECB endpoint (AllRatesToday) for the same date before the latest-only fallback.
- **Invoices** — Deleting a draft invoice (single or bulk) now makes its project costs and expenses billable again; before, they stayed marked as invoiced and never appeared on a later invoice.
- **Payments** — Recording a completed payment through the API (and the desktop app) no longer counts it twice in the invoice's amount paid; before, a 1.00 payment showed 2.00 paid and an invoice could read as fully paid early.

### Fixed

- **Saved filter params / CodeQL** — Use a `Map` when applying saved filter query parameters so dynamic object writes cannot overwrite built-in properties (remote property injection).

### Documentation

- **Version** — Bumped `setup.py` to **5.18.5**; `VERSION` and desktop/browser-extension/mobile client versions aligned.

## [5.18.4] - 2026-10-28

### Fixed

- **CSP PDF preview (#797)** — Allow `blob:` iframes via `frame-src 'self' blob:` so PDF template previews are not blocked by Content-Security-Policy.
- **Saved filter params** — Prevent prototype pollution when applying saved filter query parameters.

### Changed

- **Dependencies** — Bump black and OpenTelemetry; desktop Electron and related npm packages; Pillow; follow-redirects.

### Documentation

- **Email configuration** — Added a Groundmail SMTP example to the common email providers in `docs/admin/configuration/EMAIL_CONFIGURATION.md`.
- **Version** — Bumped `setup.py` to **5.18.4**; `VERSION` and desktop/browser-extension/mobile client versions aligned.

## [5.18.3] - 2026-10-22

### Fixed

- **Manual entry project picker with one client (#789)** — When the org has exactly one client, the client field stays pre-filled and readonly (#467 / #753), but the project picker no longer stays disabled. The #728 client→project unlock assumed a real `<select>`; a hidden auto-client now counts as already chosen.

### Documentation

- **Version** — Bumped `setup.py` to **5.18.3**; `VERSION` and desktop/browser-extension/mobile client versions aligned.

## [5.18.2] - 2026-10-13

### Security

- **CodeQL / XSS / redirects** — Clear CodeQL findings; harden DOM sinks and PDF templates; block open redirects via referrer/`next`; centralize `safe_redirect`; keep 5xx API errors generic; rebuild OIDC discovery URLs from validated issuer components.
- **Desktop (Dependabot #222)** — Override transitive `sprintf-js` with a vendored build that caps numeric precision (GHSA-hp3w-g68c-fv3c / CVE-2026-97058) until upstream publishes a fixed release.
- **CSP** — Add nonces to remaining inline scripts.

### Fixed

- **Timer review / idle response** — Import `db` in timer review and idle-response handlers.
- **Docker** — Refresh base packages and upgrade pip/setuptools.
- **Models** — Strip UTF-8 BOMs from timesheet/time-off model modules.

### Changed

- **CI** — Add CodeQL workflow to resume code scanning.

### Documentation

- **Version** — Bumped `setup.py` to **5.18.2**; `VERSION` and desktop/browser-extension/mobile client versions aligned.

## [5.18.1] - 2026-10-11

### Fixed

- **Idle detection (#722, #779, #781)** — Server-authoritative "Still working?" prompts with first-answer-wins tokens and idle-credit math. Client heartbeats only count real activity; stop side effects restored for idle responses. Mobile follows the same protocol; Android idle notification is actionable.
- **Server stability** — A single eventlet worker no longer wedges on database waits; Postgres timeouts are tighter under eventlet.
- **Edit Timer (#777)** — Confirm Changes summary renders as HTML in the edit dialog.
- **Gusto (#778)** — Requests now send `X-Gusto-API-Version` (default `2026-06-15`, overridable with `api_version` in the integration config) instead of falling back to the minimum API version set on the Gusto app.

### Changed

- **CI/CD** — Release build runs only for `v*.*.*` tags on main.
- **README** — Adds a Deploy to Railyard button (#774).
- **Dependencies** — Werkzeug 3.1.9; desktop axios 1.20.0, undici 6.29.0, and related transitive bumps.

### Documentation

- **Version** — Bumped `setup.py` to **5.18.1**; `VERSION` and desktop/browser-extension/mobile client versions aligned.

## [5.18.0] - 2026-10-04

### Added

- **Observability** — Echo `X-Request-ID` on responses and in JSON logs; expose scheduler and outbound-HTTP Prometheus metrics; protect scrapes with `METRICS_TOKEN`; capture critical failures via optional Sentry hooks.
- **PDF footer watermark** — Exported PDFs show a small TimeTracker footer; hidden when a supporter license key is activated.
- **CI security gates** — Bandit (high-severity), pip-audit, and migration-drift checks; full-suite coverage floor raised from 35% to 40%.
- **Instance audit report** — `docs/reports/INSTANCE_AUDIT_2026-10-04.md` records the 2026-10-04 running-instance crawl findings and remediations.

### Changed

- **Ops / production defaults** — Prefer `/_ready` for readiness, serialize startup migrations, recycle Gunicorn workers, require Postgres credentials, and default to secure cookies with optional metrics auth.
- **README** — Restructured for conversion (pitch, badges, demo, one-command NAS quick start); in-app star prompts on About and sidebar. Version highlights deferred to this changelog.
- **Dependencies** — `pyjwt` 2.15.0; desktop Electron 41.10.6.

### Fixed

- **Security** — Close open-redirect and webhook/Peppol SSRF holes; roll back failed DB sessions in global error handlers; require timeouts on integration HTTP calls.
- **Data integrity** — Concurrency-safe invoice sequences; single active timer enforced honestly; TimeEntry commits kept in the service layer; background jobs start only on an elected scheduler leader.
- **Instance audit 500s** — Clear broken template endpoints, missing pages, and Jinja/API bugs found in the 2026-10-04 crawl; harden CSRF/login and nginx header overlap; add regression coverage.
- **Android Chromium Flatpickr freeze (#771)** — Disable Flatpickr mobile mode, harden date-input selectors, and batch MutationObserver work so pages stay usable.

### Documentation

- **Version** — Bumped `setup.py` to **5.18.0**; `VERSION` and desktop/browser-extension/mobile client versions aligned.

## [5.17.2] - 2026-09-25

### Fixed

- **Idle dashboard 429 Too Many Requests (#767)** — Global `RATELIMIT_DEFAULT` was too strict (`50 per hour` per IP) for background timer polling. Default is now `5000 per day;1000 per hour`, keyed per logged-in user (IP for anonymous). Polling endpoints (`/timer/status`, `/api/timer/status`, `/api/timer/heartbeat`, `/api/notifications`, `/service-worker.js`, `/offline`) are exempt. JSON `Accept` / API requests get a JSON 429 body; floating timer bar and idle pollers back off on 429 and skip while the tab is hidden.
- **OpenTelemetry export respects telemetry opt-in** — OTLP export to the baked-in shared Grafana Cloud tenant now requires the telemetry opt-in (`ENABLE_TELEMETRY` / admin toggle). Operator-owned backends configured via explicit `OTEL_EXPORTER_OTLP_ENDPOINT` + `OTEL_EXPORTER_OTLP_TOKEN` still export without the opt-in. Metric attributes are normalized (status class, environment) and `http.server.duration` histogram buckets are tightened.

### Documentation

- **Version** — Bumped `setup.py` to **5.17.2**; `VERSION` and desktop/browser-extension/mobile client versions aligned.

## [5.17.1] - 2026-09-23

### Fixed

- **Health probes rate-limited** — `/_health`, `/_ready`, `/api/health`, and `/api/v1/health` are now exempt from the default rate limit. Render probes `/_health` every 5s from a single IP, which exceeded the default limit, returned 429, and caused the instance to be marked unhealthy and restarted (surfacing as 502s).

### Documentation

- **Version** — Bumped `setup.py` to **5.17.1**; `VERSION` and desktop/browser-extension/mobile client versions aligned.

## [5.17.0] - 2026-09-23

### Added

- **Factur-X / ZUGFeRD compliance (Discussion #433)** — Structured company and client addresses (street, postcode, city, country), IBAN/BIC, default and per-invoice VAT category (S/Z/E/AE/K/G/O) with AT/DE Kleinunternehmer and reverse-charge presets (migration **196**). Invoice PDFs embed Liberation TrueType fonts for PDF/A font compliance. Single-pass Factur-X embed + PDF/A-3b (catalog `/AF`, pdfaExtension XMP, OutputIntent). CII XML fixes for EN 16931 (element order, currencyID only on TaxTotalAmount, correct VAT exemptions, Peppol endpoint as URIID, payment means, prepaid amounts). Pre-export validation blocks missing seller/buyer country or AE without buyer VAT ID.
- **Idle unanswered action (#722)** — Admin setting `idle_unanswered_action` (`review` default, or `auto_stop`) controls what happens when the "Still working?" grace window expires unanswered. Auto-stop credits last activity plus the idle timeout across the server sweep, web, browser extension, desktop, and mobile clients.
- **Phase 4 (gap roadmap)** — GDPR user erasure (`UserGdprService`, `POST /api/v1/users/me/erase`, admin `POST /admin/users/<id>/erase`, `POST /api/erase-account`); API v1 list/get for weekly goals, recurring tasks, and project templates; estimates vs actuals report (HTML + JSON); two-step timesheet period approval when multi-level policy is enabled; experimental XRechnung XML helper; Mollie payment provider skeleton; admin module quick presets (Solo focus); custom field definitions `entity_type` for client/project/task/time entry (migration **197**).
- **Phase 5 enterprise foundations** — Design docs under `docs/design/` (OAuth 2.0 API apps, SAML/SCIM, multi-tenant, Zapier/Make webhooks, Teams bot parity). Scaffolding: OAuth application models (migration **198**), optional SCIM `GET /scim/v2/Users` stub (`SCIM_ENABLED`), `POST /api/v1/ai/summarize-entries`, Teams bot command stub.

### Changed

- **Security / hygiene** — Legacy integration webhook CSRF-exempt; default `RATELIMIT_DEFAULT`; rate limits on version check/dismiss; hot-path silent `except`/`pass` replaced with logged handling; Ruff S110 enabled; admin API tokens/backups and API v1 audit-logs extracted from god files.
- **UI consistency** — Bootstrap leftover class cleanup; shared `ttConfirm`/`ttAlert` dialogs; empty states on major list pages; expanded command palette; client versions aligned to **5.17.0**.
- **Dead code** — Removed unregistered `timer_refactored.py`, `invoices_refactored.py`, `projects_refactored_example.py`, `offers.py`.

### Documentation

- **Factur-X / ZUGFeRD** — [PEPPOL_EINVOICING.md](docs/admin/configuration/PEPPOL_EINVOICING.md) updated for structured addresses, VAT categories, embedded fonts, single-pass PDF/A-3, and migration **196**.
- **Gap roadmap** — `docs/GAP_ROADMAP.md` tracks Phases 0–5 remediation status.
- **Version** — Bumped `setup.py` to **5.17.0** (single source of truth for the application version).

## [5.16.0] - 2026-09-18

### Added

- **Client–team messaging** — New `ClientMessage` model, message service, and UI for bidirectional in-portal messaging between the internal team and client contacts; threads visible from both the client view and the client portal (migration **194**).
- **Email thread sync (Gmail & Outlook)** — `GmailConnector` and `OutlookEmailConnector` pull email threads from Gmail API and Microsoft Graph and link them to CRM clients, leads, and deals; `EmailSyncService` handles OAuth token refresh and incremental sync; dedicated setup wizards for both providers.
- **Payroll sync (Gusto & ADP)** — `GustoConnector` and `AdpConnector` aggregate time entries into payroll batches and push them to Gusto's Partner API and ADP Workforce Now; `PayrollSyncService` builds period-scoped batches and `PayrollSyncLog` tracks sync history (migration **194**).
- **DATEV accounting export** — `DatevConnector` generates EXTF Buchungsstapel CSV for direct import into DATEV; `datev_export.py` utility handles the format spec.
- **Sage Business Cloud integration** — `SageConnector` syncs invoices, contacts, and payments with Sage Business Cloud Accounting via OAuth2.
- **Integration setup wizards** — Guided step-by-step wizards for ADP, DATEV, Gmail, Gusto, Outlook Email, and Sage make credential configuration consistent with existing integrations.
- **Visual workflow builder** — Drag-and-drop canvas (`visual_builder.html`) for constructing automation workflows without editing JSON; accessible alongside the existing form editor.
- **Portal custom domain resolution** — `portal_domain.py` utility resolves white-label client portal hosts to the correct `Client` record, enabling custom-domain client portals when `portal_allowed_custom_domains` is enabled.
- **Client Portal REST API** — `api_v1_client_portal.py` blueprint exposes authenticated REST endpoints for portal sessions and client data access.

### Documentation

- **Version** — Bumped `setup.py` to **5.16.0** (single source of truth for the application version).

## [5.15.0] - 2026-09-16

### Added

- **Timer start-time override (#760)** — Start a new timer at a custom time, or adjust the start while already running; the timer page and API both support the override.
- **Pomodoro / Focus sessions** — Pomodoro sessions are now wired into the timer API and UI so focus blocks are tracked and surfaced alongside regular time entries.
- **Expense lifecycle on mobile & desktop** — Full expense CRUD (submit, approve, reject, reimburse) now available in the Flutter mobile and Electron desktop clients.
- **Payroll export templates** — Admins can configure reusable payroll export templates (admin panel + geofence management pages); exports are rendered via the template engine.
- **QuickBooks & Xero sync depth** — Extended accounting sync covers additional entity types, mapping, and error-route handling for both integrations.
- **ActivityWatch rules, inbox & sync errors** — Rules engine and merge filters for ActivityWatch events; a dedicated review inbox and sync-error route surface unmatched entries.
- **Gamification — badges, leaderboards & award hooks** — Badge definitions, leaderboard calculations, and award-hook endpoints exposed via the API for team engagement features.
- **Calendar drag-and-drop** — Events on the calendar view can be moved and resized by dragging, updating the underlying time entry in real time.
- **Recurring project cost engine** — Projects can have recurring costs that are calculated and posted automatically on a configured schedule.
- **Public shareable report links** — Reports can be shared via a public, tokenized URL without requiring the recipient to log in.
- **Geofencing policies** — Attendance module gains location-based clock-in policies; admin UI added for geofence management.
- **Gap-feature models & dashboard surface** — New database models and migrations for the product-gap backlog; key features registered and surfaced on the main dashboard.
- **Mobile API extensions** — Flutter client extended with expense, report, and geofencing API calls.
- **New API endpoints** — Focus sessions, recurring project costs, and shared report endpoints added to the REST API.

### Fixed

- **Inventory PO lines & edit form (#759)** — Correct stock IDs on PO lines and restore the broken edit form.
- **Migrations PostgreSQL boolean defaults** — Migration server defaults now use `true`/`false` literals instead of `1`/`0` for PostgreSQL compatibility.
- **Dashboard Open Timer link** — Use the correct `timer_page` endpoint for the "Open timer" link so it no longer 404s.

### Changed

- **Dependencies** — Bumped `weasyprint` (pip group).

### Documentation

- **Version** — Bumped `setup.py` to **5.15.0** (single source of truth for the application version).

## [5.14.1] - 2026-09-09

### Fixed

- **Docker base images (expired Bullseye security repo)** — Upgrade `node:18-slim` → `node:20-slim` (satisfies sharp’s Node engine) and `python:3.11-slim-bullseye` → `python:3.11-slim-bookworm` so `apt-get update` no longer fails on fresh CI builds after Debian 11’s bullseye-security InRelease expired.

### Documentation

- **Version** — Bumped `setup.py` to **5.14.1** (single source of truth for the application version).

## [5.14.0] - 2026-09-09

### Added

- **OrcaRouter AI provider** — Added `orcarouter` as a named AI provider option (OpenAI-compatible endpoint, standard Bearer-token auth). Admins can select it in System Settings → AI Helper or set `AI_PROVIDER=orcarouter` with `AI_BASE_URL=https://api.orcarouter.ai`.

### Documentation

- **Version** — Bumped `setup.py` to **5.14.0** (single source of truth for the application version).

## [5.13.5] - 2026-09-08

### Fixed

- **Timezone `local_date` crash on plain dates** — Dashboard crashed when `Task.due_date` (a calendar date) was piped through `|local_date`, which assumed a datetime and read `.tzinfo`. Skip timezone conversion for date-only values, matching `format_user_datetime`.
- **Idle auto-stop on paused timers (#752)** — Paused timers stop heartbeating, so the idle sweep treated them as idle: “Still working?” push, needs-review flag, then optional auto-stop. Guard the idle query on `paused_at IS NULL` so intentionally paused timers are skipped.
- **Manual entry single-client lock (#753)** — The manual time-entry form passed `force_selectable=True` to the client select, which bypassed the single-client readonly lock. Dropping the flag restores the pre-filled lock when the org has exactly one client.

### Changed

- **Client versions** — Synced Electron (`desktop/package.json`), Flutter (`mobile/pubspec.yaml`), and Chromium extension (`browser-extension/manifest.json` / `package.json`) to **5.13.5** with the webapp (`setup.py`).

### Documentation

- **Version** — Bumped `setup.py` to **5.13.5** (single source of truth for the application version).

## [5.13.4] - 2026-09-04

### Fixed

- **Alembic multiple heads** — Parallel migrations `183_add_device_token_push_subscription` and `183_add_idle_needs_review` both branched from `182_add_project_last_used_at`, so `flask db upgrade` failed with multiple heads. No-op merge migration `184_merge_183_heads` rejoins them into a single head.

### Changed

- **Client versions** — Synced Electron (`desktop/package.json`), Flutter (`mobile/pubspec.yaml`), and Chromium extension (`browser-extension/manifest.json` / `package.json`) to **5.13.4** with the webapp (`setup.py`).

### Documentation

- **Version** — Bumped `setup.py` to **5.13.4** (single source of truth for the application version).

## [5.13.3] - 2026-09-02

### Added

- **Tracked hours on tasks (#745)** — Task list replaces the redundant Actions column with Tracked hours; task detail surfaces totals; CSV export includes Tracked Hours via a bulk aggregate.
- **Idle needs-review flow** — When a running timer's idle grace expires while no TimeTracker window can answer (tab closed, machine asleep), the time entry is now flagged **needs review** instead of silently lost. A review banner in the web app, a push notification via the service worker, and scheduled-task detection surface these entries so they can be confirmed or corrected; the behavior is configurable in Admin → Settings. The desktop app and browser extension report the same situation, and the v1 API exposes flag/resolve endpoints. Includes migration `183_add_idle_needs_review`.

### Changed

- **Client versions** — Synced Electron (`desktop/package.json`), Flutter (`mobile/pubspec.yaml`), and Chromium extension (`browser-extension/manifest.json` / `package.json`) to **5.13.3** with the webapp (`setup.py`).

### Fixed

- **Idle timeout / Still working? across clients (#722)** — Extension heartbeats no longer defeat the server safety net when `chrome.idle` is unreliable; backgrounded mobile gets FCM wake-up; the idle scheduler is hardened so forgotten timers cannot run for hours.
- **"Service temporarily unavailable" after leaving the dashboard open (#746)** — When the backend went down (or a background tab resumed with stale sockets) while a page stayed open, the service worker answered `/api/*` with a plain-text `Offline` body, so `.json()` parsing threw `SyntaxError`; the chat widget re-polled every 30 seconds forever; and identical error toasts stacked up and evicted the ones carrying Retry/Refresh. Synthetic offline responses are now JSON, remaining background polls (chat, activity feed, kanban) back off after failure and pause in hidden tabs, error toasts dedupe with theme-aware actions, a resume health sweep clears leftover connectivity toasts, and the offline indicator bar is removed as soon as connectivity is restored.
- **Onboarding tour could not be dismissed** — The tour could auto-start twice, stacking a second overlay above its own skip-confirmation dialog, and `!important` z-indexes plus step-transition timers re-raised the tooltip over the "Are you sure you want to skip the tour?" prompt. A double-init guard, non-forced layering, and a pending-skip guard keep the confirmation readable and the tour dismissible.
- **Datetime fields ignore the chosen time format** — Native `datetime-local` inputs (the "Forgot to end your workday?" workday modals, workday history corrections, contact/deal/lead activity forms) render in the browser locale — e.g. 12h AM/PM on en-US — no matter what time format the user or system settings chose. They are now initialized as Flatpickr datetime pickers that display in the user's preferred date + time format (24h by default) while still submitting the same wire format; min/max bounds move to the picker. A regression test enforces that every `datetime-local` input stays prefs-aware. The recurring-tasks "last run" cell and the admin version-update published timestamp also now honor the preference instead of the browser locale.

### Documentation

- **Version** — Bumped `setup.py` to **5.13.3** (single source of truth for the application version).

## [5.13.2] - 2026-08-27

### Added

- **Linear setup wizard** — Guided API-key wizard for Linear so integration setup matches the other providers; the connector registry is re-exported from the integrations package init.

### Changed

- **Mobile start timer flow** — Client, project, and task selection in the start timer sheet now use one consistent searchable picker; picking a client filters the project list to that client and picking a project filters tasks accordingly. Projects can also be picked directly without choosing a client first, which then auto-fills the client. Typing an unknown name offers inline "Create …" for clients, projects, and tasks via the existing v1 endpoints. The projects screen is sorted by most recently used (`last_used_at`) so recent work can be restarted with one tap.
- **Client versions** — Synced Electron (`desktop/package.json`), Flutter (`mobile/pubspec.yaml`), and Chromium extension (`browser-extension/manifest.json` / `package.json`) to **5.13.2** with the webapp (`setup.py`).

### Fixed

- **Web manual entry cascade & inline create (#728)** — Manual time logging and the dashboard start-timer modal now follow the mobile start-timer flow: pick a client first (the project picker unlocks only then), then one of that client's projects, then a task of that project. The client field stays a real searchable dropdown even when only one client exists, so another client can be picked or created inline; a newly created client is selected automatically. Inline project creation attaches automatically to the selected client — the client dropdown is replaced by a read-only display with an editable hourly rate pre-filled from the client default — instead of asking for a client again. Inline task creation creates the task immediately from the combobox "Create …" row (no confirmation modal) for the preselected project.
- **Searchable combobox dark mode & typing (#728)** — Combobox dropdowns build their DOM in JS with utility classes Tailwind purged from the stylesheet, leaving white-on-white rows in dark mode; the dropdown now uses always-emitted component classes (`tt-searchable-*`) with proper dark hover/selected states. Focusing a combobox selects its text so typing replaces the committed label instead of appending to it. Source-controlled assets (`searchable-select.js`, `inline-create.js`, `dist/output.css`) are served with mtime-based version queries via a new `static_url()` helper so edits bust the browser cache without a release bump.
- **Mobile start timer crash** — Two `FloatingActionButton`s with the default Hero tag coexisted in the home screen's `IndexedStack`, turning the screen red whenever a route was pushed on top (e.g. the start timer sheet); the Entries tab FAB now has a unique `heroTag`.
- **Mobile inline creation selection** — The v1 create endpoints wrap the payload (`{"message": …, "<entity>": {…}}`); unwrapping it ensures a newly created client/project/task is selected immediately in the start timer sheet.
- **Mobile stop/pause flicker** — Background timer polling no longer toggles `isLoading`, which disabled the Stop and Pause buttons for the duration of each 5-second sync; the flag is now reserved for user-initiated actions.
- **Android release signing** — CI signs release APKs with a stable keystore so updates install over previous builds.

### Documentation

- **Version** — Bumped `setup.py` to **5.13.2** (single source of truth for the application version).

## [5.13.1] - 2026-08-26

### Changed

- **Projects sorted by last used (#738)** — Timers and manual entries stamp `last_used_at` on projects so pickers and API lists surface recent work ahead of alphabetical order (migration **182**).
- **Client versions** — Synced Electron (`desktop/package.json`), Flutter (`mobile/pubspec.yaml`), and Chromium extension (`browser-extension/manifest.json` / `package.json`) to **5.13.1** with the webapp (`setup.py`).
- **Chrome extension release zip** — GitHub Releases now attach a ready-to-install Chromium extension zip alongside desktop and mobile artifacts.

### Fixed

- **Idle timeout duration & prompts (#722)** — Auto-stop credits `last_active + idle_timeout` instead of recording 0 minutes; web and extension surface “Still working?” notifications, and mobile polls `idle_notified` while backgrounded.
- **Searchable picker blur & Create project (#728)** — Comboboxes reset to the committed selection on blur so typed-but-unselected text cannot look like a form change; Create project stays hidden until a client is chosen; no auto-selected project; Create labels are translated.
- **Extension Create project guard** — Re-applied the client-required guard on the project picker after the last-used sort change so create-without-client stays blocked.

### Documentation

- **Version** — Bumped `setup.py` to **5.13.1** (single source of truth for the application version).

## [5.13.0] - 2026-08-23

### Added

- **Dashboard daily progress widget** — Compact strip showing today's tracked hours vs target with a quick-start timer button directly on the dashboard.
- **Dashboard quick-log & tasks due today** — One-click time log form and a "Tasks due today" widget surface the most time-sensitive work without leaving the home screen.
- **Backend dashboard alerts & productivity breakdown** — Server-side alert rules for overdue timers, approaching daily targets, and idle sessions; new productivity breakdown API for the dashboard.
- **Timer long-run warning** — Active timers exceeding a configurable threshold display an in-page warning and show workday progress against the daily goal.

### Changed

- **Dashboard & list UX polish** — Consolidated dashboard alert banners, list-view sort/filter controls, and empty-state illustrations unified across all entity lists.
- **Navigation declutter** — Sidebar collapsed-mode tooltips and mobile "More" drawer reorganised; key destinations (Reports, CRM, Finance) promoted to top-level slots.
- **Recurring tasks list** — Added status filter chips, column-level toggles (pause/resume/run now), and an inline "Run now" action without leaving the list.
- **Floating timer bar & idle-stop** — Redesigned compact bar with project/task labels, elapsed counter, and a smoother idle-boundary stop flow.
- **Client versions** — Synced Electron (`desktop/package.json`), Flutter (`mobile/pubspec.yaml`), and Chromium extension (`browser-extension/manifest.json` / `package.json`) to **5.13.0** with the webapp (`setup.py`).

### Fixed

- **Productivity heatmap** — Corrected heatmap data aggregation and resolved `empty_state` template render error.
- **Invoice tax rate & currency** — Tax rate and currency now resolve correctly from the linked project and client settings when generating an invoice.
- **Swallowed errors (#736)** — Previously silent exceptions now log at the appropriate level; actionable failures surface feedback toasts to the user.
- **Timer heartbeats (#736)** — Heartbeat pings stay alive through network interruptions and the timer stops cleanly at the idle boundary.
- **Client portal admin template** — Added the missing customisation admin template that caused a 500 on the portal settings page.
- **Recurring tasks CRUD** — Completed create/edit/delete flow and restored sidebar navigation link for recurring tasks.

### Documentation

- **Version** — Bumped `setup.py` to **5.13.0** (single source of truth for the application version).

## [5.12.0] - 2026-08-20

### Added

- **Task dependencies** — Model blockers between tasks so work cannot start out of order; dependency arrows appear on the Gantt chart (migration **179**).
- **Project milestones** — Named due-date checkpoints with task grouping and a timeline on the project page (migration **180**).
- **Billable utilization report** — Report and dashboard widget for billable vs total hours by user or project.
- **Expense approval queue** — Dedicated manager review flow with reject, bulk-approve, and a pending badge in the UI.
- **Quote digital signatures** — Clients can sign and accept quotes in the portal; the captured signature embeds on the quote PDF (migration **181**).
- **Resource scheduling** — Weekly swimlane view of planned tasks and capacity per person to spot over-allocation early.
- **Project health dashboard** — Aggregate budget burn, task completion, milestones, and overdue work into one status view (and API).

### Fixed

- **Dashboard Start Timer modal (#734)** — Restored click handlers after the picker refactor so the dashboard button, FAB, and shortcut callers open the modal again.
- **Approvals PostgreSQL enum case** — Recreate the `approvalstatus` type with lowercase labels so `/approvals` no longer 500s when querying `status='pending'`.

### Changed

- **Client versions** — Synced Electron (`desktop/package.json`), Flutter (`mobile/pubspec.yaml`), and Chromium extension (`browser-extension/manifest.json` / `package.json`) to **5.12.0** with the webapp (`setup.py`).

### Documentation

- **Version** — Bumped `setup.py` to **5.12.0** (single source of truth for the application version).

## [5.11.5] - 2026-08-15

### Added

- **API client-only timer start (#728)** — `POST /api/v1/timer/start` accepts `client_id` without `project_id` (parity with the web timer), rejects `task_id` on client-only starts, and documents the request body in OpenAPI / REST docs.
- **Native client-only timers (#728)** — Extension, mobile, and desktop can start timers against a client without a project; cascading client→project pickers and corrected running-timer labels for client-only sessions.
- **Global time rounding policy (#725)** — Admin Settings can set interval, method, and minimum billable duration for the whole installation, with an **Enforce for all users** toggle that locks personal overrides so everyone tracks time the same way.

### Changed

- **Searchable timer pickers on remaining pages (#728)** — Timer page, bulk entry, and kiosk timer forms use the shared searchable client/project/task combobox stack; scripts load from `base.html` / kiosk base so pages need not re-include them.
- When enforcement is off, unset per-user method and minimum now inherit the admin defaults (interval already did).
- **Client versions** — Synced Electron (`desktop/package.json`), Flutter (`mobile/pubspec.yaml`), and Chromium extension (`browser-extension/manifest.json` / `package.json`) to **5.11.5** with the webapp (`setup.py`).

### Fixed

- **Inline create CSRF header mismatch (#728)** — Client and project inline creates send `X-CSRFToken` (same as task create and the rest of the app).
- **Searchable combobox a11y (#728)** — Combobox inputs expose `aria-autocomplete`, stable option ids, `aria-activedescendant`, and `aria-selected` while navigating the list.
- **Boundary rounding skipped on duration overrides (#725)** — Paths that pass `duration_seconds` (model init, manual-entry service/repo, CSV/Toggl/Harvest imports) now adjust start/end via `round_entry_boundaries` when the method is `boundary`, instead of leaving raw timestamps with a separately stored duration.
- **Email absolute links / APP_BASE_URL admin setting (#730 follow-up)** — Notification emails build links via `safe_external_url_for` and prefer pre-built URL context vars; admins can set the public app base URL in Settings so background email buttons stay absolute.
- **Kiosk stop left duration NULL** — Stopping a timer from the kiosk now goes through `TimeTrackingService.stop_timer`, so `duration_seconds` is computed and rounded like every other stop path (entries no longer vanish from reports and invoices).
- **Quote approval emails raised ImportError** — Implemented `send_quote_approval_request_notification`, `send_quote_approved_notification`, and `send_quote_approval_rejected_notification` so request/approve/reject no longer 500 after a successful commit.
- **Client portal quote accept/reject emails never sent** — Switched the broken `send_email(to=..., template=...)` calls to `send_template_email`, so admins are notified when a client accepts or rejects a quote.
- **Client notification email buttons were relative** — Outbound client portal emails now absolutize `link_url` with `APP_BASE_URL`; overdue invoice checks also create client portal notifications.
- **Dead Jinja blocks (analytics/kanban/tasks)** — Added `extra_head` to `base.html` and renamed `head_extra` overrides so i18n bootstrap and cache-control meta tags actually render; un-nested mis-placed `extra_css` blocks.
- **Desktop React manual entry posted invalid payload** — New time entry dialog now sends `start_time`/`end_time` (API schema) instead of `duration_minutes`/`date`.
- **Extension ignored server idle_notified** — Status poll now enters the same “Still working?” grace window when the server has already marked the timer idle.
- **Android Timer crash under R8 (#731)** — Keep Gson TypeToken signatures for `flutter_local_notifications` in release builds, disable R8 full mode, and make idle notification show/cancel non-fatal so a plugin failure cannot blank the Timer screen.

### Documentation

- **Version** — Bumped `setup.py` to **5.11.5** (single source of truth for the application version).
- **Time rounding** — Documented admin global policy and **Enforce for all users** in `docs/TIME_ROUNDING_PREFERENCES.md`.

## [5.11.4] - 2026-08-13

### Added

- **Boundary rounding & minimum billable duration (#725)** — Users can round start down / end up to interval boundaries, and set a per-user minimum billable duration. When a user has not customized their interval, the admin `Settings.rounding_minutes` fallback applies.
- **Searchable client/project combobox with inline create (#728)** — Timer and edit forms use a filterable combobox with Create rows; shared modals create clients and projects without leaving the page. Client-only entries no longer force-select the first project.
- **Server-side idle heartbeats (#722)** — Timers track `last_heartbeat_at`; a scheduled job auto-stops forgotten timers when clients go offline. “Still working?” prompts are wired across web, extension, mobile, and desktop, including Socket.IO broadcast beyond web push.

### Fixed

- **Per-user rounding gaps (#725)** — Pomodoro, manual-entry service overrides, CSV/Toggl/Harvest imports, and ActivityWatch no longer store raw `duration_seconds` and skip rounding.
- **Attendance Approve button dropped on submit (#709)** — Disabling the clicked Approve/Reject button during loading no longer strips its `name` from the form, so the decision reaches the server.
- **Chrome extension task/project picker races (#700)** — Stale task loads are discarded with a generation counter; tasks and paginated projects are deduped by id.
- **Idle-tab 503 toasts (#703)** — Dashboard and notification polls are quieted and skipped while the document is hidden so resume no longer sticks on unavailable toasts.
- **Client detail API joinedload (#716)** — `GET /api/v1/clients/<id>` no longer eager-loads the dynamic `Client.projects` relationship (regression coverage added).

### Changed

- **Client versions** — Synced Electron (`desktop/package.json`) and Flutter (`mobile/pubspec.yaml`) to **5.11.4** with the webapp (`setup.py`).

### Documentation

- **Version** — Bumped `setup.py` to **5.11.4** (single source of truth for the application version).
- **Time rounding** — Documented boundary method, minimum billable duration, and admin interval fallback in `docs/TIME_ROUNDING_PREFERENCES.md`.

## [5.11.3] - 2026-08-11

### Fixed

- **Manual-entry rounding uses deprecated query API (#725)** — Replaced `User.query.get` with `db.session.get` when resolving the target user for duration rounding on the manual entry form, silencing the SQLAlchemy 2.x deprecation warning and aligning with the recommended session API.

### Changed

- **Client versions** — Synced Electron (`desktop/package.json`) and Flutter (`mobile/pubspec.yaml`) to **5.11.3** with the webapp (`setup.py`).

### Tests

- Added integration tests for the start-timer 409 conflict payload (#700), transient `calculate_duration` rounding (#725), and explicit manual-entry duration rounding to catch double-apply and override-ignored regressions.

### Documentation

- **Version** — Bumped `setup.py` to **5.11.3** (single source of truth for the application version).

## [5.11.2] - 2026-08-09

### Fixed

- **Attendance correction Approve silently rejected (#709)** — Review forms treated a missing `action` field as Reject, so incomplete POSTs (e.g. pressing Enter in the comment box without a successful submit button) rejected corrections and left history unchanged. Approve/Reject now use distinct button names, a missing decision returns an error instead of rejecting, and applying an approval checks the DB commit and rolls back on failure so history times update reliably.
- **Chrome extension task picker empty for custom Kanban statuses (#700)** — The extension and `status=open` / `status=active` API aliases used a fixed allowlist of statuses, so tasks in custom columns (e.g. `blocked`) never appeared. Open now means “not `done` or `cancelled`” (aligned with `Task.is_active`). The extension requests `status=open`, shows non-todo status next to the task name, reloads tasks when the project filter changes the selection, and still surfaces load errors visibly.
- **Chrome extension task picker missing on-hold tasks (#700)** — Tasks with status `on_hold` are active (`Task.is_active`) and appear in the web UI, but the extension (and the `status=open` / `status=active` API aliases) only included `todo`, `in_progress`, and `review`. On-hold tasks are now included, and the extension surfaces a visible error when the task list fails to load (e.g. missing `read:tasks` scope) instead of showing an empty dropdown.
- **Idle “Still working?” prompt never stopped the timer** — After the idle timeout prompt, dismissing or ignoring it left timers running indefinitely. Web and the browser extension now enforce a 5-minute grace window and auto-stop; the v1 timer API exposes `idle_timeout_minutes` and accepts `stop_time` for accurate stop timestamps.

### Changed

- **Client versions** — Synced Electron (`desktop/package.json`) and Flutter (`mobile/pubspec.yaml`) to **5.11.2** with the webapp (`setup.py`).

### Documentation

- **Version** — Bumped `setup.py` to **5.11.2** (single source of truth for the application version).

## [5.11.1] - 2026-08-06

### Changed

- **Client versions** — Synced Electron (`desktop/package.json`) and Flutter (`mobile/pubspec.yaml`) to **5.11.1** with the webapp (`setup.py`).

### Documentation

- **Version** — Bumped `setup.py` to **5.11.1** (single source of truth for the application version).

## [5.11.0] - 2026-08-06

### Added

- **Auto-deduct break on clock-out** — Admins can opt in to automatically inserting a meal break when a workday exceeds a configurable threshold and insufficient break time was logged, reducing manual corrections for regulated break rules. Enabled via Admin → Settings (new `AUTO_BREAK_DURATION_MINUTES` / `AUTO_BREAK_THRESHOLD_MINUTES` settings; migration `173_add_auto_break_settings`).
- **Smart auto-break fill** — When a partial manual break already exists, only the remaining deficit minutes are inserted on clock-out. Auto-inserted breaks are flagged with `is_auto_break` so they can be distinguished from manual entries.
- **Mobile timer notification (#714)** — Android keeps a foreground-service notification and iOS shows a local notification with project/task name and elapsed time while a timer is running, so users notice forgotten timers.

### Fixed

- **Time correction causes exception (#709)** — Fixed Flask-SocketIO room handlers that called nonexistent `socketio.join_room` / `socketio.leave_room` (use module-level `join_room` / `leave_room` instead). Attendance correction requests now appear on `/workday/history` (requester's own list), on `/approvals` for admins and requesters, and under a new sidebar link **Attendance Corrections**. The "Correct period" form now pre-fills and parses times in the user's timezone.
- **Overnight totals clipped (#706 follow-up)** — Sessions crossing midnight no longer inflate "At work today". Totals are clipped to the requested day, and auto-closed shifts show a dashboard prompt so users can confirm or correct their leave time before starting a new day.
- **Chrome extension task picker empty (#700)** — The popup requested tasks with `status=active`, which is not a valid task status, so existing tasks never appeared in the dropdown. The extension now loads open tasks (`todo`, `in_progress`, `review`) without that filter, and `GET /api/v1/tasks` accepts `status=active` / `open` aliases plus comma-separated status values for older extension builds.
- **Client projects joinedload error (#716)** — `GET /api/v1/clients/<id>` raised `InvalidRequestError` because `joinedload` cannot be applied to a `lazy='dynamic'` relationship.
- **OpenAPI spec missing Tasks and Clients endpoints** — The `/api/openapi.json` document was missing all paths for the Tasks and Clients groups despite the endpoints being fully functional. Added 5 Tasks paths (`/tasks`, `/tasks/{task_id}`) and 14 Clients paths (`/clients`, `/clients/{client_id}`, `/clients/{client_id}/contacts`, `/contacts/{contact_id}`, `/clients/{client_id}/notes`, `/client-notes/{note_id}`, `/clients/{client_id}/invoice-unbilled`). Fixed `Task.priority` schema type from `integer` to `string` enum; expanded `Client` schema from 4 to 16 properties; added `Contact` and `ClientNote` schemas.

### Documentation

- **Version** — Bumped `setup.py` to **5.11.0** (single source of truth for the application version).

## [5.10.1] - 2026-07-25

### Added

- **Forgot overnight clock-out (#706)** — If a workday stays open past midnight, the dashboard and Timer page prompt for the actual leave time so yesterday can be corrected before starting a new day. Smart notifications also warn when an overnight session is still open. `POST /workday/end` and `POST /api/v1/workday/end` accept optional `end_time`.

### Fixed

- **Chrome extension connect did nothing (#700)** — `browser-extension/lib/api.js` was never shipped because root `.gitignore` ignored `lib/`. Connect/Options/background module imports failed silently. The client is now tracked, and Options connect handlers surface unexpected errors.
- **Time entry typing and edit date format (#704 follow-ups)** — Typing `1234` into a time field now becomes `12:34` (not `12:04`). Edit/bulk/calendar date inputs use the user's preferred date format (e.g. DD.MM.YYYY), and edit-page timestamps use `|user_datetime`.
- **Dashboard “At work today” double-count** — Live workday updater no longer adds full session elapsed on top of server hours that already include the active period.

### Changed

- **Client versions** — Synced Electron (`desktop/package.json`) and Flutter (`mobile/pubspec.yaml`) to **5.10.1** with the webapp (`setup.py`).

### Documentation

- **Version** — Documented release **5.10.1** to match `setup.py` (single source of truth for the application version).

## [5.10.0] - 2026-07-23

### Added

- **Admin book time for others (#701)** — Admins can create manual and bulk time entries (and API v1 creates) on behalf of another active user.
- **Chromium timer extension (#700)** — New `browser-extension/` Manifest V3 package connects to `/api/v1` (same tokens as desktop/mobile), starts/stops timers from the toolbar, shows elapsed time on a red badge/icon, and supports quick-create project/task. Load unpacked from the folder; see `browser-extension/README.md`.
- **Self-hosted frontend assets** — All 17 third-party browser libraries (Font Awesome, Chart.js, flatpickr, Socket.IO, Toast UI Editor, Pickr, Konva, SortableJS, FullCalendar, frappe-gantt, anime.js, cmdk, and the Inter webfont) are now vendored into `app/static/vendor/` from npm instead of being fetched from cdnjs, jsDelivr, uicdn.toast.com and fonts.bunny.net at runtime. The app renders fully with no outbound network access, which makes air-gapped installs work and stops leaking every user's IP address to three CDNs.
- **JavaScript build pipeline** — New esbuild-based build (`scripts/build-js.mjs`) minifies and bundles the previously unbundled scripts into content-hashed files resolved through a new `asset_url()` Jinja helper (`app/utils/assets.py`). The dashboard drops from **32 JS requests / ~550 KB to 12 requests / ~284 KB**.
- **First-run module presets** — The setup wizard asks what you will use TimeTracker for and switches off modules you are unlikely to need. Previously every one of the 41 modules was enabled by default, presenting 80+ navigation destinations on a fresh install. The "Just me" preset enables 12 modules; "A team or agency" 28; "Compliance" 35; "Show me everything" keeps the old behaviour. Existing installs are unaffected, and Admin → Modules still controls everything afterwards.
- **Strict CSP (report-only)** — A nonce-based Content-Security-Policy is now emitted as `Content-Security-Policy-Report-Only` alongside the enforced policy, so violations are observable before `'unsafe-inline'` is dropped. All 196 inline `<script>` blocks carry a per-request nonce.
- **End-to-end, CSP and accessibility CI** — New Playwright suite (`tests/e2e/`) runs against the real Docker image, asserting zero CSP violations, that the app renders with every external host blocked, an axe-core accessibility baseline, and a JavaScript page-weight budget. CI previously had eight jobs and none of them opened a browser.
- **Regression guards** — `tests/test_no_external_assets.py` fails the build if a CDN reference, remote font `@import`, duplicate Font Awesome load, or un-nonced inline script reappears. `scripts/check_translation_coverage.py` and `scripts/check_silent_excepts.py` add ratchets that may improve but never regress.

### Fixed

- **Desktop and browser lost connection after idle (#702, #703)** — Closing the desktop app with X (tray hide) or leaving a browser tab idle could leave a sticky "connection lost" / "Service temporarily unavailable" state. Session and health probes now recover on success, re-check when the UI becomes visible again, and health checks no longer toast via the service worker's synthetic 503.
- **24h time format preference ignored (#704)** — Native time inputs followed the browser locale (AM/PM). Flatpickr now respects the user's time format preference, and client-side displays use `formatUserTime` / `formatUserDateTime`.
- **Sidebar expand clipped when collapsed (#699)** — Hide the Commands shortcut in the collapsed rail so the expand control stays visible; clarified the onboarding tip (including Ctrl/Cmd+B).
- **Sidebar expand, theme icons, and Ctrl+K** — Collapse control stays reachable when the rail is narrow; theme switcher shows the current mode icon; command palette loads after its markup so Ctrl+K registers.
- **Socket.IO / Flask session crash** — Bumped Flask-SocketIO for Flask 3.1 compatibility; supporter-key verify logging no longer leaks codes; budget alert jobs push a real app context.
- **Multi-key keyboard shortcuts never worked** — `g d`, `g p`, `g t`, `g r` and `g i` were registered but could never fire: the live handler only ever matched a single key combo, and the sequence-buffering logic existed solely in two script files that no template loaded. Added sequence handling to `keyboard-shortcuts-advanced.js`.
- **Font Awesome loaded twice** — Both the CSS build (6.4.0) and the conflicting SVG-with-JS build (6.4.2) were loaded on every page, roughly doubling the icon payload. Four templates loaded *only* the JS build via a `<script>` tag pointing at a stylesheet, which is a no-op.
- **Command palette broke without internet** — `command-palette.js` imported its scoring helper from jsDelivr at runtime, so Ctrl+K silently failed in offline and air-gapped deployments.
- **Contacts navigation was a dead end** — The CRM menu showed "Contacts (via Clients)" as unclickable grey text. It now links to Clients, with a tooltip explaining that contacts are scoped per client.
- **Silenced dashboard errors** — Donation-metric failures on the dashboard were swallowed entirely, so a genuine database fault appeared only as a slow page. Now logged.
- **Inter webfont fetched from a third party** — `input.css` `@import`-ed the font from `fonts.bunny.net` on every page load. Now self-hosted, shipping only the four latin weights actually declared (8 files instead of the package's 126).
- **Tailwind's `hidden` had no effect on icons** — Font Awesome's `.fa-solid { display: inline-block }` and Tailwind's `.hidden { display: none }` have identical specificity, and Font Awesome was loaded last, so it won. Every element combining `hidden` with an `fa-*` class stayed permanently visible — 27 of them, including the theme switcher, which rendered its light, dark *and* system icons at once. Font Awesome now loads before the compiled Tailwind CSS in all eight templates that load both, and a regression test enforces the order.
- **Rich-text editor failed to load** — Toast UI Editor threw `Cannot read properties of undefined (reading 'PluginKey')` on all ten screens that use it. The npm package's UMD build declares the eight `prosemirror-*` packages as webpack *externals* and `require()`s them at runtime, so they were undefined in the browser; the CDN file it replaced was the "all" build with those dependencies bundled in, which npm does not publish. A genuinely self-contained bundle is now produced from the package's ESM entry by `scripts/build-js.mjs`.
- **CSP Report-Only was inert and drowned the console** — It had no `report-uri`, so browsers had nowhere to send violations ("will not block and cannot report violations"), and because `script-src-attr` was undeclared it fell back to `script-src`, making all ~547 inline event handlers violate on every page load. The policy now declares `script-src-attr 'unsafe-inline'` so it reports only what nonces actually fix, and posts violations to a new rate-limited `/csp-report` endpoint.

### Changed

- **nginx** — `Connection` on the `/socket.io/` proxy is now set conditionally via a `map` instead of being hardcoded to `upgrade`, which is the documented pattern for mixing WebSocket and HTTP long-polling. (This was investigated as the cause of `/socket.io/` handshakes returning HTTP 400; an A/B test returned 200 with both the old and new header, so that report remains open.) Added `gzip` for text assets, which matters now that vendored libraries are served exactly as their packages ship them (the Toast UI bundle compresses 580 KB → 209 KB).
- **`base.html` split into partials** — Reduced from 2,614 to ~1,267 lines by extracting `partials/_head.html`, `_sidebar.html` and `_topbar.html`, and relocating 309 lines of inline CSS into `app/static/src/input.css`.
- **Removed ~4,800 lines of dead frontend code** — Ten static assets and one duplicate macro library that no template referenced: `commands.js`, `global-fab.js`, `keyboard-shortcuts.js`, `keyboard-shortcuts-enhanced.js`, `quick-actions.js`, `reports-enhanced.js`, `kiosk-mode.css`, `ui-enhancements.css`, `css/brand-colors.css`, `css/rtl-support.css`, `templates/_components.html`, plus eight unused `pdf_editor/*.mjs` re-export stubs.
- **CSP no longer allowlists any third party** — Removed six CDN origins plus stale `code.jquery.com` and `cdn.datatables.net` entries, and added `object-src 'none'`, `base-uri 'self'` and `form-action 'self'`.
- **Client versions** — Synced Electron (`desktop/package.json`) and Flutter (`mobile/pubspec.yaml`) to **5.10.0** with the webapp (`setup.py`).

### Documentation

- **Version** — Documented release **5.10.0** to match `setup.py` (single source of truth for the application version).

## [5.9.4] - 2026-07-23

### Added

- **Desktop app catch-up** — Timer pause/resume (incl. tray), Reports summary view, workday/attendance controls matching mobile, Kanban board, CRM (leads/deals/contacts/notes), and finance depth (payments, mileage, quotes, recurring invoices, credit notes). See [DESKTOP_WEBAPP_GAP.md](docs/mobile-desktop-apps/DESKTOP_WEBAPP_GAP.md).
- **Mobile app catch-up** — Calendar, Kanban, CRM hub, clients, issues, mileage, per diem, Belgium report, and deeper project/task flows aligned with the webapp.
- **Issues API (v1)** — Exposed issues endpoints on the REST API for mobile and desktop clients.

### Changed

- **Desktop docs** — Auth docs now describe username/password login and the React+Vite renderer.
- **Client versions** — Synced Electron (`desktop/package.json`) and Flutter (`mobile/pubspec.yaml`) to **5.9.4** with the webapp (`setup.py`).

### Documentation

- **Version** — Documented release **5.9.4** to match `setup.py` (single source of truth for the application version).

## [5.9.3] - 2026-07-16

### Added

- **Kanban WIP limits** — Per-column work-in-progress limits on Kanban boards.
- **Task checklists** — Per-task checklists and subtasks on the Kanban board.
- **Kanban board templates** — Save and reuse board layouts as templates.
- **Comment @mentions** — Teammates are notified when mentioned in task comments.
- **Docker Hub automation** — Release workflow (`cd-release.yml`) now auto-publishes the repository description from `docker/hub-README.md` (with current version injected). Development builds (`cd-development.yml`) also push the `develop` tag to Docker Hub when credentials are configured.

### Changed

- **Docker Hub publish resilience** — Release and development workflows only push to Docker Hub when `DOCKERHUB_USERNAME` and token/password secrets are set; GHCR-only builds no longer fail on missing Docker Hub credentials.

### Fixed

- **Client portal sessions** — Native client portal users stay in the portal UI after login instead of being redirected to the main app ([#677](https://github.com/DRYTRIX/TimeTracker/issues/677)).
- **Calendar holiday overlays** — Holiday overlays now appear correctly in day and week views.
- **Workday history dates** — Fixed date formatting on the workday history page.

### Documentation

- **Version** — Documented release **5.9.3** to match `setup.py` (single source of truth for the application version).

## [5.9.2] - 2026-07-13

### Added

- **Distribution hub** — [DISTRIBUTION.md](docs/admin/deployment/DISTRIBUTION.md) consolidates install paths for Docker, NAS, PaaS (Render, Railway, Fly.io, Coolify), Unraid, and Portainer.
- **Portainer app templates** — One-click stack in Portainer via `templates/portainer/templates.json`.
- **Unraid Community Applications** — App templates for the TimeTracker app and PostgreSQL database.
- **PaaS deploy configs** — `fly.toml` and `railway.toml` for Fly.io and Railway one-click deploys.
- **Docker Hub README** — `docker/hub-README.md` for the Docker Hub repository page.

### Changed

- **Docker Hub namespace** — Images now publish to `drytrix/timetracker` (replacing `driesp/timetracker`). CI release workflow, deploy scripts, and docs updated accordingly.

### Documentation

- **Version** — Documented release **5.9.2** to match `setup.py` (single source of truth for the application version).

## [5.9.1] - 2026-07-13

### Fixed

- **Calendar holiday and time-off overlays** — Restored holiday overlays on `/calendar` via a dedicated `/api/calendar/data` feed (avoids route collision with `/api/calendar/events`). Fixed local date keying, merged overlay handling, and FullCalendar overlay end dates.
- **Dashboard working-time limit banner** — Banner now appears only when justifications are pending.
- **Attendance compliance** — Stopped eager loading of dynamic attendance relationships that caused regressions in `list_days`.
- **Template globals** — Fixed `Settings` shadowing in Jinja template globals.

### Documentation

- **NAS deployment** — Added `docker-compose.nas.yml` and [NAS_DEPLOYMENT.md](docs/admin/deployment/NAS_DEPLOYMENT.md) for QNAP, Synology, and Portainer installs without cloning the repo.
- **Calendar API** — Documented `/api/calendar/data` endpoint in calendar feature docs.
- **Version** — Documented release **5.9.1** to match `setup.py` (single source of truth for the application version).

## [5.9.0] - 2026-07-06

### Added

- **Belgium 2027 attendance compliance** — Optional attendance compliance module with Belgium preset (daily/weekly hours, break and rest rules, 10-year retention). Employees clock in/out and track breaks via workday flows; corrections require admin approval; workforce CSV export and mobile API support inspector-ready records. See [BELGIUM_2027.md](docs/compliance/BELGIUM_2027.md).
- **Missed workday reminders** — Smart notification and optional email when an employee has not pressed **Start Workday** on an expected work day (Mon–Fri, excluding holidays and approved time off). User settings under **Settings → Notifications**; migration `165_add_missed_clock_in_notifications`. See [SMART_NOTIFICATIONS.md](docs/features/SMART_NOTIFICATIONS.md) and [WORKDAY_SESSIONS.md](docs/features/WORKDAY_SESSIONS.md).
- **Attendance correction for missing workdays** — Employees can request admin-approved retroactive work periods from `/workday/history` when they forgot to clock in on a past day.
- **Time-off request PDF** — Printable leave/vacation form with employee details, approval metadata, and signature lines. Download from the Workforce dashboard (`/workforce/time-off/<id>/pdf`) or `GET /api/v1/time-off/requests/<id>/pdf`.
- **Calendar holidays and time-off overlay** — Company holidays and the user's time-off (approved and pending) appear on the main calendar and timer calendar views with filter toggles.
- **Mobile workday controls** — Shared **Workday** card on Home and Timer screens with error feedback via SnackBar.
- **Slack attendance commands** — Workspace-level `/in`, `/brb`, `/back`, `/out` slash commands for clock-in/out and breaks in a dedicated Slack channel, with in-channel confirmations and email/Slack-ID user linking. Admin setup under **Integrations → Workspace integrations**; migration `166_add_slack_user_id`. See [SLACK_ATTENDANCE.md](docs/integrations/SLACK_ATTENDANCE.md).

### Fixed

- **Client portal login and logout (#677)** — External clients with portal credentials can sign in at `/login` as well as `/client-portal/login`; wrong passwords no longer fall through to self-registration. Portal logout (native and user-based sessions) redirects to `/client-portal/login`. Portal usernames are matched case-insensitively. See [CLIENT_PORTAL.md](docs/CLIENT_PORTAL.md).

### Documentation

- **Version** — Documented release **5.9.0** to match `setup.py` (single source of truth for the application version).

## [5.8.6] - 2026-06-28

### Added

- **Portal-only users** — Internal user accounts can be restricted to the client portal via a new **Portal only** option (`users.portal_only`). Such users are redirected away from the main app UI to `/client-portal` after login. The admin user form clarifies that enabling Client Portal alone does not restrict main app access. See [CLIENT_PORTAL.md](docs/CLIENT_PORTAL.md).
- **Deleted username blocklist** — Deleting a user now reserves the username in a new `deleted_usernames` table, preventing the account from being recreated through self-registration, OIDC, or LDAP provisioning. Admin-created accounts are exempt. See [USER_DELETION.md](docs/features/USER_DELETION.md).

### Fixed

- **Peppol (Peppyrus)** — Authenticate API requests with the `X-Api-Key` header instead of `Authorization: Bearer`, matching the Peppyrus API. See [PEPPOL_BRIDGE.md](docs/admin/configuration/PEPPOL_BRIDGE.md).
- **Client portal access** — Portal access is now denied when the user or the assigned client is inactive, and native client login clears stale main-app session keys to avoid session/preference conflicts.
- **Client portal payments** — The payment-success page now confirms based on the gateway capture or invoice payment status, showing a "processing" message when payment is not yet fully settled.
- **Client portal documents** — Attachment downloads require an explicit `type=client|project` parameter to avoid ID collisions between the client and project attachment tables.
- **Client portal actions** — Approvals, rejections, and project comments fall back to an auto-created portal contact when a client has none, and the notification mark-as-read flow now redirects with a flash message.
- **Client portal currency** — Dashboard and report summaries display the invoice currency instead of assuming a fixed code.
- **Admin user roles** — Editing a user now replaces the full role set with the selected role, preventing stale roles from lingering.

### Documentation

- **Version** — Documented release **5.8.6** to match `setup.py` (single source of truth for the application version).

## [5.8.5] - 2026-06-25

### Fixed

- **Invoice time entries and expenses (#662)** — Clearer UX separates logged hours (Invoice Items) from expense-module records (Expenses section). Generate-from-time shows diagnostic hints when no entries are available, excludes entries already on the invoice, and aligns billed-entry detection across client invoices. Optional **one line per time entry** preserves individual descriptions; admin setting controls default grouping.

- **Manual time entry task dropdown** — Fixed a JavaScript initialization error on `/timer/manual` that prevented the task list from loading when a project was selected ([#675](https://github.com/DRYTRIX/TimeTracker/issues/675)).

### Documentation

- **Version** — Documented release **5.8.5** to match `setup.py` (single source of truth for the application version).

## [5.8.4] - 2026-06-19

### Fixed

- **Workflow template migration** — Migration 161 no longer queries `users.is_admin` (a model property, not a database column), fixing PostgreSQL deploy failures when seeding starter workflow templates.

### Documentation

- **Version** — Documented release **5.8.4** to match `setup.py` (single source of truth for the application version).

## [5.8.3] - 2026-06-19

### Added

- **Peppol bridge** — Self-hosted Peppol adapter with setup wizard and provider presets; see [PEPPOL_BRIDGE.md](docs/admin/configuration/PEPPOL_BRIDGE.md).
- **Accounting integrations** — Sync configuration and integration metadata for accounting exports.
- **Payments** — Provider registry and unified checkout flow.
- **Workflows** — Template library and event bridge for automation.
- **Invoices** — Service helpers for API detail, line items, and PDF generation.
- **Analytics** — Profitability dashboard and utilization forecast.
- **Reports** — Invoice data source for scheduled reports.
- **CalDAV** — All-day event handling and sync-loop prevention.
- **Desktop app** — Minimize-to-tray, keyboard shortcuts, and richer views.
- **Mobile app** — Invoice detail screen and expanded finance APIs.

### Documentation

- **Version** — Documented release **5.8.3** to match `setup.py` (single source of truth for the application version).

## [5.8.2] - 2026-06-15

### Fixed

- **Invoice expenses** — Expense records from the Expenses module now link to the invoice Expenses section instead of being misrouted into invoice items or lost on save. Generate-from-time no longer wipes existing line items when only expenses are selected; the Add Expense flow focuses the expenses picker; edit-time expense sync is hardened (#662).

### Documentation

- **Version** — Documented release **5.8.2** to match `setup.py` (single source of truth for the application version).

## [5.8.1] - 2026-06-10

### Fixed

- **Quote email** — Sending a quote by email no longer shows a false error after delivery; the send route now matches the util’s `(success, message)` return tuple instead of unpacking three values (#652).

### Documentation

- **Version** — Documented release **5.8.1** to match `setup.py` (single source of truth for the application version).

## [5.8.0] - 2026-06-07

### Added

- **Configurable quote numbering** — Admin settings now mirror invoice numbering: prefix, number pattern, and start number. Quotes use the shared document numbering engine instead of a hardcoded `QUO-YYYYMMDD-NNN` format (migration **159**).

### Fixed

- **Quote email** — Sending a quote by email no longer fails with “recipient required” when submitted from the web form; empty recipient falls back to the client email, and validation errors redirect with a flash instead of raw JSON (#652).
- **Invoice from time entries** — Creating an invoice from time entries no longer fails with a missing `invoice_id` on line items, and totals are recomputed from persisted line items instead of staying at zero.
- **Payment delete** — Deleting a payment now correctly updates invoice payment status (flush delete before recomputing totals; unpaid invoices no longer read as fully paid).
- **Audit listeners** — SQLAlchemy flush listeners register once per process, preventing duplicate audit callbacks and CPU hangs when many Flask apps are created in one process (e.g. parallel pytest).

### Changed

- **Invoice send email** — Form POST handling aligned with quote send-email (consistent form/JSON read path).

### Documentation

- **Client reply template** — Refreshed `docs/CLIENT_EMAIL_WORKDAY_FEATURES.md` for workday sessions and working time limits rollout.
- **Version** — Documented release **5.8.0** to match `setup.py` (single source of truth for the application version).

## [5.7.0] - 2026-05-25

### Added

- **Workday sessions** — Employees can **Start Workday** / **End Workday** on the dashboard and timer page without a project or client. Hours at work are tracked separately from project time entries so totals are never double-counted (`WorkdaySession`, `WorkdaySessionService`, migration `158`).
- **Working time limits** — Configurable daily and weekly hour caps (admin settings and per-user overrides). Soft enforcement: email notification when exceeded, in-app justification workflow, and admin review at `/admin/working-time` (`WorkingTimeViolation`, APScheduler job every 15 minutes).
- **REST API and kiosk** — `GET/POST /api/v1/workday/*` and kiosk `start-workday` / `end-workday` endpoints.

### Documentation

- **[Workday sessions and working time limits](docs/features/WORKDAY_SESSIONS.md)** — User and admin guide.
- **[REST API](docs/api/REST_API.md)** — Workday session endpoints.
- **Client reply template** — `docs/CLIENT_EMAIL_WORKDAY_FEATURES.md`.
- **Version** — Documented release **5.7.0** to match `setup.py` (single source of truth for the application version).

## [5.6.3] - 2026-05-24

### Fixed

- **Comment API update/delete** — v1 `PATCH`/`DELETE /comments/<id>` no longer return 500: handlers eager-load `Comment.author` (not the non-existent `user` relationship). Comment edits now persist reliably — `edit_content()` no longer calls `now_in_app_timezone()` before commit, which could roll back the session when no `Settings` row exists and discard content changes while `updated_at` still advanced (`app/models/comment.py`, `app/routes/api_v1.py`).

### Added

- **German translations** — Updated `translations/de/LC_MESSAGES/messages.po` with community translation improvements.

### Documentation

- **Version** — Documented release **5.6.3** to match `setup.py` (single source of truth for the application version).

## [5.6.2] - 2026-05-20

### Fixed

- **Invoice PDF designer Items Table alignment (#622, follow-up)** — Fixed the regression where exported tables were still misaligned after the color fix: text and images use page-absolute coordinates on the PDF canvas, but tables were laid out in the margin-adjusted flow area (`left_offset = x − margin`), so a table at `x=40` appeared at the content edge (~57pt) while the preview showed 40pt. Items/expenses tables are now drawn on the canvas at template `(x, y)` via `wrap`/`drawOn`, with width capped to the remaining page width. The template editor serializes table groups with `getClientRect()` so moved/scaled tables match saved JSON. **Generate Preview** for invoice and quote PDFs now returns the same ReportLab PDF bytes as export (HTML preview remains fallback). Header/row colors and column alignment continue to use per-cell `ParagraphStyle`; `hAlign = LEFT` is retained (`app/utils/pdf_generator_reportlab.py`, `app/routes/admin.py`, `app/templates/admin/pdf_layout.html`, `app/templates/admin/quote_pdf_layout.html`).

### Tests

- **Invoice PDF template Items Table** — `tests/test_invoice_pdf_template_table.py` covers colors, alignment, `rowBackground`, canvas story collection, page-bound width capping, and PDF generation when table `x` is below the left margin.

### Documentation

- **Version** — Documented release **5.6.2** to match `setup.py` (single source of truth for the application version).

## [5.6.1] - 2026-05-20

### Fixed

- **Docker / PDF build** — Bumped `pydyf` to 0.12.1 for compatibility with WeasyPrint 68 in container builds.
- **Security** — Upgraded `PyJWT` to 2.12.1 (RFC 7515 `crit` validation, CVE-2026-32597) and `markdown` to 3.8.1 (DoS fixes).

### Changed

- **Docker build context** — Added `.dockerignore` to exclude local `.venv` and shrink image build context.

### Documentation

- **Version** — Documented release **5.6.1** to match `setup.py` (single source of truth for the application version).

## [5.6.0] - 2026-05-15

### Added

- **Personal integration connectors — GitHub, Google Calendar, Slack** — Three new per-user, opt-in connectors that subclass `app/integrations/base.py` and persist their config inside the existing `Integration.config` JSONB (no new tables, all secrets encrypted at rest). The new `app/routes/integrations_webhooks.py` blueprint exposes signature-verified webhook receivers (`POST /api/integrations/github/webhook` with `X-Hub-Signature-256`, `POST /api/integrations/slack/events` with `X-Slack-Signature`), the Google OAuth flow (`/integrations/google/{connect,callback,disconnect}`), and a uniform `config`/`status`/`test`/`sync` API surface for each provider. GitHub auto-creates tasks on `issues.opened`, marks them done on `issues.closed`, and (optionally) starts a timer on `issues.assigned` for the linked TimeTracker user (`users.github_username`). Google Calendar supports `import` / `export` / `both` directions with token refresh inside a 5-minute window and a 30-minute scheduled sync (`google_calendar_sync` APScheduler job). Slack posts a stopwatch/checkmark message on every timer start/stop (fire-and-forget hook in `app/routes/timer.py` and `app/routes/api.py`), implements the `/tt` slash command (`start [project]` / `stop` / `status` / `today`), and posts a configurable daily summary (`slack_daily_summary` APScheduler job, every 30 minutes). Three new cards in **Settings → Integrations → Personal connectors** drive the UI (`app/templates/integrations/_connector_cards.html`, vanilla JS + Tailwind). New migration `155_add_integration_columns` adds `users.github_username` and an indexed `tasks.external_ref` for de-duplicating webhook events. Every connector degrades gracefully — when the `Integration` row is missing or `is_active=False` all methods return `{"ok": false, "error": "Integration not configured"}` without raising. See [docs/integrations/GITHUB_CONNECTOR.md](docs/integrations/GITHUB_CONNECTOR.md), [docs/integrations/GOOGLE_CALENDAR.md](docs/integrations/GOOGLE_CALENDAR.md), and [docs/integrations/SLACK.md](docs/integrations/SLACK.md).
- **Custom themes** — Per-user theme picker under **Settings → Custom theme**. Eight built-in themes (`default`, `ocean`, `forest`, `sunset`, `lavender`, `rose`, `slate`, `high-contrast`) plus four independent overrides: accent colour (10 presets or any `#RRGGBB`), sidebar style (default/compact/minimal hover-expand), text size (sm/base/lg) and corner radius (sharp/rounded/pill). Live preview swaps a `<style id="tt-theme-vars">` block via `GET` / `POST /api/user/theme`; preferences persist on the `users` table via migration `156_add_user_theme_columns`. Default theme injects no CSS at all so existing users see zero visual change until they opt in. Backed by `ThemeService` (`app/services/theme_service.py`) and the self-contained `components/theme_picker.html` component (vanilla JS, no framework). See [docs/features/CUSTOM_THEMES.md](docs/features/CUSTOM_THEMES.md).
- **Personal productivity dashboard** — New **My productivity** page at `/dashboard/productivity` (sidebar link) with today/week summary, streaks, 14-day hours chart, project doughnut, focus stats, 12-week activity heatmap, and insight cards. Backed by `ProductivityService` (user-timezone-aware) and `GET /api/productivity/stats` (`period` 1–90 days, 5-minute cache when no active timer). See [docs/features/PRODUCTIVITY_DASHBOARD.md](docs/features/PRODUCTIVITY_DASHBOARD.md).
- **AI time entry suggestions** — `GET /api/ai/suggest` returns deterministic (and optional LLM-rich) project/task/notes suggestions. Wired into the Start Timer modal (`components/ai_suggestions.html`) and manual entry **Autofill** (`js/ai_autocomplete.js`) when the AI helper is enabled.
- **Project forecast panel** — `ForecastService` and `GET /api/projects/<id>/forecast` (deterministic metrics plus optional `?ai=true` narrative; 10-minute in-process cache). Self-contained card on active projects with estimated hours or budget. Documented in [docs/BUDGET_ALERTS_AND_FORECASTING.md](docs/BUDGET_ALERTS_AND_FORECASTING.md) and [docs/features/PROJECT_DASHBOARD.md](docs/features/PROJECT_DASHBOARD.md).
- **Smart reminders: break, end-of-day, and idle toasts** — Extends smart in-app notifications with optional **break reminder** (Pomodoro-style nudge every N minutes while a timer runs, 15–240 min) and **end-of-day wrap-up** (hours logged today in a configurable hour window). New kinds `break_reminder` and `end_of_day_reminder` in `NotificationService`; user prefs under **Settings → Notifications**; migration `154_add_smart_notify_break_and_eod`. [`app/static/idle.js`](app/static/idle.js) shows blue/purple/green toasts for no-tracking, break, and end-of-day (alongside existing idle stop-timer prompt). APScheduler job `smart_reminder_push` (every 15 min) sends browser push for eligible users when VAPID and push subscriptions are available. Env default `SMART_NOTIFY_END_OF_DAY_AT` (`17:00`). See [docs/features/SMART_NOTIFICATIONS.md](docs/features/SMART_NOTIFICATIONS.md).

### Documentation

- **Version** — Documented release **5.6.0** to match `setup.py` (single source of truth for the application version).

## [5.5.7] - 2026-05-14

### Fixed

- **Invoice PDF designer layout** — Restored the missing canvas-area wrapper in the invoice PDF designer so the properties panel sits in the third grid column beside the canvas instead of stacking below it (`app/templates/admin/pdf_layout.html`).
- **Invoice PDF preview vs export (#622)** — The JSON-to-HTML preview path now uses the same table style keys as export (header and row text, row background, border width) so the preview matches generated PDFs.

### Changed

- **Designer template JSON and ReportLab export** — Saving template JSON from the designer reads items-table and expenses-table width, colors, and separator line settings from the Konva group children; column widths scale to the chosen table width and a style block is emitted for ReportLab (`app/routes/admin.py`, `pdf_layout.html`).
- **ReportLab invoice tables** — Column widths scale to `element.width`; tables are wrapped in a two-column outer table so horizontal offset from the left margin is honored; `borderColor` and `borderWidth` from template style are applied (`app/utils/pdf_generator_reportlab.py`).

### Documentation

- **Version** — Documented release **5.5.7** to match `setup.py` (single source of truth for the application version).

## [5.5.6] - 2026-05-14

### Documentation

- **Uninstall / AI** — Expanded [UNINSTALL.md](UNINSTALL.md) with a dedicated **Disabling or removing the AI helper** section (admin UI, `.env`, Docker `ai` profile, `ollama_data` volume vs full `down -v`, API token scopes `read:ai` / `write:ai`, hosted provider keys).
- **Version** — Documented release **5.5.6** to match `setup.py` (single source of truth for the application version).

## [5.5.5] - 2026-05-12

### Fixed

- **Main column layout and footer alignment** — Removed an extra closing `</div>` in `{% block content %}` on admin backups, admin API tokens, and quote detail templates. Invalid HTML caused the browser to recover by closing ancestor nodes early (including `#mainContent`), leaving modals and page chrome mis-nested so the authenticated “Built by an independent developer” line no longer lined up with the content column.

### Changed

- **App shell uses full main-column width** — `base.html` no longer caps `<main id="mainContentAnchor">` or the attribution line with `max-w-7xl`; the main area and support banner inner row span the width beside the sidebar (padding unchanged). `<main>` and the footer line sit in a shared `flex-1 flex flex-col min-w-0 w-full` wrapper so the column grows vertically with the layout.

## [5.5.4] - 2026-05-11

### Fixed

- **Full database restore** — Admin restore cleanup no longer uses `current_app` from a background thread outside Flask application context. While `restore_backup` runs (archive extract through Alembic upgrade), the app sets `_database_restore_in_progress`; the client portal global context processor skips non-essential database reads during that window and rolls back the session on `SQLAlchemyError` so login and error pages can render when PostgreSQL schema is briefly torn during `pg_restore --clean`.

### Documentation

- **Backup and restore** — Added [docs/admin/BACKUP_AND_RESTORE.md](docs/admin/BACKUP_AND_RESTORE.md) and cross-links from the admin index, [DATABASE_RECOVERY.md](DATABASE_RECOVERY.md), and import/export guides for operational behaviour during restore.

## [5.5.3] - 2026-05-06

### Fixed
- **Approvals status values stored correctly** — `ClientApprovalStatus` values are now bound to the Postgres enum values (not the Python enum member names), preventing mismatches between API payloads/UI state and the persisted status.
- **Clients view delete-note confirmation** — Removed a nested `<script>` tag that could orphan `confirmDeleteNote`, causing delete confirmation to break in the clients view.

## [5.5.2] - 2026-04-30

### Fixed
- **Quote edit redirect for delegated editors** — Users with `edit_quotes` permission could save changes on draft quotes they did not create but were redirected to an empty/“not found” flow because quote detail/list visibility was still filtered by `created_by`. Quote list/detail scope now matches edit capability for users with `edit_quotes` across web and API quote reads. Added a regression test for edit-then-redirect view loading and updated quote comment edit context links.

## [5.5.0] - 2026-04-27

### Added
- **LDAP authentication** — Optional directory login via `AUTH_METHOD=ldap` or combined `AUTH_METHOD=all` (with local + OIDC). New `LDAP_*` settings in `app/config.py`, `LDAPService` (`app/services/ldap_service.py`), login and password-reset behaviour keyed off `users.auth_provider` (`local` | `oidc` | `ldap`), admin **System Settings** LDAP panel and `POST /admin/ldap/test`, production env validation for required LDAP variables, Alembic `153_add_user_auth_provider`, and tests in `tests/test_ldap_auth.py`. Dependency: `ldap3`. Documentation: [docs/admin/configuration/LDAP_SETUP.md](docs/admin/configuration/LDAP_SETUP.md); OIDC and getting-started guides updated for `ldap` / `all`.

### Fixed
- **Admin “Allow only one active timer per user” ignored at runtime** — Timer start and related flows always blocked a second running entry and never read `Settings.single_active_timer` from the database. Enforcement now uses `Settings.get_settings()` via `TimeTrackingService.can_start_timer` (web timer routes, REST v1, kiosk start, legacy session `POST /api/timer/resume`). `POST /api/v1/timer/start` returns **409** with `error_code: timer_already_running` when the setting is on and a timer is already running. `SINGLE_ACTIVE_TIMER` still seeds new installs only. Tests: `tests/test_single_active_timer_setting.py`.
- **API integration test for project tasks** — `tests/test_api_comprehensive.py` now matches `GET /api/projects/<id>/tasks`, which returns **all** tasks (including done and cancelled) for the time-entry UI.
- **Quote create returned HTTP 500 after save (#583)** — The quote was saved, but the redirect to the quote detail page crashed when **Valid until** was set: the template compared `valid_until` to `now()`, and `now` was never defined in the Jinja context. The expired badge now uses `Quote.is_expired` (same rule, app timezone). Regression coverage in `tests/test_routes/test_quotes_web.py` posts `valid_until` so the view path is exercised.
- **Desktop app navigation guard** — `will-navigate` no longer mis-classifies `file:` loads (opaque `"null"` origin) as external navigation. Allowed in-app protocols include `file:`, `about:`, and `devtools:`; `http:` / `https:` are still blocked from the embedded window.
- **Desktop offline UI (bundle)** — Shared helpers load before dependent modules; timesheet period and time-off request lists expose **Delete** where allowed (with `currentUserProfile.id` for ownership); approve/reject controls read approval state from `state.currentUserProfile`; API client includes `deleteTimesheetPeriod` and `deleteTimeOffRequest`.

### Added
- **Mobile bottom navigation (web)** — On viewports below the `md` breakpoint (768px), signed-in users get a fixed bottom bar with tabs for Dashboard, Timer, Time entries, Projects, and **More**. **More** opens a slide-up drawer (backdrop, close control, Escape) linking to Invoices, Clients, Reports, and **My Settings** (`user.settings`), respecting module enablement where applicable. Implementation: [`app/templates/partials/_bottom_nav.html`](app/templates/partials/_bottom_nav.html) included from [`app/templates/base.html`](app/templates/base.html); [`app/static/mobile.js`](app/static/mobile.js) drives the drawer. **Safe area:** `pb-safe` utility in [`app/static/src/input.css`](app/static/src/input.css) and safelist in [`tailwind.config.js`](tailwind.config.js). Main content uses `pb-16` on small screens so it is not covered by the bar. Layout breakpoint for sidebar visibility, main margin, mobile menu, and RTL `#mainContent` margin is aligned to `md` (768px).
- **Smart in-app notifications** — Opt-in under **Settings → Notifications → In-app reminders**: nudge when no time is logged today (configurable hour window, user timezone), alert when an active timer exceeds a configurable duration, and end-of-day summary of hours logged. Server-driven via `GET /api/notifications` and `POST /api/notifications/dismiss`; per-day dismissals stored in `user_smart_notification_dismissals`. Environment defaults: `SMART_NOTIFY_MAX_PER_DAY`, `SMART_NOTIFY_NO_TRACKING_AFTER`, `SMART_NOTIFY_SUMMARY_AT`, `SMART_NOTIFY_LONG_TIMER_HOURS`, `SMART_NOTIFY_SCHEDULER_SLOT_MINUTES` (see `app/config.py` and [docs/features/SMART_NOTIFICATIONS.md](docs/features/SMART_NOTIFICATIONS.md)). Migration `150_add_smart_notifications`. The dashboard client polls the API and shows toasts (optional browser notifications when enabled and permission granted). `toastManager.show` supports an optional `onDismiss` callback.
- **Value dashboard widget** — Dashboard productivity block backed by `StatsService` and `GET /api/stats/value-dashboard` (short-TTL Redis cache when available). Wired from `dashboard-enhancements.js` with the existing real-time dashboard refresh.
- **Quote line item reorder (Issue #584)** — Non-null `quote_items.position` (migration `146_add_quote_item_position`); `Quote.items` is ordered by `position`, then `id`. Create, edit, duplicate, bulk duplicate, API item payloads, and quote-template apply assign positions from the submitted row order. **Create quote** and **edit quote** forms include per-row **Move up** / **Move down** controls on **Quote line items**, **Costs**, and **Extra goods** so rows can be reordered without deleting and re-entering data; PDFs and detail views follow the saved order. New translatable UI strings: **Order**, **Move up**, **Move down** (run `pybabel extract` / `update` per [docs/CONTRIBUTING_TRANSLATIONS.md](docs/CONTRIBUTING_TRANSLATIONS.md)).
- **Offline queue replay** — Queued requests now store method, headers, and body in a replay-safe form (serializable for localStorage). POST/PUT requests replayed when back online send the same body and method. Legacy queue items (with `options` only) are still replayed via fallback.
- **Inventory API scopes** — New scopes `read:inventory` and `write:inventory` for inventory-only API access. Existing `read:projects` and `write:projects` still grant the same inventory access for backward compatibility.
- **Client portal reports: date range and CSV export** — Reports support optional `days` query param (1–365, default 30). Add `?format=csv` to download a CSV of the same report (summary, hours by project, time by date). Export uses the same access control as the reports page.
- **Jira webhook verification** — When a webhook secret is configured in the Jira integration (Connection Settings → Webhook Secret), incoming webhooks are verified using HMAC-SHA256 of the request body. Supported headers: `X-Hub-Signature-256`, `X-Atlassian-Webhook-Signature`, `X-Hub-Signature`. Requests with missing or invalid signature are rejected. If no secret is set, behavior is unchanged (all webhooks accepted).
- **Crowdin integration (maintainers)** — Root [`crowdin.yml`](crowdin.yml) maps `translations/en/LC_MESSAGES/messages.po` to per-locale `messages.po` paths (with `nb` → `no` for Norwegian). Manual [`.github/workflows/crowdin-sync.yml`](.github/workflows/crowdin-sync.yml) uploads sources and downloads translations when `CROWDIN_PROJECT_ID` and `CROWDIN_PERSONAL_TOKEN` are set. [docs/CONTRIBUTING_TRANSLATIONS.md](docs/CONTRIBUTING_TRANSLATIONS.md) includes a Crowdin setup section; [docs/TRANSLATION_SYSTEM.md](docs/TRANSLATION_SYSTEM.md) and contributor docs cross-link it.

### Changed
- **Documentation (API)** — Documented session-auth `GET /api/stats/value-dashboard` (response fields, Redis TTL, rate resolution) in [`docs/api/REST_API.md`](docs/api/REST_API.md) and linked dashboard session JSON from [`docs/API.md`](docs/API.md).
- **API v1 search scoping** — Project, task, and client branches of token search use shared `apply_project_scope` and `apply_client_scope` query helpers in [`app/utils/scope_filter.py`](app/utils/scope_filter.py) for consistent subcontractor restrictions.
- **Documentation (translations)** — Added [docs/CONTRIBUTING_TRANSLATIONS.md](docs/CONTRIBUTING_TRANSLATIONS.md) for contributors without Git (issue template, optional spreadsheet or hosted platform, maintainer workflow). Root [CONTRIBUTING.md](CONTRIBUTING.md) links to it; [docs/TRANSLATION_SYSTEM.md](docs/TRANSLATION_SYSTEM.md) defers the enabled locale list to `app/config.py` (`LANGUAGES`) and points translators at the new guide.
- **Factur-X / PDF/A-3 invoice PDFs (export and email)** — Download and email attachments use the same embed-and-normalize path. Embedded CII uses Associated File relationship **Data** and MIME **text/xml**. PDF/A-3 normalization embeds sRGB via `app/resources/icc/` (override with `INVOICE_SRGB_ICC_PATH`). Added `app/utils/invoice_pdf_postprocess.py` and tests; [PEPPOL e-Invoicing](docs/admin/configuration/PEPPOL_EINVOICING.md) updated (veraPDF note, pytest command).
- **Documentation sync** — CODEBASE_AUDIT.md: marked gaps 2.3–2.7 and 2.9 as fixed; added “Implemented 2026-03-16” summary. CLIENT_FEATURES_IMPLEMENTATION_STATUS: report date range and CSV export noted as implemented. INCOMPLETE_IMPLEMENTATIONS_ANALYSIS: added “Verified 2026-03-16” for webhook verification, issues permissions, search API, offline queue.
- **Activity feed API date params** — `/api/activity` now returns 400 with a clear message when `start_date` or `end_date` are invalid (e.g. not ISO 8601). Invalid dates on the web route `/activity` are logged and the filter is skipped (no 500).
- **Invoice PEPPOL compliance check** — Exceptions in the PEPPOL compliance block are no longer silently ignored: specific and generic exceptions are caught, logged, and a generic warning (“Could not verify PEPPOL compliance; check configuration.”) is shown to the user so the view still renders.
- **Documentation and i18n audit** — Updated docs and translations to match current implementation: removed stale "coming soon" claims; marked INCOMPLETE_IMPLEMENTATIONS_ANALYSIS as historical and added still-relevant summary; rewrote INVENTORY_MISSING_FEATURES as "Remaining Gaps" (transfers, adjustments, reports, PO management, API are implemented); updated GETTING_STARTED (PDF export, project permissions, REST API); REST_API (webhooks supported); KEYBOARD_SHORTCUTS_SUMMARY (customization implemented); BULK_TASK_OPERATIONS (bulk due date/priority implemented); INVENTORY_IMPLEMENTATION_STATUS (report templates done); activity_feed (invoices/clients/comments status clarified). Removed orphaned translation strings "Bulk due date update feature coming soon!" and "Bulk priority update feature coming soon!" from 10 locale `.po` files.

### Added
- **Mileage and Per Diem export and filter (Issue #564)** — Mileage and Per Diem now support CSV and PDF export using the same filter set as the list view, matching Time Entries behavior. **Mileage**: Export CSV and Export PDF buttons in the filter card; exports use current filters (search, status, project, client, date range). Routes: `GET /mileage/export/csv`, `GET /mileage/export/pdf`. PDF report via [app/utils/mileage_pdf.py](app/utils/mileage_pdf.py) (ReportLab, landscape A4, totals row). **Per diem**: Client filter added to the list form (with client-lock/single-client handling); Export CSV and Export PDF buttons; routes `GET /per-diem/export/csv`, `GET /per-diem/export/pdf`. PDF via [app/utils/per_diem_pdf.py](app/utils/per_diem_pdf.py). Export links are built from the current filter form (JS), so applied filters apply to both the list and the downloaded file.
- **Break time for timers and manual time entries (Issue #561)** — Pause/resume running timers so time while paused counts as break; on stop, stored duration = (end − start) − break (with rounding). Manual time entries and edit form have an optional **Break** field (HH:MM); effective duration is (end − start) − break. Optional default break rules in Settings (e.g. >6 h → 30 min, >9 h → 45 min) power a **Suggest** button on the manual entry form; users can override. New columns: `time_entries.break_seconds`, `time_entries.paused_at`; Settings: `break_after_hours_1`, `break_minutes_1`, `break_after_hours_2`, `break_minutes_2`. API: `POST /api/v1/timer/pause`, `POST /api/v1/timer/resume`; timer status and time entry create/update accept and return `break_seconds`. See [docs/BREAK_TIME_FEATURE.md](docs/BREAK_TIME_FEATURE.md).
- **Architecture refactor** — API v1 split into per-resource sub-blueprints (projects, tasks, clients, invoices, expenses, payments, mileage, deals, leads, contacts) under `app/routes/api_v1_*.py`; bootstrap slimmed by moving `setup_logging` to `app/utils/setup_logging.py` and legacy migrations to `app/utils/legacy_migrations.py`. Dashboard aggregations (top projects, time-by-project chart) moved into `AnalyticsService` (`get_dashboard_top_projects`, `get_time_by_project_chart`); dashboard route simplified to call services only. ARCHITECTURE.md updated with module table, API structure, and data flow; DEVELOPMENT.md with development workflow and build steps.

### Fixed
- **Xero integration for apps created after March 2026 (Issue #567)** — OAuth no longer fails with "Invalid scope for client" for Xero Developer apps created on or after March 2, 2026. Replaced deprecated `accounting.transactions` scope with granular `accounting.invoices` and `accounting.payments`. Expense sync now uses the correct `/api.xro/2.0/ExpenseClaims` endpoint (replacing the non-existent `/api.xro/2.0/Expenses`) and reads `ExpenseClaimID` from the response. `_api_request` now accepts an optional request body so invoice and expense payloads are sent to the Xero API. See [docs/integrations/XERO.md](docs/integrations/XERO.md).
- **Time Entries date filter and export (Issue #555)** — Start/End date filters were hard to discover and exports ignored them. The Time Entries overview now has a visible **Apply filters** button in the filter header (next to Clear Filters and Export) so users can apply date and other filters without scrolling. CSV and PDF export links always use the current filter parameters: export href is set from the page URL on load and updated whenever filter form values change, so left-click export, right-click "Open in new tab", and "Save link as" all produce filtered exports. The in-form Apply filters button and the header button both trigger the same filter logic; clicking the header button expands the filter panel if it is collapsed.
- **Log Time / Edit Time Entry on mobile (Issue #557)** — Opening the manual time entry ("Log Time") or edit time entry page on mobile could freeze or crash the browser. The Toast UI Editor (WYSIWYG markdown editor) for the notes field is heavy and causes freezes on mobile Safari/Chrome. On viewports ≤767px we now skip loading the editor and show a plain textarea for notes instead; desktop behavior is unchanged. Manual entry and edit timer templates load Toast UI only when not in mobile view.
- **Stop & Save error (Issue #563)** — Fixed error after clicking "Stop & Save" on the dashboard. The post-timer toast was building the "View time entries" URL with the wrong route name (`timer.time_entries`); the correct endpoint is `timer.time_entries_overview`. Time entries were already saved; the error occurred when rendering the dashboard redirect.
- **Dashboard cache (Issue #549)** — Removed dashboard caching that caused "Instance not bound to a Session" and "Database Error" on second visit. Cached template data contained ORM objects (active_timer, recent_entries, top_projects, templates, etc.) that become detached when served in a different request.
- **Task description field (Issue #535)** — When creating or editing a task, the description field could appear missing or broken if the Toast UI Editor (loaded from CDN) failed to load (e.g. reverse proxy, CSP, Firefox, or offline). A fallback now shows a plain textarea so users can always enter a description; Markdown is still supported when the rich editor loads.
- **ZUGFeRD / PDF/A-3 and PEPPOL (Discussion #433)** — ZUGFeRD embedding no longer silently succeeds without XML when the embed step fails; export is aborted with an actionable error. XMP metadata is created when missing so validators recognize the document. Optional PDF/A-3 normalization (XMP identification and output intent) and optional veraPDF validation gate added. Native PEPPOL transport (SML/SMP + AS4) and strict sender/recipient identifier validation added.

### Added
- **Dashboard time-by-project chart** — "Time by project (last 7 days)" horizontal bar chart on the dashboard (Chart.js); link to Summary report.
- **Summary report charts** — Time-by-project (last 30 days) bar chart and daily trend (last 14 days) line chart on the Summary report page.
- **Summary report PDF export** — New route `/reports/summary/export/pdf`; one-page PDF with today/week/month hours and top projects table ([app/utils/summary_report_pdf.py](app/utils/summary_report_pdf.py)).
- **Post-timer toast** — After stopping the timer, a success toast shows "Logged Xh on [Project]" with an action link "View time entries"; toast manager supports optional `actionLink` and `actionLabel`.
- **Remind to log** — User setting "Remind me to log time at end of day" with time picker (Settings); scheduled task runs hourly and sends one email per day to users who have the reminder enabled and have logged &lt; 0.5h that day (in their timezone). Migration `135_add_remind_to_log_settings` adds `notification_remind_to_log` and `reminder_to_log_time` to users.
- **Migration merge 133** — Merge heads 132 (timesheet governance) and 129 (task tags) so `flask db upgrade` runs without conflicts.
- **PEPPOL native transport** — Transport mode can be set to **Native** (SML/SMP participant discovery + AS4 send) in addition to **Generic** (HTTP JSON access point). Sender and recipient identifiers are validated before send. New settings: `peppol_transport_mode`, `peppol_sml_url`, `peppol_native_cert_path`, `peppol_native_key_path` (Admin → Peppol e-Invoicing).
- **PDF/A-3 and validation** — Option **Normalize ZUGFeRD PDFs to PDF/A-3** and optional **Run veraPDF after export** with configurable path. Migration `130_add_peppol_transport_mode_and_native` adds the new columns.
- **Dashboard timer widget** — Pause and Stop buttons while a timer is running (Pause saves the segment so you can resume later). When no timer is active, a prominent "Resume (project name)" button restarts tracking with the same project/task/notes as your last entry. Quick time adjustment buttons (−15 / −5 / +5 / +15 minutes) let you correct the current session without leaving the dashboard. New route `POST /timer/adjust` for start-time adjustment.

### Changed
- **UI/UX redesign** — Consolidated component system: single `page_header`, `empty_state` / `empty_state_compact`, and `loading_overlay` in `components/ui.html`; migrated overdue tasks page from Bootstrap to Tailwind; added form error and disabled states in design tokens. Base layout: main content max-width (1280px) and centered; first-class **Timer** and **Time entries** in sidebar; reduced nav label weight. Timer flow: single adjust-time form with one submit; dashboard hero is the Timer card (start/stop, quick start, repeat last); post-stop toast with “View time entries” unchanged. Dashboard: Timer as hero block first, then Today/Week/Month stats, then Recent entries (last 5, columns Project/Duration/Date/Actions) with “View all” link to Time entries overview. Empty and loading states use shared macros; toasts used for errors and success. New [UI Guidelines](docs/UI_GUIDELINES.md); README and ARCHITECTURE updated with UI overview and UI layer section.
- **Dashboard** — Weekly goal widget already showed progress bar; added time-by-project (7d) chart and chart data from main route.
- **Summary report** — Added Chart.js time-by-project and daily-trend charts; added Export PDF button; backend passes chart and trend data from AnalyticsService.
- **Toast notifications** — Optional `actionLink` and `actionLabel` in toast manager for action links in toasts.
- **Documentation** — README updated with new features (dashboard chart, summary charts/PDF, post-timer toast, remind to log); daily workflow note in Screenshots section.
- **Log Time Manually page** — Redesigned for a more professional layout: form grouped into sections (Project & task, Date & time, Details) with clear headings and icons; main card uses rounded-xl and shadow-lg; unified label and helper text styling; primary "Log Time" and secondary "Clear" buttons aligned with dashboard button styles; duplicate-entry banner uses rounded-xl.

## [4.20.6] - 2025-02-20

### Changed
- **Version Update** — Updated to version 4.20.6.

## [4.20.5] - 2025-02-17

### Changed
- **Version Update** — Updated to version 4.20.5.

## [4.20.0] - 2025-02-16

### Fixed
- **PDF layout: decorative image persistence and PDF preview (Issue #432)** — Decorative images now survive save/load: image URLs are synced onto groups before generating the template, injected into the saved design JSON using position-based matching, and restored from the saved JSON onto the canvas on load. Empty decorative image elements are no longer added to the ReportLab template, and the PDF generator skips empty or invalid image sources and validates base64 data URIs, preventing a mostly-black or broken PDF preview.
- **Header Start Timer button** — Fixed manual entry URL (`/timer/manual_entry` → `/timer/manual`); timer now correctly opens manual entry when starting from the header button.

### Added
- **Header quick access buttons** — Chat, Timer, and Help are grouped in the header as round icon buttons, vertically aligned and evenly spaced. One-click timer start/stop from any page; Help links to documentation; Chat opens team chat when enabled.
- **ZugFerd / Factur-X support for invoice PDFs** — When enabled in Admin → Settings → Peppol e-Invoicing, exported invoice PDFs embed EN 16931 UBL XML as `ZUGFeRD-invoice.xml`, producing hybrid human- and machine-readable invoices. Uses the same UBL as Peppol; these PDFs can be sent via Peppol or email. New setting `invoices_zugferd_pdf`, migration `128_add_invoices_zugferd_pdf`, dependency `pikepdf`, and [docs/admin/configuration/PEPPOL_EINVOICING.md](docs/admin/configuration/PEPPOL_EINVOICING.md) updated for both Peppol and ZugFerd.
- **Subcontractor role and assigned clients** — Users with the Subcontractor role can be restricted to specific clients and their projects. Admins assign clients in Admin → Users → Edit user (section "Assigned Clients (Subcontractor)"). Scope is applied to clients, projects, time entries, reports, invoices, timer, and API v1; direct access to other clients/projects returns 403. New table `user_clients`, migration `127_add_user_clients_table`, and docs in [docs/SUBCONTRACTOR_ROLE.md](docs/SUBCONTRACTOR_ROLE.md).

### Changed
- **Version Update** — Updated to version 4.20.0.

## [4.19.0] - 2025-02-13

### Added
- **REST API v1** - CRM and time approvals: `/api/v1/deals`, `/api/v1/leads`, `/api/v1/clients/<id>/contacts`, `/api/v1/contacts/<id>`, `/api/v1/time-entry-approvals` (list, get, approve, reject, cancel, request-approval, bulk-approve). New API token scopes: `read:deals`, `write:deals`, `read:leads`, `write:leads`, `read:contacts`, `write:contacts`, `read:time_approvals`, `write:time_approvals`.
- **Documentation** - Service layer and BaseCRUD pattern ([docs/development/SERVICE_LAYER_AND_BASE_CRUD.md](docs/development/SERVICE_LAYER_AND_BASE_CRUD.md)); RBAC permission model ([docs/development/RBAC_PERMISSION_MODEL.md](docs/development/RBAC_PERMISSION_MODEL.md)).

### Changed
- **API responses** - Projects and new CRM/approvals API v1 routes use standardized `error_response` / `forbidden_response` / `not_found_response` from `app.utils.api_responses`.
- **Templates** - All templates consolidated under `app/templates/`; root `templates/` removed and extra Jinja loader removed.
- **Version** - README, FEATURES_COMPLETE.md, and docs reference `setup.py` as single source of truth for version (4.19.0).
- **Refactored examples** - `projects_refactored_example.py`, `timer_refactored.py`, `invoices_refactored.py` marked as reference-only in module docstrings.

## [4.14.0] - 2025-01-27

### Changed
- **Version Update** - Updated to version 4.14.0
- **Documentation** - Comprehensive README and documentation updates for clarity and completeness
- **Technology Stack** - Added complete technology stack overview to README
- **Quick Start** - Enhanced with prerequisites, clearer instructions, and troubleshooting links
- **System Requirements** - Added detailed system requirements section
- **Documentation Organization** - Improved organization by use case and user type

### Fixed
- **Version Consistency** - Fixed version inconsistencies across all documentation files
- **Documentation Links** - Fixed broken links and improved navigation
- **Feature Documentation** - Added comprehensive links to feature guides throughout README

## [4.13.2] - 2025-01-27

### Changed
- **Version Update** - Updated to version 4.13.2
- **Documentation** - Comprehensive README and documentation updates for clarity and completeness

### Fixed
- **Version Consistency** - Fixed version inconsistencies across all documentation files

## [4.8.8] - 2025-01-27

### Changed
- **Version Update** - Updated to version 4.8.8
- **Documentation** - Comprehensive project analysis and documentation updates

### Fixed
- **Version Consistency** - Fixed version inconsistencies across documentation files

## [4.6.0] - 2025-12-14

### Added
- **Comprehensive Issue/Bug Tracking System** - Complete issue and bug tracking functionality with full lifecycle management

## [4.5.1] - 2025-12-13

### Changed
- **Performance Optimization** - Optimized task listing queries and improved version management
- **Version Management** - Enhanced version management system

## [4.5.0] - 2025-12-12

### Added
- **Advanced Report Builder** - Iterative report generation with email distribution capabilities
- **Quick Task Creation** - Create tasks directly from the Start Timer modal for faster workflow
- **Kanban Board Enhancements** - Added user filter and flexible column layout options
- **PWA Install UI** - Improved Progressive Web App installation user interface

### Fixed
- **Permission and Role Management** - Fixed bugs in permission and role management system

### Changed
- **Error Handling** - Improved error handling throughout the application
- **Performance Logging** - Enhanced performance logging and monitoring

## [4.4.1] - 2025-12-08

### Added
- **Custom Reports Enhancement** - Enhanced custom reports and scheduled reports functionality

### Fixed
- **Dashboard Cache Invalidation** - Fixed dashboard cache invalidation when editing timer entries (#342)
- **Custom Field Definitions** - Fixed graceful handling of missing custom_field_definitions table (#344)

## [4.4.0] - 2025-12-03

### Added
- **Project Custom Fields** - Add custom fields to projects for enhanced project tracking
- **File Attachments** - File attachment support for projects and clients
- **Salesman-Based Report Splitting** - Report splitting and email distribution based on salesperson assignments

### Changed
- **Performance Optimization** - Optimized task queries and fixed N+1 performance issues
- **Version Update** - Updated setup.py version to 4.4.0

## [4.3.2] - 2025-12-02

### Added
- **Custom Field Filtering** - Custom field filtering and display for clients, projects, and time entries
- **Client Count Tracking** - Client count tracking and cleanup for custom field definitions
- **Unpaid Hours Report** - New unpaid hours report with Ajax filtering and Excel export
- **Time Entries Overview** - New time entries overview page with AJAX filters and bulk mark as paid
- **Configurable Duplicate Detection** - Configurable duplicate detection fields for CSV client import
- **Enhanced Audit Logging** - Improved error handling and diagnostic tools for audit logging

### Changed
- **Offline Sync** - Enhanced offline sync functionality and performance improvements
- **Error Handling** - Improved error handling throughout the application
- **Docker Healthchecks** - Enhanced Docker healthcheck functionality

## [4.3.1] - 2025-12-01

### Changed
- **Offline Sync** - Enhanced offline sync functionality and performance improvements

## [4.3.0] - 2025-12-01

### Added
- **Custom Field Filtering** - Custom field filtering and display for clients, projects, and time entries
- **Client Count Tracking** - Client count tracking and cleanup for custom field definitions
- **Unpaid Hours Report** - New unpaid hours report with Ajax filtering and Excel export
- **Time Entries Overview** - New time entries overview page with AJAX filters and bulk mark as paid
- **Configurable Duplicate Detection** - Configurable duplicate detection fields for CSV client import
- **Enhanced Audit Logging** - Improved error handling and diagnostic tools for audit logging

### Changed
- **Error Handling** - Improved error handling throughout the application
- **Docker Healthchecks** - Enhanced Docker healthcheck functionality
- **Offline Sync** - Enhanced offline sync functionality

## [4.2.1] - 2025-12-01

### Fixed
- **AUTH_METHOD=none** - Fixed authentication method when set to none
- **Schema Verification** - Added comprehensive schema verification

## [4.2.0] - 2025-11-30

### Added
- **CSV Import/Export** - CSV import/export for clients with custom fields and contacts
- **Global Custom Field Definitions** - Global custom field definitions with link template support
- **Paid Status Tracking** - Paid status tracking for time entries with invoice reference
- **OAuth Credentials Dropdown** - Converted OAuth credentials section to dropdown in System Settings

---

## Release notes format

This changelog follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/) and [Semantic Versioning](https://semver.org/spec/v2.0.0.html). Section headings used:

- **Added** — New features
- **Changed** — Changes in existing functionality
- **Deprecated** — Soon-to-be removed features
- **Removed** — Removed features
- **Fixed** — Bug fixes
- **Security** — Security-related changes

For release artifacts and tags, see [GitHub Releases](https://github.com/drytrix/TimeTracker/releases).
