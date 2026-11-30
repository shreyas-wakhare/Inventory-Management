# Backend — SER Inventory Management System

FastAPI (Python 3.11+) + Pydantic v2 + SQLAlchemy 2.0 + Alembic + PostgreSQL.

## Active Domain Scope (7 Relational Tables)

Aligned directly with live PostgreSQL (`ser_inventory`) migrations `0001_create_products` -> `0006_drop_legacy_projects`:
- **`products`** (`/api/v1/products`) — Master catalog with live derived `Qty` aggregation across active units and accessory stock.
- **`asset_units`** (`/api/v1/asset-units`) — Individual serialized physical equipment units.
- **`accessory_stock`** (`/api/v1/accessory-stock`) — Collection-scoped accessory stock balances with exact `NUMERIC(12, 3)` precision.
- **`delivery_orders`** & **`delivery_order_items`** (`/api/v1/do`) — Outbound Delivery Orders (`TO_PROJECT` & `TO_SUPPLIER`) with atomic mixed-cart dispatch and return tracking.
- **`collection_orders`** & **`collection_order_items`** (`/api/v1/co`) — Inbound Collection Orders (`FROM_PROJECT` returns & `FROM_SUPPLIER` receipts) with atomic stock/unit synchronization.

## Layered Architecture

Every domain under `app/modules/<domain>/` follows a strict top-down dependency flow:

```text
router.py (FastAPI routes & DI)
   └── controller.py (HTTP request/response orchestration)
          └── service.py (Business logic & transaction boundaries)
                 └── repository.py (SQLAlchemy 2.0 data access)
                        └── models.py (ORM tables) & schemas.py (Pydantic v2 DTOs)
```

## Database Management (`backend/database/`)

- `base.py` — SQLAlchemy 2.0 `Base`, naming conventions, and `IntPrimaryKeyMixin` / `SoftDeleteMixin` / `TimestampMixin`.
- `models.py` — Central ORM model registry (`Product`, `AssetUnit`, `AccessoryStock`, `DeliveryOrder`, `DeliveryOrderItem`, `CollectionOrder`, `CollectionOrderItem`).
- `session.py` — Engine creation, `SessionLocal`, and FastAPI `get_db` dependency.
- `alembic.ini` & `migrations/` — Versioned Alembic migrations (`0001`..`0006`).
- `seeds/seed_inventory_from_excel.py` — Idempotent Excel-to-PostgreSQL ETL seeder.
- `seeds/seed_historical_delivery_orders.py` — Idempotent historical DO ledger seeder (`DO-070`..`DO-074`).

## Common Commands (run from `backend/`)

```powershell
# Run Alembic migrations
.\.venv\Scripts\alembic.exe -c database/alembic.ini upgrade head

# Preview Excel seed (read-only, zero sequence drift)
.\.venv\Scripts\python.exe -m database.seeds.seed_inventory_from_excel --dry-run

# Idempotent Excel seed (safe to re-run anytime)
.\.venv\Scripts\python.exe -m database.seeds.seed_inventory_from_excel

# Idempotent historical DO seed (DO-070..DO-074, zero inventory mutation)
.\.venv\Scripts\python.exe -m database.seeds.seed_historical_delivery_orders --dry-run
.\.venv\Scripts\python.exe -m database.seeds.seed_historical_delivery_orders

# Start API server (Swagger at http://127.0.0.1:8000/docs)
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000

# Run integration tests
.\.venv\Scripts\pytest.exe -v

# Run Delivery Orders (/api/v1/do) & Collection Orders (/api/v1/co) E2E + Rollback + Baseline Audit
.\.venv\Scripts\python.exe scripts/test_do_and_co_api.py --in-process
.\.venv\Scripts\python.exe scripts/test_do_and_co_api.py --base-url http://127.0.0.1:8000

# Verify Alembic schema parity
.\.venv\Scripts\alembic.exe -c database/alembic.ini check
```
