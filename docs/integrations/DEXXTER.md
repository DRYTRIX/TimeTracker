# Dexxter Integration

TimeTracker can prepare **sales invoices for booking into your own [Dexxter](https://dexxter.be) books**. Dexxter currently has **no public API**, so this integration is **file-based** (like DATEV): Sync builds a ZIP you download and upload in Dexxter.

## What this is for

- You **invoice in TimeTracker** (including Peppol send to clients when needed).
- You **book those sales into Dexxter** via PDF upload under **Inkomsten → Verkoopfacturen → Factuur uploaden**.

## What this is not

- Not a live OAuth sync (Xero/QuickBooks style).
- Not Peppol delivery *into* Dexxter for your clients — that happens when **the client** receives a Peppol invoice (from TimeTracker or elsewhere) into *their* software.
- Do **not** re-send the same invoices via Peppol from Dexxter if TimeTracker already delivered them. This export is only for **your sales journal**.

## Setup

1. **Integrations → Dexxter → Launch Setup Wizard**
2. Choose:
   - **Include UBL XML** (default on) — packs Peppol BIS UBL next to each PDF when generation succeeds
   - **Include previously exported** — re-pack invoices already marked as exported (default off)
3. Finish the wizard (activates the file-export connector).

## Sync and upload

1. On the Dexxter integration page, click **Sync Now**.
2. Download the ZIP (**Download export**).
3. Unzip. You get:
   - One PDF per sent, overdue or paid invoice
   - Optional `.xml` UBL per invoice
   - `manifest.csv` (semicolon-separated) with number, date, client, VAT, net/tax/gross — use as a checklist when Dexxter asks you to complete fields
4. In Dexxter: **Inkomsten → Verkoopfacturen → Factuur uploaden** — upload each PDF and complete bookkeeping fields.

The next Sync only includes invoices **not yet marked** as exported (unless you enable re-export).

## Invoice selection

Only invoices with status **sent**, **overdue** or **paid** are included (up to 500 per run). Each exported invoice stores markers in `integration_metadata.dexxter` (`exported_at`, `batch`, `filename`).

## Requirements

- Integrations module enabled
- Admin can configure the global Dexxter connector
- Writable `UPLOAD_FOLDER` (ZIP is stored under `integration_exports/dexxter/`)

## Future

When Dexxter publishes an API, the same connector registration and metadata keys can switch from ZIP export to HTTP create-invoice calls without a new product surface.
