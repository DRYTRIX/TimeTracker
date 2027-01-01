# Peppol and Factur-X / ZUGFeRD e-invoicing (EN 16931)

TimeTracker supports **both**:

- **Peppol** – send invoices via the Peppol network (UBL 2.1, BIS Billing 3.0) to your **Peppol Access Point**.
- **Factur-X / ZUGFeRD** – export invoice PDFs that contain **embedded CII XML** (Cross-Industry Invoice, EN 16931 profile). These hybrid PDFs are both human-readable and machine-readable.

### Supported standards

| Standard | Format | Status |
|---|---|---|
| Peppol BIS Billing 3.0 | UBL 2.1 | Supported (transport + export) |
| Factur-X / ZUGFeRD 2.x | CII (EN 16931 profile) | Supported (embedded in PDF) |
| PDF/A-3b | PDF archival | Supported (with ICC profile) |
| XRechnung 3.0 | UBL (CIUS-DE) | Supported (XML export) |
| FatturaPA 1.2 | Italian XML (FPR12 / FPA12) | Supported (XML export + SDI send) — see [FATTURAPA_SDI.md](FATTURAPA_SDI.md) |

Peppol is the **transport**; Factur-X / ZUGFeRD is a **format** (PDF + embedded CII XML). Each uses its own XML payload — UBL for Peppol, CII for Factur-X. FatturaPA uses a separate Italian schema and SDI transport.

## What you need

