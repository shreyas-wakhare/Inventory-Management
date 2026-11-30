# PostgreSQL Schema Overview (`ser_inventory`)

Aligned with Alembic head migration `0006_drop_legacy_projects` (7 active application tables + `alembic_version`).

## Active Tables
- `products` — Master SKU catalog (`Asset` and `Accessories`) with live derived inventory quantities.
- `asset_units` — Serialized physical equipment units (`AVAILABLE`, `DELIVERED`, `RETURNED`, `MAINTENANCE`).
- `accessory_stock` — Collection-scoped accessory stock balances (`NUMERIC(12, 3)` precision, `OPEN` / `CLOSED`).
- `delivery_orders` — Outbound Delivery Order (DO) headers (`TO_PROJECT` / `TO_SUPPLIER`).
- `delivery_order_items` — Outbound DO line items (`ASSET` / `ACCESSORY`) with `qty`, `returned_qty`, and `is_returned`.
- `collection_orders` — Inbound Collection Order (CO) headers (`FROM_PROJECT` / `FROM_SUPPLIER`).
- `collection_order_items` — Inbound CO line items (`ASSET` / `ACCESSORY`) with optional originating `delivery_order_item_id` FK.
