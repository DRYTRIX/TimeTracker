# Inventory REST API

Inventory endpoints live under `/api/v1/inventory/*`. They require the **inventory** module to be enabled and accept either `read:inventory` / `write:inventory` or the legacy `read:projects` / `write:projects` scopes.

Full reference: [docs/api/REST_API.md](../api/REST_API.md) (Inventory section). Scope notes: [docs/api/API_TOKEN_SCOPES.md](../api/API_TOKEN_SCOPES.md).

## Resources

| Area | Methods | Notes |
|------|---------|--------|
| Items | `GET/POST /items`, `GET/PUT/PATCH/DELETE /items/<id>`, `GET .../availability` | Catalog CRUD |
| Warehouses | `GET/POST /warehouses`, `GET/PUT/PATCH/DELETE /warehouses/<id>` | `DELETE` soft-deactivates; `?hard=true` deletes only if empty |
| Stock levels | `GET /stock-levels` | Filter by warehouse, item, category |
| Movements | `GET/POST /movements` | List + record (incl. devaluation fields) |
| Transfers | `GET/POST /transfers`, `GET /transfers/<reference_id>` | Instant paired movements |
| Reservations | `GET /reservations`, `GET /reservations/<id>`, `POST .../fulfill`, `POST .../cancel` | Opportunistic expiry on list |
| Suppliers | Full CRUD + `GET .../stock-items` | Delete deactivates |
| Purchase orders | CRUD, `POST .../receive`, `POST .../send`, `POST .../cancel`, `GET .../pdf`, `POST .../email` | Optional `project_id`; receive accepts `warehouse_id` |
| Reports | valuation, movement-history, turnover, low-stock | See REST_API.md |

## Purchase order receive

```http
POST /api/v1/inventory/purchase-orders/<id>/receive
Content-Type: application/json

{
  "warehouse_id": 1,
  "received_date": "2026-03-04",
  "items": [{"item_id": 10, "quantity_received": 5}]
}
```

If the PO has `project_id`, receive posts a `ProjectCost` (deduped per project/date/description).

## Config flags (Settings / env)

| Key | Default | Effect |
|-----|---------|--------|
| `INVENTORY_AUTO_RESERVE_ON_INVOICE` | off | Reserve stock on draft invoice stock lines |
| `INVENTORY_REQUIRE_APPROVAL_FOR_ADJUSTMENTS` | off | Adjustments need `approve_stock_adjustments` |
| `INVENTORY_QUOTE_RESERVATION_EXPIRY_DAYS` | 30 | Quote reservation TTL |
| `INVENTORY_AUTO_RESERVE_ON_QUOTE_SENT` | env | Optional reserve when quote is sent |
| `INVENTORY_REDUCE_ON_INVOICE_*` | env | Reduce stock on invoice sent/paid |

CLI: `flask expire-stock-reservations` expires overdue reservations.
