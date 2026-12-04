# Inventory Management System - Implementation Status

## Completed features

### Web UI
- Stock items, warehouses, suppliers, purchase orders (PDF/email/send/cancel/receive with warehouse)
- Stock levels (list, by warehouse, by item) + CSV export
- Movements, transfers, adjustments, reservations, low stock alerts
- Reports: dashboard, valuation, movement history, turnover, low stock
- Pagination on major list pages; sidebar permission gating
- Deactivate/delete affordances; low-stock → prefilled PO
- CSV exports for movements, valuation, purchase orders

### Cross-module
- Quote reserve on accept (optional on send); release on reject/expire
- Optional invoice auto-reserve (`INVENTORY_AUTO_RESERVE_ON_INVOICE`)
- PO optional `project_id` → `ProjectCost` on receive (migration `227_purchase_order_project_id`)
- Adjustment approval when `INVENTORY_REQUIRE_APPROVAL_FOR_ADJUSTMENTS` is on
- Kiosk barcode adjust/transfer (kiosk module)

### REST API v1 (`/api/v1/inventory`)
Scopes: `read:inventory` / `write:inventory` (fallback `read:projects` / `write:projects`)

- Items, warehouses (full CRUD), stock levels, movements, transfers, reports
- Suppliers CRUD; purchase orders CRUD + receive/send/cancel/pdf/email
- Reservations list/get/fulfill/cancel

See [INVENTORY_API.md](INVENTORY_API.md) and [REST_API.md](../api/REST_API.md).

## Remaining

See [INVENTORY_MISSING_FEATURES.md](INVENTORY_MISSING_FEATURES.md) (ExtraGood linkage, project stock allocation UI, Settings UI for flags, bulk stock ops, enterprise WMS).

## Notes

- Menu links for Transfers / Adjustments / Reports are implemented in `_sidebar.html`.
- `GET /api/v1/inventory/movements` is implemented.
- Prefer [INVENTORY_MISSING_FEATURES.md](INVENTORY_MISSING_FEATURES.md) over older “pending menu” notes in archived docs.
