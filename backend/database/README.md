# Database Layer (`backend/database/`)

Owns all PostgreSQL configuration, SQLAlchemy base/session plumbing, Alembic migrations, bootstrap SQL, seed scripts, and schema documentation for the SER Inventory Management System.

## Contents
- `base.py`: `DeclarativeBase`, naming conventions, and `IntPrimaryKeyMixin` / `SoftDeleteMixin` / `TimestampMixin`.
- `session.py`: SQLAlchemy 2.0 engine, `SessionLocal`, and FastAPI `get_db` dependency.
- `alembic.ini` & `migrations/`: Versioned schema migrations (`0001_create_products` -> `0006_drop_legacy_projects`).
- `init/01_init.sql`: PostgreSQL extensions (`uuid-ossp`, `pgcrypto`).
- `seeds/seed_inventory_from_excel.py`: Idempotent Excel-to-PostgreSQL ETL seeder (`products`, `asset_units`, `accessory_stock`).
- `seeds/seed_historical_delivery_orders.py`: Idempotent historical DO ledger seeder (`DO-070`..`DO-074`, zero inventory mutation).
- `schema/er_diagram.md`: Active 7-table schema overview.
- `docker-compose.postgres.yml`: Local PostgreSQL service definition.

## Seeding Commands (run from `backend/`)
```powershell
# Preview & validate without writing or incrementing sequences
.\.venv\Scripts\python.exe -m database.seeds.seed_inventory_from_excel --dry-run

# Normal idempotent upsert (preserves existing primary-key IDs; safe to re-run anytime)
.\.venv\Scripts\python.exe -m database.seeds.seed_inventory_from_excel

# Clean dev/local reset + re-seed with sequential IDs starting at 1 (1..93, 1..55, 1..81)
.\.venv\Scripts\python.exe -m database.seeds.seed_inventory_from_excel --reset-ids

# Idempotently seed historical Delivery Orders (DO-070..DO-074) into delivery_orders/delivery_order_items (zero inventory mutation)
.\.venv\Scripts\python.exe -m database.seeds.seed_historical_delivery_orders --dry-run
.\.venv\Scripts\python.exe -m database.seeds.seed_historical_delivery_orders
```

> **Safety Note on `--reset-ids` (`--fresh-seed`):** Truncates `accessory_stock`, `asset_units`, and `products` with `RESTART IDENTITY` inside a single transaction. Safe **only** in local/dev environments before external systems, reports, or downstream movement tables depend on prior `id` values. Automatically blocked when `APP_ENV` is `production`/`prod`.
