# Inventory Management — User Guide

Enable the **Inventory** module in Admin → Modules. Users need `view_inventory` (and related permissions) to use each area.

## Main areas

| Menu | Purpose |
|------|---------|
| Stock Items | Catalog (SKU, costs, reorder points, suppliers) |
| Warehouses | Storage locations |
| Suppliers | Vendor master data |
| Purchase Orders | Order, send, email PDF, receive into a warehouse |
| Stock Levels | On-hand / reserved / available (CSV export) |
| Stock Movements | Audit trail and non-transfer/adjustment movements |
| Transfers | Move stock between warehouses |
| Adjustments | Correct quantities (optional approval permission) |
| Reservations | Quote/invoice holds; fulfill or cancel |
| Low Stock Alerts | Below reorder point; create PO with item prefilled |
| Reports | Valuation, movement history, turnover, low stock |

Sidebar links for Reports, Transfers, and Stock Levels only appear when the user has the matching permission (avoids 403s).

## Purchase orders

1. Create a draft PO (optional **project** links received goods to project cost).
2. Send / email PDF to the supplier.
3. On receive, choose a **destination warehouse** and quantities.
4. If a project is set, a `ProjectCost` is created on first receive.

Low-stock **Create PO** prefills supplier/item/qty when possible.

## Quotes & invoices

- Accepting (and optionally sending) a quote can **reserve** stock.
- Rejecting or expiring a quote **releases** reservations.
- Invoices reduce stock on sent/paid per env flags; optional `INVENTORY_AUTO_RESERVE_ON_INVOICE` reserves on draft stock lines.

## Kiosk

Barcode lookup, adjust, and transfer are available when the **kiosk** module is enabled (separate from full inventory admin).

## Ops tips

- Prefer **Transfers** and **Adjustments** pages over the generic movement form for those actions.
- Deactivate items/warehouses/suppliers instead of deleting when history exists.
- Run `flask expire-stock-reservations` periodically, or rely on opportunistic expiry when opening Reservations.
