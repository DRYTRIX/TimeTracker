# Inventory Management — Remaining Gaps

**Status:** Updated after Wave 1–4 UI/API audit implementation (2026-03). Core inventory flows (items, warehouses, stock levels, transfers, adjustments, reports, suppliers, purchase orders including PDF/email, CSV exports, pagination, reservation lifecycle, PO → project cost) are implemented.

This document lists what is still missing or partial.

---

## 1. API / scopes (optional)

- Tighter least-privilege: prefer `read:inventory` / `write:inventory` only (legacy `read:projects` / `write:projects` still accepted)
- Dedicated adjustments API (clients can use `POST /inventory/movements` today)

---

## 2. Tests

- Broader end-to-end receive / transfer / adjustment / reservation-expiry coverage
- API tests for warehouse write paths and PO send/cancel/pdf/email

---

## 3. Documentation

- Keep README inventory feature list in sync when shipping major inventory changes
- User guide: [INVENTORY_MANAGEMENT.md](INVENTORY_MANAGEMENT.md); API: [INVENTORY_API.md](INVENTORY_API.md)

---

## 4. Configuration and UI polish

- Settings UI surfaces for reservation expiry, low-stock alert toggle, adjustment approval (flags exist via ConfigManager/env)
- Stock item view: richer supplier management / quick actions
- Stock levels: bulk operations beyond filters + CSV

---

## 5. Integration gaps

- ExtraGood integration: auto-create or link stock items from ExtraGoods
- `ProjectStockAllocation` model exists but has no UI/routes
- Transfer pending/in-transit workflow (today transfers complete immediately)
- Physical count / serial tracking / offline kiosk (aspirational)

---

## Priority summary

- **Low:** Settings UI for inventory flags; ExtraGood linkage; project stock allocation UI; enterprise WMS features
- **Done recently:** Pagination + nav permission gates; PO receive warehouse; quote reject releases reservations; PO `project_id` → ProjectCost; warehouse/PO lifecycle/reservations API parity
