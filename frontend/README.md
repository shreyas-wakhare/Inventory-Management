# Frontend — SER Inventory Management System

Next.js 15 (App Router) + React 19 + TypeScript + Tailwind CSS v4.

## Active 6-Tab Domain Scope (Aligned with FastAPI `/api/v1`)

- **Overview (`/`)**: Live backend/PostgreSQL health + summary KPIs across `products`, `asset_units`, `accessory_stock`, `delivery_orders`, and `collection_orders`.
- **Products Catalog (`/products`)**: Connected to `/api/v1/products` with live derived **Qty** column and atomic product/inventory initialization.
- **Asset Units (`/asset-units`)**: Connected to `/api/v1/asset-units` (`AVAILABLE`, `DELIVERED`, `RETURNED`, `MAINTENANCE` statuses).
- **Accessory Stock (`/accessory-stock`)**: Connected to `/api/v1/accessory-stock` with exact `NUMERIC(12, 3)` BigInt decimal math and multi-`collection_ref` SKU breakdown.
- **DO — Delivery Orders (`/do`)**: Connected to `/api/v1/do` for outbound dispatches (`To Project` and `To Supplier`) with mixed-cart (`ASSET` + `ACCESSORY`) creation, detail modal, and exact 3-decimal stock validation.
- **CO — Collection Orders (`/co`)**: Connected to `/api/v1/co` for inbound collections (`From Project` returns with DO-line linking and `From Supplier` new asset units & stock receipts) with live cross-view sync.

## Modular Feature Architecture (`src/`)

- `src/app/(dashboard)/`: Next.js App Router pages (`/`, `/products`, `/asset-units`, `/accessory-stock`, `/do`, `/co`).
- `src/features/<domain>/`:
  - `types/`: Contract-first TypeScript DTOs matching FastAPI Pydantic v2 schemas.
  - `services/`: Typed API client calls.
  - `hooks/`: Data-fetching & refresh state hooks with AbortController cleanup.
  - `components/`: Interactive domain views & modals.
- `src/components/`: Reusable primitives (`ui/`), layout shell (`layout/`), overview (`overview/`), and connectivity badge (`feedback/`).
- `src/lib/`: Typed `apiClient` (`api-client.ts`), exact 3-decimal `BigInt` helpers (`decimal.ts`), cross-view event bus (`inventory-events.ts`), `env.ts`, and `utils.ts`.
- `src/types/`: Shared `ApiResponse`, `PaginatedResponse`, `ApiErrorPayload`, and `HealthResponse` contracts.

## Development Commands (run from `frontend/`)

```powershell
npm.cmd install
npm.cmd run dev
npm.cmd run typecheck
npm.cmd run lint
npm.cmd run build
```
