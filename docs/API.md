# API Guide

All API requests and responses use JSON unless noted otherwise. Start the application with `uvicorn app.main:app --reload`, then use `/docs` for generated request schemas.

## Health and root

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/` | Application welcome message |
| `GET` | `/health` | Simple liveness response |

## Products

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/products/` | List active products with search, brand, category, and pagination filters |
| `POST` | `/products/` | Create a product |
| `GET` | `/products/{product_id}` | Get product detail |
| `PUT` | `/products/{product_id}` | Update a product |
| `PUT` | `/products/{product_id}/selling-price/manual` | Set a manual selling price |
| `PUT` | `/products/{product_id}/selling-price/auto` | Calculate and set an automatic selling price |
| `DELETE` | `/products/{product_id}` | Deactivate a product |

Product filters include `search`, `brand`, `category_id`, `page`, and `page_size`. Product monetary fields are integer paise and percentage fields are integer basis points.

## Suppliers

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/suppliers/` | Create a supplier |
| `GET` | `/suppliers/` | List active suppliers |
| `GET` | `/suppliers/{supplier_id}` | Get a supplier |
| `PUT` | `/suppliers/{supplier_id}` | Update an active supplier |
| `DELETE` | `/suppliers/{supplier_id}` | Soft-deactivate a supplier |

Supplier GSTIN and PAN values are used for duplicate checks.

## Customers

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/customers/` | Create a customer |
| `GET` | `/customers/` | List customers |

Customer `state` and `place_of_supply_state` values participate in intra-state versus inter-state GST selection.

## Wire series

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/wire-series/` | Create a wire series for an active brand |
| `GET` | `/wire-series/?brand_id={id}` | List wire series, optionally filtered by brand |

Default active brands seeded by database initialization are `Polycab`, `OCI`, and `UltraVolt`.

## Purchases

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/purchases/` | List purchase invoices |
| `POST` | `/purchases/` | Create a purchase invoice and stock movements |
| `POST` | `/purchases/{purchase_id}/expenses` | Add purchase expenses and allocations |

A purchase request includes supplier identity, invoice number/date, and at least one item. Item quantity, purchase unit, converted stock quantity, conversion factor, unit cost, GST rate, and input GST are supplied explicitly.

Purchase invoice numbers are checked as case-insensitive duplicates for the same supplier.

## Inventory

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/inventory/` | Current stock and stock-value summary |
| `GET` | `/inventory/{product_id}/movements` | Movement history for one product |
| `POST` | `/inventory/adjustments` | Add an in/out manual adjustment |

Adjustment types are `ADJUSTMENT_IN` and `ADJUSTMENT_OUT`. A reason is required and must contain at least three characters.

## Sales

| Method | Path | Purpose |
|---|---|---|
| `POST` | `/sales/` | Create a completed sales invoice |
| `GET` | `/sales/` | List sales invoices |
| `GET` | `/sales/{sale_id}` | Get one sales invoice |

There is currently no public cancellation endpoint in the route module. Existing sales records remain status-driven and can be `COMPLETED` or `CANCELLED`.

Sale creation validates:

- No duplicate product in the same invoice
- Existing customer
- Configured company state
- Place of supply
- Available stock
- Invoice number uniqueness

## Company profile

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/company/` | Get the single company profile |
| `PUT` | `/company/` | Update the company profile |

The profile is identified by the fixed database ID `1`.

## AI selling-price tool

`POST /ai-tools/calculate-selling-price`

Example request:

```json
{
  "quantity": 10,
  "purchase_price": 100,
  "gst_rate": 18,
  "markup_rate": 25
}
```

Defaults:

- `gst_rate`: `18`
- `markup_rate`: `25`

The response contains a `calculation` object with decimal values encoded as strings. This avoids binary floating-point display errors.

## Supervisor

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/supervisor/status` | Monitoring engine status |
| `POST` | `/supervisor/start` | Start monitoring |
| `POST` | `/supervisor/stop` | Stop monitoring |
| `GET` | `/supervisor/incidents` | List incidents, optionally by status |
| `PATCH` | `/supervisor/incidents/{incident_id}/acknowledge` | Acknowledge an open incident |
| `PATCH` | `/supervisor/incidents/{incident_id}/resolve` | Resolve an open or acknowledged incident |

Valid incident status filters are `OPEN`, `ACKNOWLEDGED`, and `RESOLVED`.

## Common HTTP behavior

- Pydantic validation errors return `422`.
- Missing active resources commonly return `404`.
- Conflicts and duplicate operations commonly return `400`, `409`, or `422`.
- Monitoring routes return `503` if the FastAPI application lifespan did not initialize AI runtime state.
- The API has no authentication middleware in the current implementation.