- **A Peppol Access Point provider** (e.g. your accountant's solution or a commercial AP)
- Your **sender identifiers** (how your company is identified in Peppol)
- Your customers' **recipient endpoint identifiers**

TimeTracker supports two **transport modes**:

- **Generic** – provider-agnostic HTTP adapter: you configure an access point URL that accepts the JSON contract below. No SML/SMP or AS4 required. **Recommended for production.**
- **Native (experimental)** – SML/SMP participant discovery and AS4 message send. Lacks WS-Security, digital signatures, and receipt handling. Use only for testing or when you have a compatible receiving AP.

Sender and recipient identifiers are validated (scheme and endpoint ID format) before send in both modes.

## Recommended for self-hosted: Peppol Bridge (adapter)

For self-hosted deployments, the easiest way to use **any** certified Access Point provider is to run the included `peppol-bridge` service next to TimeTracker:

- TimeTracker (Generic transport) sends the UBL XML to the bridge (`PEPPOL_ACCESS_POINT_URL`).
- The bridge forwards the document to your provider API (preset).

TimeTracker includes an admin wizard to generate the compose snippet and apply settings:

- **Admin → System Settings → Peppol → Setup wizard**

See `[docs/admin/configuration/PEPPOL_BRIDGE.md](docs/admin/configuration/PEPPOL_BRIDGE.md)` for deployment and provider presets.

### Copy/paste Docker Compose example (bridge)

Add the bridge service to your compose file:

```yaml
  peppol-bridge:
    build:
      context: .
      dockerfile: peppol_bridge/Dockerfile
    container_name: timetracker-peppol-bridge
    environment:
      - PEPPOL_BRIDGE_AUTH_TOKEN=${PEPPOL_BRIDGE_AUTH_TOKEN:?Set PEPPOL_BRIDGE_AUTH_TOKEN}
      - PEPPOL_BRIDGE_TIMEOUT_S=30
      # Provider preset: e-invoice.be
      - PEPPOL_BRIDGE_PROVIDER=einvoice
      - EINVOICE_BASE_URL=${EINVOICE_BASE_URL:-https://api.e-invoice.be}
      - EINVOICE_API_KEY=${EINVOICE_API_KEY:?Set EINVOICE_API_KEY}
      # Alternative provider: Peppyrus (free)
      # - PEPPOL_BRIDGE_PROVIDER=peppyrus
      # - PEPPYRUS_BASE_URL=${PEPPYRUS_BASE_URL:-https://api.peppyrus.be/v1}
      # - PEPPYRUS_API_KEY=${PEPPYRUS_API_KEY:?Set PEPPYRUS_API_KEY}
      # Alternative provider: getpeppr
      # - PEPPOL_BRIDGE_PROVIDER=getpeppr
      # - GETPEPPR_BASE_URL=${GETPEPPR_BASE_URL:-https://api.getpeppr.dev/v1}
      # - GETPEPPR_API_KEY=${GETPEPPR_API_KEY:?Set GETPEPPR_API_KEY}
    ports: []
    restart: unless-stopped
```

Then open the wizard to apply TimeTracker settings (it sets `PEPPOL_ACCESS_POINT_URL` to `http://peppol-bridge:8088/send` and stores the token securely).

## Enable Peppol

You can enable Peppol either:

- via **Admin → System Settings → Peppol e-Invoicing**, or
- via environment variables (see `env.example`).

Environment variables:

- **`PEPPOL_ENABLED=true`**
- **`PEPPOL_SENDER_ENDPOINT_ID`**: your company endpoint id (value depends on scheme/country/provider)
- **`PEPPOL_SENDER_SCHEME_ID`**: the scheme id for the sender endpoint
- **`PEPPOL_ACCESS_POINT_URL`**: the URL of your access point adapter endpoint
- **`PEPPOL_ACCESS_POINT_TOKEN`** (optional): bearer token used by the adapter
- **`PEPPOL_ACCESS_POINT_TIMEOUT`** (optional): request timeout seconds (default: 30)
- **`PEPPOL_PROVIDER`** (optional): label stored in send history (default: `generic`)
- **`PEPPOL_TRANSPORT_MODE`** (optional): `generic` or `native` (default: `generic`)
- **`PEPPOL_SML_URL`** (required for native): SML directory URL (e.g. EU directory)
- **`PEPPOL_NATIVE_CERT_PATH`** / **`PEPPOL_NATIVE_KEY_PATH`** (optional): client certificate and key for AS4 mTLS

## Set recipient Peppol endpoint on a client

For now, recipient endpoint details are stored on the `Client` using `custom_fields`:

- **`peppol_endpoint_id`**: the recipient endpoint identifier
- **`peppol_scheme_id`**: the recipient scheme identifier
- **`peppol_country`** (optional): 2-letter country code (e.g. `BE`)

When both `peppol_endpoint_id` and `peppol_scheme_id` are present, the invoice page will enable **Send via Peppol**.

## Sending an invoice

On an invoice page, click **Send via Peppol**. Each attempt is stored in:

- `invoice_peppol_transmissions` (status: `pending` → `sent` or `failed`)

The invoice page shows a **Peppol History** table (for auditing and troubleshooting).

## Access Point adapter contract

TimeTracker sends a POST request like:

```json
{
  "recipient": { "endpoint_id": "…", "scheme_id": "…" },
  "sender": { "endpoint_id": "…", "scheme_id": "…" },
  "document": {
    "id": "INV-…",
    "type_id": "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2::Invoice##…::2.1",
    "process_id": "urn:fdc:peppol.eu:2017:poacc:billing:01:1.0"
  },
  "payload": { "ubl_xml": "<?xml version=\"1.0\" …>…</Invoice>" }
}
```

Your adapter should:

- forward the UBL to your access point provider API
- return JSON (recommended) with a message id, for example:

```json
{ "message_id": "…" }
```

If the adapter returns HTTP \(\ge 400\), TimeTracker marks the attempt as **failed** and stores the error.

## Make all invoices PEPPOL compliant

In **Admin → Settings → Peppol e-Invoicing** you can enable **Make all invoices PEPPOL compliant**. When this is on:

- **PDFs** include PEPPOL/EN 16931 identifiers (seller and buyer endpoint and VAT) where configured.
- **Invoice view** shows warnings when required data is missing (company Tax ID, sender Endpoint/Scheme ID, or client `peppol_endpoint_id` / `peppol_scheme_id`).
- **UBL** generated for Peppol includes mandatory BIS Billing 3.0 elements: `InvoiceTypeCode` (380) and `BuyerReference` (from invoice, project name, or invoice number).

You can optionally set **Buyer reference (PEPPOL BT-10)** on each invoice (create/edit). If left empty, the UBL uses the project name or invoice number.

When the setting is on **and** the client has Peppol endpoint details, the invoice view shows a **Download UBL** button to save the UBL 2.1 XML file.

## Embed Factur-X / ZUGFeRD CII XML in invoice PDFs

In **Admin → Settings → Peppol e-Invoicing** you can enable **Embed Factur-X / ZUGFeRD CII XML in invoice PDFs (EN 16931)**. When this is on:

- **Exported invoice PDFs** (Export PDF) and **invoice emails** (PDF attachment) use the same pipeline: when these settings are on, the attachment contains an embedded file `factur-x.xml` with a CII (Cross-Industry Invoice) XML conforming to the Factur-X EN 16931 profile.
- The embedded XML is attached as an **Associated File** with relationship **Data** (primary structured invoice), MIME type **text/xml**, catalog `/AF` entry, embedded-file `/Params` (ModDate/Size), and Factur-X XMP metadata including the **pdfaExtension** schema so validators recognize the document.
- Invoice PDFs embed **Liberation** TrueType fonts (metric-compatible with Helvetica/Times/Courier) so PDF/A validators do not reject unembedded base-14 fonts.
- The PDF remains human-readable; the embedded XML makes it machine-readable (e.g. for automated booking or archiving).
- **Strict behaviour:** If embedding is enabled and the embed step fails (e.g. missing pikepdf, invalid PDF), the export is **aborted** and the user sees an error; the PDF is not returned without the XML.
- **Pre-export checks** block PDF download when seller or buyer country is missing, or when VAT category AE is used without a buyer VAT ID.

### Structured addresses and VAT category

For EN 16931 compliance, configure:

| Where | Fields |
|---|---|
| **Admin → Company Branding** | Street, postcode, city, country (ISO alpha-2), IBAN, BIC |
| **Client** | Street, postcode, city, country, VAT ID |
| **Admin → Peppol e-Invoicing** | Default VAT category (S/Z/E/AE/K/G/O) and exemption reason/code; presets for AT/DE Kleinunternehmer and reverse charge |
| **Invoice** (optional) | Per-invoice VAT category / exemption override |

Seller country falls back to Peppol Sender Country if Company Country is empty. Client country/VAT fall back to custom fields `peppol_country` / `vat_id` when structured fields are empty.

**Validation:** Validate the embedded XML with [b2brouter](https://app.b2brouter.net/de/validation), [portinvoice.com](https://www.portinvoice.com/) or [NormAPI](https://normapi.com/en/validator). NormAPI takes the exported PDF and also checks it against PDF/A-3 with veraPDF. You can optionally enable **Run veraPDF after export** in Admin → Peppol e-Invoicing and set the veraPDF executable path to get a validation summary after each export (does not block the download).

### Factur-X and PDF/A-3

You can enable **Normalize Factur-X PDFs to PDF/A-3b** in Admin → Peppol e-Invoicing. When this is on (and Factur-X embedding is enabled), embed and PDF/A-3 run in a **single pikepdf pass**:

- XMP identification (`pdfaid:part=3`, `pdfaid:conformance=B`)
- Factur-X `fx:` properties plus `pdfaExtension` schema declaration
- Embedded sRGB ICC color profile (`DestOutputProfile`) using a bundled compact sRGB profile under `app/resources/icc/`, or override with environment variable **`INVOICE_SRGB_ICC_PATH`** pointing to a full `.icc` file on the server
- GTS_PDFA1 output intent

If conversion fails, export (or sending the invoice email) is aborted and the user sees an error.

**veraPDF:** With embedded Liberation fonts and PDF/A-3 metadata, exports should pass veraPDF PDF/A-3b checks for font embedding and identification. Set `INVOICE_VERAPDF_PATH` (or the Admin path field) and enable **Run veraPDF after export** to surface a summary. A smoke test runs automatically when that env var is set: `pytest tests/test_zugferd.py -k verapdf`.

### UBL validation

When exporting or sending UBL via Peppol, the generated XML is checked for structural compliance with Peppol BIS Billing 3.0 requirements (required elements, identifiers, line items). Full Schematron validation is not performed in-app; use your Access Point provider's validator or [ecosio](https://ecosio.com/en/peppol-and-xml-document-validator/) for deep validation.

### CII validation

When embedding Factur-X CII XML, the generated XML is checked for EN 16931 structural requirements (required elements, party data, line items, monetary totals). Unit tests optionally validate against the official Factur-X XSD via the `factur-x` package (`requirements-test.txt`).

## Migrations

After pulling these changes, run:

```bash
flask db upgrade
```

This applies (among others):

- `112_add_invoices_peppol_compliant` (adds `settings.invoices_peppol_compliant`)
- `113_add_invoice_buyer_reference` (adds `invoices.buyer_reference`)
- `128_add_invoices_zugferd_pdf` (adds `settings.invoices_zugferd_pdf` for Factur-X PDF embedding)
- `130_add_peppol_transport_mode_and_native` (adds `peppol_transport_mode`, `peppol_sml_url`, `peppol_native_cert_path`, `peppol_native_key_path`, `invoices_pdfa3_compliant`, `invoices_validate_export`, `invoices_verapdf_path`)
- `196_add_einvoice_address_and_vat_category` (structured company/client addresses, IBAN/BIC, default and per-invoice VAT category)

## Testing

With your virtual environment activated:

```bash
pytest tests/test_peppol_service.py tests/test_peppol_identifiers.py tests/test_zugferd.py tests/test_pdfa3.py tests/test_invoice_pdf_postprocess.py tests/test_invoice_validators.py tests/test_cii_invoice.py -v --override-ini="addopts="
```
