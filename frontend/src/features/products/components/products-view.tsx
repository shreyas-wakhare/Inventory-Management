"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Modal } from "@/components/ui/modal";
import { PaginationBar } from "@/components/ui/pagination-bar";
import { getProductTypeTone, StatusBadge } from "@/components/ui/status-badge";
import {
  ACCESSORY_STOCK_STATUSES,
  type AccessoryStockStatus,
} from "@/features/accessory-stock/types/accessory-stock.types";
import {
  ASSET_UNIT_STATUSES,
  type AssetUnitStatus,
} from "@/features/asset-units/types/asset-units.types";
import {
  computeAccessoryBalance,
  formatDisplayQty,
  parseDecimalToMilli,
} from "@/lib/decimal";
import { emitInventoryChanged } from "@/lib/inventory-events";
import { ApiClientError } from "@/lib/api-client";
import { useProductsData } from "../hooks/use-products";
import { productsService } from "../services/products.service";
import type {
  InitialAssetUnitInput,
  Product,
  ProductCreatePayload,
  ProductDetail,
  ProductType,
  ProductUpdatePayload,
} from "../types/products.types";

interface DraftAssetUnitRow {
  key: number;
  serial_number: string;
  unit_label: string;
  status: AssetUnitStatus;
  current_collection_ref: string;
}

interface ProductFormState {
  item_code: string;
  description: string;
  product_type: ProductType;
  is_serialized: boolean;
  uom: string;
  category: string;
  sub_category: string;
  is_active: boolean;
  // Accessory auto-initialization controls (create mode)
  initialize_stock: boolean;
  stock_collection_ref: string;
  stock_total_qty: string;
  stock_out_pass_qty: string;
  stock_status: AccessoryStockStatus;
  // Optional initial serialized units (create mode for Asset)
  initial_units: DraftAssetUnitRow[];
}

const INITIAL_FORM: ProductFormState = {
  item_code: "",
  description: "",
  product_type: "Accessories",
  is_serialized: false,
  uom: "Pcs",
  category: "",
  sub_category: "",
  is_active: true,
  initialize_stock: true,
  stock_collection_ref: "",
  stock_total_qty: "0.000",
  stock_out_pass_qty: "0.000",
  stock_status: "OPEN",
  initial_units: [],
};

function renderProductQtyCell(product: Product) {
  if (product.is_serialized) {
    const total = product.active_units_count;
    const avail = product.available_units_count;
    const deliv = product.delivered_units_count;
    const other = Math.max(total - avail - deliv, 0);

    const parts: string[] = [];
    if (avail > 0) parts.push(`${avail} Avail`);
    if (deliv > 0) parts.push(`${deliv} Deliv`);
    if (other > 0) parts.push(`${other} Other`);

    return (
      <div>
        <div className="font-mono text-xs font-semibold text-indigo-700">
          {total} {total === 1 ? "unit" : "units"}
        </div>
        {total > 0 && (
          <div className="text-[11px] text-slate-500">{parts.join(" · ")}</div>
        )}
      </div>
    );
  }

  const outPassMilli = parseDecimalToMilli(product.stock_out_pass_qty) ?? 0n;
  const totalDisplay = formatDisplayQty(product.stock_total_qty);
  const remDisplay = formatDisplayQty(product.stock_remaining_qty);
  const outDisplay = formatDisplayQty(product.stock_out_pass_qty);

  return (
    <div>
      <div className="font-mono text-xs font-semibold text-emerald-700">{remDisplay}</div>
      {product.stock_rows_count === 0 ? (
        <div className="text-[11px] text-slate-400">No stock rows</div>
      ) : (
        <div className="text-[11px] text-slate-500">
          of {totalDisplay}
          {outPassMilli > 0n ? ` · Out: ${outDisplay}` : " total"}
          {product.stock_rows_count > 1 ? ` · ${product.stock_rows_count} refs` : ""}
        </div>
      )}
    </div>
  );
}

export function ProductsView() {
  const [page, setPage] = useState(1);
  const [pageSize] = useState(25);
  const [productType, setProductType] = useState<"" | ProductType>("");
  const [serializedFilter, setSerializedFilter] = useState<"" | "true" | "false">("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [activeFilter, setActiveFilter] = useState<"" | "true" | "false">("true");
  const [searchInput, setSearchInput] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");

  const { items, meta, summary, loading, error, refresh } = useProductsData({
    page,
    page_size: pageSize,
    product_type: productType || undefined,
    is_serialized: serializedFilter === "" ? undefined : serializedFilter === "true",
    category: categoryFilter || undefined,
    is_active: activeFilter === "" ? undefined : activeFilter === "true",
    search: appliedSearch || undefined,
  });

  // Modal & feedback states
  const [formModalOpen, setFormModalOpen] = useState(false);
  const [editingProduct, setEditingProduct] = useState<Product | null>(null);
  const [editingDetail, setEditingDetail] = useState<ProductDetail | null>(null);
  const [confirmTypeChange, setConfirmTypeChange] = useState(false);
  const [serverNeedsConfirm, setServerNeedsConfirm] = useState(false);
  const [formState, setFormState] = useState<ProductFormState>(INITIAL_FORM);
  const [nextUnitKey, setNextUnitKey] = useState(1);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<unknown>(null);
  const [actionBanner, setActionBanner] = useState<{
    kind: "created" | "transitioned";
    product: ProductDetail;
  } | null>(null);

  const [detailModalOpen, setDetailModalOpen] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<unknown>(null);
  const [selectedDetail, setSelectedDetail] = useState<ProductDetail | null>(null);

  const [actionError, setActionError] = useState<unknown>(null);
  const [busyId, setBusyId] = useState<number | null>(null);

  const isCreateAccessoryWithStock =
    !editingProduct &&
    formState.product_type === "Accessories" &&
    !formState.is_serialized &&
    formState.initialize_stock;

  const isCreateSerializedAsset =
    !editingProduct && formState.product_type === "Asset" && formState.is_serialized;

  const isTypeTransition =
    Boolean(editingProduct) && formState.product_type !== editingProduct?.product_type;

  const linkedUnitsCount = editingDetail?.asset_unit_count ?? 0;
  const linkedStockCount = editingDetail?.accessory_stock_row_count ?? 0;
  const requiresTransitionConfirm =
    isTypeTransition &&
    (serverNeedsConfirm ||
      (formState.product_type === "Accessories" && linkedUnitsCount > 0) ||
      (formState.product_type === "Asset" && linkedStockCount > 0));

  const stockBalancePreview = computeAccessoryBalance(
    formState.stock_total_qty,
    formState.stock_out_pass_qty,
  );

  // Detect duplicate serial numbers inside the modal draft list
  const draftSerialValidationError = (() => {
    if (!isCreateSerializedAsset || formState.initial_units.length === 0) return null;
    const seen = new Set<string>();
    for (const row of formState.initial_units) {
      const sn = row.serial_number.trim();
      if (!sn) return "Each added asset unit row requires a non-blank Serial Number.";
      if (seen.has(sn)) return `Duplicate serial number in form: "${sn}".`;
      seen.add(sn);
    }
    return null;
  })();

  function openCreateModal() {
    setEditingProduct(null);
    setEditingDetail(null);
    setConfirmTypeChange(false);
    setServerNeedsConfirm(false);
    setFormState(INITIAL_FORM);
    setFormError(null);
    setFormModalOpen(true);
  }

  function openEditModal(product: Product) {
    setEditingProduct(product);
    setEditingDetail(null);
    setConfirmTypeChange(false);
    setServerNeedsConfirm(false);
    setFormState({
      ...INITIAL_FORM,
      item_code: product.item_code,
      description: product.description,
      product_type: product.product_type,
      is_serialized: product.is_serialized,
      uom: product.uom,
      category: product.category ?? "",
      sub_category: product.sub_category ?? "",
      is_active: product.is_active,
    });
    setFormError(null);
    setFormModalOpen(true);

    // Fetch live linked counts so type-change warnings are accurate
    productsService
      .getById(product.id)
      .then((res) => setEditingDetail(res.data))
      .catch(() => {
        // Non-blocking; backend still enforces transition safety guards on submit
      });
  }

  function addDraftUnitRow() {
    const key = nextUnitKey;
    setNextUnitKey((k) => k + 1);
    setFormState((prev) => ({
      ...prev,
      initial_units: [
        ...prev.initial_units,
        {
          key,
          serial_number: "",
          unit_label: "",
          status: "AVAILABLE",
          current_collection_ref: "",
        },
      ],
    }));
  }

  function updateDraftUnitRow(key: number, patch: Partial<Omit<DraftAssetUnitRow, "key">>) {
    setFormState((prev) => ({
      ...prev,
      initial_units: prev.initial_units.map((u) => (u.key === key ? { ...u, ...patch } : u)),
    }));
  }

  function removeDraftUnitRow(key: number) {
    setFormState((prev) => ({
      ...prev,
      initial_units: prev.initial_units.filter((u) => u.key !== key),
    }));
  }

  async function openDetailModal(product: Product) {
    setDetailModalOpen(true);
    setDetailLoading(true);
    setDetailError(null);
    setSelectedDetail(null);
    try {
      const res = await productsService.getById(product.id);
      setSelectedDetail(res.data);
    } catch (err: unknown) {
      setDetailError(err);
    } finally {
      setDetailLoading(false);
    }
  }

  async function handleFormSubmit(event: FormEvent) {
    event.preventDefault();
    setFormError(null);

    if (isCreateAccessoryWithStock && !stockBalancePreview.valid) {
      setFormError(new Error(stockBalancePreview.error ?? "Invalid opening stock quantities."));
      return;
    }
    if (draftSerialValidationError) {
      setFormError(new Error(draftSerialValidationError));
      return;
    }

    setSubmitting(true);

    try {
      if (editingProduct) {
        const payload: ProductUpdatePayload = {
          description: formState.description.trim(),
          product_type: formState.product_type,
          is_serialized: formState.is_serialized,
          uom: formState.uom.trim(),
          category: formState.category.trim() || null,
          sub_category: formState.sub_category.trim() || null,
          is_active: formState.is_active,
          confirm_type_change: isTypeTransition ? confirmTypeChange : false,
        };
        const res = await productsService.update(editingProduct.id, payload);
        if (res.data.transition_summary) {
          setActionBanner({ kind: "transitioned", product: res.data });
        }
        emitInventoryChanged(["products", "asset-units", "accessory-stock"]);
      } else {
        const payload: ProductCreatePayload = {
          item_code: formState.item_code.trim(),
          description: formState.description.trim(),
          product_type: formState.product_type,
          is_serialized: formState.is_serialized,
          uom: formState.uom.trim(),
          category: formState.category.trim() || null,
          sub_category: formState.sub_category.trim() || null,
          is_active: formState.is_active,
          initialize_stock: isCreateAccessoryWithStock,
        };

        if (
          isCreateAccessoryWithStock &&
          stockBalancePreview.totalQty &&
          stockBalancePreview.outPassQty
        ) {
          payload.initial_stock = {
            collection_ref: formState.stock_collection_ref.trim() || null,
            total_qty: stockBalancePreview.totalQty,
            out_pass_qty: stockBalancePreview.outPassQty,
            remaining_qty: stockBalancePreview.remainingQty,
            status: formState.stock_status,
          };
        }

        if (isCreateSerializedAsset && formState.initial_units.length > 0) {
          const units: InitialAssetUnitInput[] = formState.initial_units.map((u) => ({
            serial_number: u.serial_number.trim(),
            unit_label: u.unit_label.trim() || null,
            status: u.status,
            current_collection_ref: u.current_collection_ref.trim() || null,
          }));
          payload.initial_units = units;
        }

        const res = await productsService.create(payload);
        setActionBanner({ kind: "created", product: res.data });
        emitInventoryChanged(["products", "asset-units", "accessory-stock"]);
      }
      setFormModalOpen(false);
      refresh();
    } catch (err: unknown) {
      if (
        err instanceof ApiClientError &&
        err.status === 409 &&
        err.details?.reason === "TYPE_CHANGE_CONFIRMATION_REQUIRED"
      ) {
        setServerNeedsConfirm(true);
      }
      setFormError(err);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSoftDelete(product: Product) {
    if (!window.confirm(`Deactivate product "${product.item_code}"? (Soft delete)`)) {
      return;
    }
    setActionError(null);
    setBusyId(product.id);
    try {
      await productsService.softDelete(product.id);
      emitInventoryChanged(["products", "asset-units", "accessory-stock"]);
      refresh();
    } catch (err: unknown) {
      setActionError(err);
    } finally {
      setBusyId(null);
    }
  }

  function handleSearchSubmit(event: FormEvent) {
    event.preventDefault();
    setPage(1);
    setAppliedSearch(searchInput.trim());
  }

  function resetFilters() {
    setProductType("");
    setSerializedFilter("");
    setCategoryFilter("");
    setActiveFilter("true");
    setSearchInput("");
    setAppliedSearch("");
    setPage(1);
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Products Master Catalog
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Serialized assets and tracked accessories synced with PostgreSQL{" "}
            <code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs">products</code>.
          </p>
        </div>
        <button
          type="button"
          onClick={openCreateModal}
          className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white shadow-sm hover:bg-slate-800"
        >
          + Add Product
        </button>
      </header>

      {/* Post-create / post-type-transition confirmation & direct link banner */}
      {actionBanner && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm text-emerald-900">
          <div>
            {actionBanner.kind === "created" ? (
              <>
                <span className="font-semibold">
                  Created {actionBanner.product.product_type} &ldquo;{actionBanner.product.item_code}
                  &rdquo;
                </span>{" "}
                <span className="text-emerald-800">
                  {actionBanner.product.product_type === "Accessories"
                    ? actionBanner.product.accessory_stock_row_count > 0
                      ? `— initialized ${actionBanner.product.accessory_stock_row_count} stock row in Accessory Stock.`
                      : "— added to catalog without an initial stock row."
                    : actionBanner.product.asset_unit_count > 0
                      ? `— registered ${actionBanner.product.asset_unit_count} serialized unit(s) in Asset Units.`
                      : "— ready to register serialized units in Asset Units."}
                </span>
              </>
            ) : (
              <>
                <span className="font-semibold">
                  Converted &ldquo;{actionBanner.product.item_code}&rdquo; (
                  {actionBanner.product.transition_summary?.previous_product_type} →{" "}
                  {actionBanner.product.transition_summary?.new_product_type})
                </span>{" "}
                <span className="text-emerald-800">
                  {actionBanner.product.product_type === "Accessories"
                    ? [
                        actionBanner.product.transition_summary?.initialized_accessory_stock
                          ? "initialized 0.000 OPEN row in Accessory Stock"
                          : (actionBanner.product.transition_summary
                                ?.reactivated_accessory_stock_count ?? 0) > 0
                            ? `reactivated ${actionBanner.product.transition_summary?.reactivated_accessory_stock_count} prior Accessory Stock row(s)`
                            : "linked to existing Accessory Stock",
                        (actionBanner.product.transition_summary?.deactivated_asset_units_count ??
                          0) > 0
                          ? `soft-archived ${actionBanner.product.transition_summary?.deactivated_asset_units_count} Asset Unit(s)`
                          : null,
                      ]
                        .filter(Boolean)
                        .join(" · ")
                    : [
                        (actionBanner.product.transition_summary
                          ?.deactivated_accessory_stock_count ?? 0) > 0
                          ? `soft-archived ${actionBanner.product.transition_summary?.deactivated_accessory_stock_count} Accessory Stock row(s)`
                          : null,
                        "ready to register serialized physical units in Asset Units",
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                </span>
              </>
            )}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {actionBanner.product.is_serialized ? (
              <>
                <Link
                  href={`/asset-units?item_code=${encodeURIComponent(actionBanner.product.item_code)}`}
                  className="rounded-md border border-emerald-300 bg-white px-3 py-1.5 text-xs font-medium text-emerald-800 hover:bg-emerald-100"
                >
                  View in Asset Units →
                </Link>
                <Link
                  href={`/asset-units?item_code=${encodeURIComponent(actionBanner.product.item_code)}&action=create`}
                  className="rounded-md bg-emerald-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-800"
                >
                  + Register Asset Unit
                </Link>
              </>
            ) : (
              <Link
                href={`/accessory-stock?item_code=${encodeURIComponent(actionBanner.product.item_code)}`}
                className="rounded-md bg-emerald-700 px-3 py-1.5 text-xs font-medium text-white hover:bg-emerald-800"
              >
                Open in Accessory Stock →
              </Link>
            )}
            <button
              type="button"
              onClick={() => setActionBanner(null)}
              aria-label="Dismiss notification"
              className="rounded px-2 py-1 text-xs text-emerald-700 hover:bg-emerald-100"
            >
              ✕
            </button>
          </div>
        </div>
      )}

      {/* Summary KPI cards */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">Active Products</p>
          <p className="mt-1 text-2xl font-semibold text-slate-900">{summary?.total ?? "—"}</p>
          <p className="mt-0.5 text-xs text-slate-500">
            Active: {summary?.active_count ?? "—"} · Archived: {summary?.inactive_count ?? "—"}
          </p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">Serialized Assets</p>
          <p className="mt-1 text-2xl font-semibold text-indigo-700">
            {summary?.by_product_type?.Asset ?? 0}
          </p>
          <p className="mt-0.5 text-xs text-slate-500">Tracked individually in Asset Units</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">Tracked Accessories</p>
          <p className="mt-1 text-2xl font-semibold text-sky-700">
            {summary?.by_product_type?.Accessories ?? 0}
          </p>
          <p className="mt-0.5 text-xs text-slate-500">Balanced across Collection Ref# rows</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">Categories</p>
          <p className="mt-1 text-2xl font-semibold text-slate-900">
            {summary?.categories.length ?? "—"}
          </p>
          <p className="mt-0.5 text-xs text-slate-500">Distinct catalog groups</p>
        </div>
      </div>

      {/* Filters */}
      <div className="rounded-xl border border-slate-200 bg-white p-4">
        <form
          onSubmit={handleSearchSubmit}
          className="grid grid-cols-1 gap-3 md:grid-cols-6 lg:grid-cols-12"
        >
          <div className="md:col-span-3 lg:col-span-4">
            <label className="mb-1 block text-xs font-medium text-slate-600">
              Search Code / Description
            </label>
            <div className="flex gap-2">
              <input
                type="text"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder="e.g. S64HCT, Generator, Hose..."
                className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm text-slate-900 focus:border-slate-500 focus:outline-none"
              />
              <button
                type="submit"
                className="rounded-md border border-slate-300 bg-slate-50 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-100"
              >
                Search
              </button>
            </div>
          </div>

          <div className="md:col-span-1 lg:col-span-2">
            <label className="mb-1 block text-xs font-medium text-slate-600">Product Type</label>
            <select
              value={productType}
              onChange={(e) => {
                setProductType(e.target.value as "" | ProductType);
                setPage(1);
              }}
              className="w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900"
            >
              <option value="">All Types</option>
              <option value="Asset">Asset</option>
              <option value="Accessories">Accessories</option>
            </select>
          </div>

          <div className="md:col-span-1 lg:col-span-2">
            <label className="mb-1 block text-xs font-medium text-slate-600">Serialized</label>
            <select
              value={serializedFilter}
              onChange={(e) => {
                setSerializedFilter(e.target.value as "" | "true" | "false");
                setPage(1);
              }}
              className="w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900"
            >
              <option value="">All</option>
              <option value="true">Serialized (True)</option>
              <option value="false">Non-Serialized (False)</option>
            </select>
          </div>

          <div className="md:col-span-1 lg:col-span-2">
            <label className="mb-1 block text-xs font-medium text-slate-600">Category</label>
            <select
              value={categoryFilter}
              onChange={(e) => {
                setCategoryFilter(e.target.value);
                setPage(1);
              }}
              className="w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900"
            >
              <option value="">All Categories</option>
              {(summary?.categories ?? []).map((cat) => (
                <option key={cat} value={cat}>
                  {cat}
                </option>
              ))}
            </select>
          </div>

          <div className="md:col-span-1 lg:col-span-2">
            <label className="mb-1 block text-xs font-medium text-slate-600">Status</label>
            <div className="flex gap-2">
              <select
                value={activeFilter}
                onChange={(e) => {
                  setActiveFilter(e.target.value as "" | "true" | "false");
                  setPage(1);
                }}
                className="w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900"
              >
                <option value="">All</option>
                <option value="true">Active</option>
                <option value="false">Inactive</option>
              </select>
              <button
                type="button"
                onClick={resetFilters}
                className="rounded-md border border-slate-200 px-2.5 py-1.5 text-xs text-slate-600 hover:bg-slate-100"
              >
                Reset
              </button>
            </div>
          </div>
        </form>
      </div>

      <ErrorBanner error={error} onRetry={refresh} />
      <ErrorBanner error={actionError} />

      {/* Table */}
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-3">ID</th>
                <th className="px-4 py-3">Item Code</th>
                <th className="px-4 py-3">Description</th>
                <th className="px-4 py-3">Type</th>
                <th className="px-4 py-3 text-right">Qty</th>
                <th className="px-4 py-3">UOM</th>
                <th className="px-4 py-3">Category</th>
                <th className="px-4 py-3">State</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {loading ? (
                <tr>
                  <td colSpan={9} className="px-4 py-10 text-center text-sm text-slate-500">
                    Loading products from PostgreSQL...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-4 py-10 text-center text-sm text-slate-500">
                    No products match the current filters.
                  </td>
                </tr>
              ) : (
                items.map((product) => (
                  <tr key={product.id} className="hover:bg-slate-50/70">
                    <td className="whitespace-nowrap px-4 py-3 font-mono text-xs text-slate-500">
                      #{product.id}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3">
                      <button
                        type="button"
                        onClick={() => openDetailModal(product)}
                        className="font-mono text-xs font-semibold text-slate-900 underline decoration-slate-300 underline-offset-2 hover:text-indigo-700"
                      >
                        {product.item_code}
                      </button>
                    </td>
                    <td
                      className="max-w-xs truncate px-4 py-3 text-slate-800"
                      title={product.description}
                    >
                      {product.description}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3">
                      <div className="flex items-center gap-1.5">
                        <StatusBadge
                          label={product.product_type}
                          tone={getProductTypeTone(product.product_type)}
                        />
                        {product.is_serialized && (
                          <span className="text-[11px] font-medium text-indigo-600">SN</span>
                        )}
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-right">
                      {renderProductQtyCell(product)}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-xs text-slate-600">
                      {product.uom}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-xs text-slate-600">
                      <div>{product.category ?? "—"}</div>
                      {product.sub_category && (
                        <div className="text-[11px] text-slate-400">{product.sub_category}</div>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3">
                      <StatusBadge
                        label={product.is_active ? "Active" : "Inactive"}
                        tone={product.is_active ? "emerald" : "slate"}
                      />
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-right text-xs">
                      <div className="inline-flex items-center gap-2">
                        {product.is_serialized ? (
                          <Link
                            href={`/asset-units?item_code=${encodeURIComponent(product.item_code)}&action=create`}
                            className="font-medium text-emerald-700 hover:text-emerald-900"
                            title="Register a serialized unit for this Asset"
                          >
                            + Unit
                          </Link>
                        ) : (
                          <Link
                            href={`/accessory-stock?item_code=${encodeURIComponent(product.item_code)}`}
                            className="font-medium text-sky-700 hover:text-sky-900"
                            title="View stock balance in Accessory Stock"
                          >
                            Stock
                          </Link>
                        )}
                        <button
                          type="button"
                          onClick={() => openDetailModal(product)}
                          className="font-medium text-slate-600 hover:text-slate-900"
                        >
                          View
                        </button>
                        <button
                          type="button"
                          onClick={() => openEditModal(product)}
                          className="font-medium text-indigo-600 hover:text-indigo-800"
                        >
                          Edit
                        </button>
                        {product.is_active && (
                          <button
                            type="button"
                            disabled={busyId === product.id}
                            onClick={() => handleSoftDelete(product)}
                            className="font-medium text-rose-600 hover:text-rose-800 disabled:opacity-50"
                          >
                            Deactivate
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
        <PaginationBar meta={meta} onPageChange={setPage} disabled={loading} />
      </div>

      {/* Create / Edit Modal */}
      <Modal
        open={formModalOpen}
        title={editingProduct ? `Edit Product #${editingProduct.id}` : "Create Product"}
        subtitle={
          editingProduct
            ? `Item Code: ${editingProduct.item_code}`
            : "Add a new Asset or Accessories SKU and optionally initialize its stock or units atomically."
        }
        onClose={() => setFormModalOpen(false)}
        maxWidthClass="max-w-2xl"
      >
        <form onSubmit={handleFormSubmit} className="space-y-4">
          <ErrorBanner error={formError} />

          {!editingProduct && (
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Item Code *
              </label>
              <input
                type="text"
                required
                maxLength={50}
                value={formState.item_code}
                onChange={(e) => setFormState({ ...formState, item_code: e.target.value })}
                placeholder="e.g. S64HCT or S-06GSK-NEW"
                className="w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-sm"
              />
            </div>
          )}

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">
              Description *
            </label>
            <input
              type="text"
              required
              maxLength={150}
              value={formState.description}
              onChange={(e) => setFormState({ ...formState, description: e.target.value })}
              placeholder="Catalog description"
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Product Type *
              </label>
              <select
                value={formState.product_type}
                onChange={(e) => {
                  const nextType = e.target.value as ProductType;
                  setConfirmTypeChange(false);
                  setServerNeedsConfirm(false);
                  setFormError(null);
                  setFormState({
                    ...formState,
                    product_type: nextType,
                    is_serialized: nextType === "Asset",
                    uom: !editingProduct
                      ? nextType === "Asset"
                        ? "Unit"
                        : "Pcs"
                      : formState.uom,
                  });
                }}
                className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                <option value="Asset">Asset</option>
                <option value="Accessories">Accessories</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">UOM *</label>
              <input
                type="text"
                required
                maxLength={20}
                value={formState.uom}
                onChange={(e) => setFormState({ ...formState, uom: e.target.value })}
                placeholder="Unit, Pcs, Mtr, Roll"
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Category</label>
              <input
                type="text"
                maxLength={50}
                value={formState.category}
                onChange={(e) => setFormState({ ...formState, category: e.target.value })}
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Sub Category</label>
              <input
                type="text"
                maxLength={50}
                value={formState.sub_category}
                onChange={(e) => setFormState({ ...formState, sub_category: e.target.value })}
                className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-6 pt-1">
            <label className="inline-flex items-center gap-2 text-sm text-slate-700">
              <input
                type="checkbox"
                disabled={isTypeTransition}
                checked={formState.is_serialized}
                onChange={(e) => setFormState({ ...formState, is_serialized: e.target.checked })}
                className="h-4 w-4 rounded border-slate-300 disabled:opacity-60"
              />
              Serialized (tracked in asset_units)
            </label>
            <label className="inline-flex items-center gap-2 text-sm text-slate-700">
              <input
                type="checkbox"
                checked={formState.is_active}
                onChange={(e) => setFormState({ ...formState, is_active: e.target.checked })}
                className="h-4 w-4 rounded border-slate-300"
              />
              Active
            </label>
          </div>

          {/* Edit Mode: Type Transition Impact & Confirmation */}
          {isTypeTransition && editingProduct && (
            <div className="space-y-2.5 rounded-lg border border-amber-200 bg-amber-50 p-4 text-xs text-amber-900">
              <p className="font-semibold">
                Product Type Transition: {editingProduct.product_type} → {formState.product_type}
              </p>
              {formState.product_type === "Accessories" ? (
                <ul className="list-disc space-y-1 pl-4 text-amber-800">
                  <li>
                    An active <code className="font-mono">accessory_stock</code> balance row (
                    <code className="font-mono">0.000 / OPEN</code>, or restored prior row) will be
                    initialized atomically so this item appears immediately on Accessory Stock.
                  </li>
                  <li>
                    {linkedUnitsCount > 0 ? (
                      <>
                        <strong>{linkedUnitsCount} active serialized unit(s)</strong> in{" "}
                        <code className="font-mono">asset_units</code> will be{" "}
                        <strong>soft-archived</strong> (<code className="font-mono">is_active = false</code>)
                        for auditability. (Blocked if any unit is currently{" "}
                        <code className="font-mono">DELIVERED</code>.)
                      </>
                    ) : (
                      "No active serialized asset units need archiving."
                    )}
                  </li>
                </ul>
              ) : (
                <ul className="list-disc space-y-1 pl-4 text-amber-800">
                  <li>
                    This product will be switched to serialized{" "}
                    <code className="font-mono">Asset</code> mode; register physical serial numbers
                    on <strong>Asset Units</strong> after saving.
                  </li>
                  <li>
                    {linkedStockCount > 0 ? (
                      <>
                        <strong>{linkedStockCount} active stock row(s)</strong> in{" "}
                        <code className="font-mono">accessory_stock</code> will be{" "}
                        <strong>soft-archived</strong> (<code className="font-mono">is_active = false</code>)
                        without hard deletion. (Blocked if any row has{" "}
                        <code className="font-mono">out_pass_qty &gt; 0</code>.)
                      </>
                    ) : (
                      "No active accessory stock rows need archiving."
                    )}
                  </li>
                </ul>
              )}

              {requiresTransitionConfirm && (
                <label className="mt-2 flex items-center gap-2 rounded-md border border-amber-300 bg-white px-3 py-2 font-medium text-amber-950">
                  <input
                    type="checkbox"
                    checked={confirmTypeChange}
                    onChange={(e) => setConfirmTypeChange(e.target.checked)}
                    className="h-4 w-4 rounded border-amber-400"
                  />
                  {formState.product_type === "Accessories"
                    ? `Confirm converting to Accessories and soft-archiving ${linkedUnitsCount || "active"} Asset Unit(s)`
                    : `Confirm converting to Asset and soft-archiving ${linkedStockCount || "active"} Accessory Stock row(s)`}
                </label>
              )}
            </div>
          )}

          {/* Accessories: Atomic Accessory Stock Initialization */}
          {!editingProduct &&
            formState.product_type === "Accessories" &&
            !formState.is_serialized && (
              <div className="space-y-3 rounded-lg border border-sky-200 bg-sky-50/50 p-4">
                <label className="flex items-center gap-2 text-xs font-semibold text-sky-900">
                  <input
                    type="checkbox"
                    checked={formState.initialize_stock}
                    onChange={(e) =>
                      setFormState({ ...formState, initialize_stock: e.target.checked })
                    }
                    className="h-4 w-4 rounded border-sky-300"
                  />
                  Auto-initialize stock balance row in Accessory Stock (same transaction)
                </label>

                {formState.initialize_stock && (
                  <>
                    <div className="grid grid-cols-2 gap-3">
                      <div>
                        <label className="mb-1 block text-xs font-medium text-slate-700">
                          Collection Ref# (optional)
                        </label>
                        <input
                          type="text"
                          maxLength={30}
                          value={formState.stock_collection_ref}
                          onChange={(e) =>
                            setFormState({ ...formState, stock_collection_ref: e.target.value })
                          }
                          placeholder="e.g. CO-001 (or leave blank)"
                          className="w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-xs"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-medium text-slate-700">
                          Initial Status
                        </label>
                        <select
                          value={formState.stock_status}
                          onChange={(e) =>
                            setFormState({
                              ...formState,
                              stock_status: e.target.value as AccessoryStockStatus,
                            })
                          }
                          className="w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
                        >
                          {ACCESSORY_STOCK_STATUSES.map((st) => (
                            <option key={st} value={st}>
                              {st}
                            </option>
                          ))}
                        </select>
                      </div>
                    </div>

                    <div className="grid grid-cols-3 gap-3">
                      <div>
                        <label className="mb-1 block text-xs font-medium text-slate-700">
                          Total Qty
                        </label>
                        <input
                          type="text"
                          inputMode="decimal"
                          value={formState.stock_total_qty}
                          onChange={(e) =>
                            setFormState({ ...formState, stock_total_qty: e.target.value })
                          }
                          className="w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-xs"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-medium text-slate-700">
                          Out Pass Qty
                        </label>
                        <input
                          type="text"
                          inputMode="decimal"
                          value={formState.stock_out_pass_qty}
                          onChange={(e) =>
                            setFormState({ ...formState, stock_out_pass_qty: e.target.value })
                          }
                          className="w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 font-mono text-xs"
                        />
                      </div>
                      <div>
                        <label className="mb-1 block text-xs font-medium text-slate-700">
                          Remaining (auto)
                        </label>
                        <input
                          type="text"
                          readOnly
                          value={
                            stockBalancePreview.valid
                              ? (stockBalancePreview.remainingQty ?? "0.000")
                              : "Invalid"
                          }
                          className={`w-full rounded-md border px-2.5 py-1.5 font-mono text-xs ${
                            stockBalancePreview.valid
                              ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                              : "border-rose-200 bg-rose-50 text-rose-700"
                          }`}
                        />
                      </div>
                    </div>
                    {!stockBalancePreview.valid && stockBalancePreview.error && (
                      <p className="text-xs font-medium text-rose-600">
                        {stockBalancePreview.error}
                      </p>
                    )}
                  </>
                )}
              </div>
            )}

          {/* Asset: Optional Atomic Initial Serialized Units */}
          {isCreateSerializedAsset && (
            <div className="space-y-3 rounded-lg border border-indigo-200 bg-indigo-50/40 p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <p className="text-xs font-semibold text-indigo-900">
                    Initial Serialized Asset Units (Optional)
                  </p>
                  <p className="text-[11px] text-indigo-700">
                    Register physical serial numbers now (atomic) or add them later in Asset Units.
                  </p>
                </div>
                <button
                  type="button"
                  onClick={addDraftUnitRow}
                  className="rounded-md border border-indigo-300 bg-white px-2.5 py-1 text-xs font-medium text-indigo-700 hover:bg-indigo-100"
                >
                  + Add Unit Row
                </button>
              </div>

              {formState.initial_units.length > 0 && (
                <div className="space-y-2">
                  {formState.initial_units.map((unit, idx) => (
                    <div
                      key={unit.key}
                      className="grid grid-cols-1 gap-2 rounded-md border border-indigo-100 bg-white p-2.5 sm:grid-cols-12"
                    >
                      <div className="sm:col-span-3">
                        <label className="mb-0.5 block text-[11px] font-medium text-slate-600">
                          Serial #{idx + 1} *
                        </label>
                        <input
                          type="text"
                          required
                          maxLength={50}
                          value={unit.serial_number}
                          onChange={(e) =>
                            updateDraftUnitRow(unit.key, { serial_number: e.target.value })
                          }
                          placeholder="Eqp Sl.No"
                          className="w-full rounded border border-slate-300 px-2 py-1 font-mono text-xs"
                        />
                      </div>
                      <div className="sm:col-span-4">
                        <label className="mb-0.5 block text-[11px] font-medium text-slate-600">
                          Unit Label
                        </label>
                        <input
                          type="text"
                          maxLength={150}
                          value={unit.unit_label}
                          onChange={(e) =>
                            updateDraftUnitRow(unit.key, { unit_label: e.target.value })
                          }
                          placeholder="Optional label"
                          className="w-full rounded border border-slate-300 px-2 py-1 text-xs"
                        />
                      </div>
                      <div className="sm:col-span-2">
                        <label className="mb-0.5 block text-[11px] font-medium text-slate-600">
                          Status
                        </label>
                        <select
                          value={unit.status}
                          onChange={(e) =>
                            updateDraftUnitRow(unit.key, {
                              status: e.target.value as AssetUnitStatus,
                            })
                          }
                          className="w-full rounded border border-slate-300 bg-white px-1.5 py-1 text-xs"
                        >
                          {ASSET_UNIT_STATUSES.map((st) => (
                            <option key={st} value={st}>
                              {st}
                            </option>
                          ))}
                        </select>
                      </div>
                      <div className="sm:col-span-2">
                        <label className="mb-0.5 block text-[11px] font-medium text-slate-600">
                          Col. Ref#
                        </label>
                        <input
                          type="text"
                          maxLength={30}
                          value={unit.current_collection_ref}
                          onChange={(e) =>
                            updateDraftUnitRow(unit.key, {
                              current_collection_ref: e.target.value,
                            })
                          }
                          placeholder="CO-001"
                          className="w-full rounded border border-slate-300 px-2 py-1 font-mono text-xs"
                        />
                      </div>
                      <div className="flex items-end justify-end sm:col-span-1">
                        <button
                          type="button"
                          onClick={() => removeDraftUnitRow(unit.key)}
                          aria-label="Remove unit row"
                          className="rounded px-2 py-1 text-xs font-medium text-rose-600 hover:bg-rose-50"
                        >
                          ✕
                        </button>
                      </div>
                    </div>
                  ))}
                </div>
              )}

              {draftSerialValidationError && (
                <p className="text-xs font-medium text-rose-600">{draftSerialValidationError}</p>
              )}
            </div>
          )}

          <div className="flex justify-end gap-2 border-t border-slate-200 pt-4">
            <button
              type="button"
              onClick={() => setFormModalOpen(false)}
              className="rounded-md border border-slate-300 px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={
                submitting ||
                (isCreateAccessoryWithStock && !stockBalancePreview.valid) ||
                Boolean(draftSerialValidationError) ||
                (requiresTransitionConfirm && !confirmTypeChange)
              }
              className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              {submitting ? "Saving..." : editingProduct ? "Save Changes" : "Create Product"}
            </button>
          </div>
        </form>
      </Modal>

      {/* Product Detail Modal */}
      <Modal
        open={detailModalOpen}
        title={selectedDetail ? `Product: ${selectedDetail.item_code}` : "Product Details"}
        subtitle={selectedDetail ? `Surrogate ID #${selectedDetail.id}` : undefined}
        onClose={() => setDetailModalOpen(false)}
      >
        {detailLoading ? (
          <p className="py-6 text-center text-sm text-slate-500">Loading product detail...</p>
        ) : detailError ? (
          <ErrorBanner error={detailError} />
        ) : selectedDetail ? (
          <div className="space-y-4 text-sm">
            <dl className="grid grid-cols-2 gap-3 rounded-lg border border-slate-200 bg-slate-50 p-4">
              <div>
                <dt className="text-xs text-slate-500">Description</dt>
                <dd className="mt-0.5 font-medium text-slate-900">{selectedDetail.description}</dd>
              </div>
              <div>
                <dt className="text-xs text-slate-500">Product Type</dt>
                <dd className="mt-0.5">
                  <StatusBadge
                    label={selectedDetail.product_type}
                    tone={getProductTypeTone(selectedDetail.product_type)}
                  />
                </dd>
              </div>
              <div>
                <dt className="text-xs text-slate-500">Serialized</dt>
                <dd className="mt-0.5 font-medium text-slate-900">
                  {selectedDetail.is_serialized ? "Yes (asset_units)" : "No (accessory_stock)"}
                </dd>
              </div>
              <div>
                <dt className="text-xs text-slate-500">UOM</dt>
                <dd className="mt-0.5 font-medium text-slate-900">{selectedDetail.uom}</dd>
              </div>
              <div>
                <dt className="text-xs text-slate-500">Category</dt>
                <dd className="mt-0.5 text-slate-800">{selectedDetail.category ?? "—"}</dd>
              </div>
              <div>
                <dt className="text-xs text-slate-500">Sub Category</dt>
                <dd className="mt-0.5 text-slate-800">{selectedDetail.sub_category ?? "—"}</dd>
              </div>
            </dl>

            {/* Live Derived Inventory Quantity Breakdown */}
            {selectedDetail.is_serialized ? (
              <div className="grid grid-cols-3 gap-3 rounded-lg border border-indigo-100 bg-indigo-50/50 p-3 text-center">
                <div>
                  <p className="text-[11px] font-medium uppercase text-indigo-700">Active Units</p>
                  <p className="mt-0.5 font-mono text-lg font-semibold text-indigo-900">
                    {selectedDetail.active_units_count}
                  </p>
                </div>
                <div>
                  <p className="text-[11px] font-medium uppercase text-emerald-700">Available</p>
                  <p className="mt-0.5 font-mono text-lg font-semibold text-emerald-700">
                    {selectedDetail.available_units_count}
                  </p>
                </div>
                <div>
                  <p className="text-[11px] font-medium uppercase text-amber-700">Delivered</p>
                  <p className="mt-0.5 font-mono text-lg font-semibold text-amber-700">
                    {selectedDetail.delivered_units_count}
                  </p>
                </div>
              </div>
            ) : (
              <div className="grid grid-cols-4 gap-3 rounded-lg border border-sky-100 bg-sky-50/50 p-3 text-center">
                <div>
                  <p className="text-[11px] font-medium uppercase text-slate-500">Stock Rows</p>
                  <p className="mt-0.5 font-mono text-lg font-semibold text-slate-900">
                    {selectedDetail.stock_rows_count}
                  </p>
                </div>
                <div>
                  <p className="text-[11px] font-medium uppercase text-slate-500">Total Qty</p>
                  <p className="mt-0.5 font-mono text-lg font-semibold text-slate-900">
                    {formatDisplayQty(selectedDetail.stock_total_qty)}
                  </p>
                </div>
                <div>
                  <p className="text-[11px] font-medium uppercase text-amber-700">Out Pass</p>
                  <p className="mt-0.5 font-mono text-lg font-semibold text-amber-700">
                    {formatDisplayQty(selectedDetail.stock_out_pass_qty)}
                  </p>
                </div>
                <div>
                  <p className="text-[11px] font-medium uppercase text-emerald-700">Remaining</p>
                  <p className="mt-0.5 font-mono text-lg font-semibold text-emerald-700">
                    {formatDisplayQty(selectedDetail.stock_remaining_qty)}
                  </p>
                </div>
              </div>
            )}

            <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-200 pt-3">
              <div className="flex flex-wrap gap-2">
                {selectedDetail.is_serialized ? (
                  <>
                    <Link
                      href={`/asset-units?item_code=${encodeURIComponent(selectedDetail.item_code)}`}
                      className="rounded-md border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-xs font-medium text-indigo-700 hover:bg-indigo-100"
                    >
                      View {selectedDetail.asset_unit_count} Serialized Unit(s) →
                    </Link>
                    <Link
                      href={`/asset-units?item_code=${encodeURIComponent(selectedDetail.item_code)}&action=create`}
                      className="rounded-md bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700"
                    >
                      + Register Unit
                    </Link>
                  </>
                ) : (
                  <Link
                    href={`/accessory-stock?item_code=${encodeURIComponent(selectedDetail.item_code)}`}
                    className="rounded-md border border-sky-200 bg-sky-50 px-3 py-1.5 text-xs font-medium text-sky-700 hover:bg-sky-100"
                  >
                    View {selectedDetail.accessory_stock_row_count} Stock Row(s) →
                  </Link>
                )}
              </div>
              <button
                type="button"
                onClick={() => setDetailModalOpen(false)}
                className="rounded-md border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
              >
                Close
              </button>
            </div>
          </div>
        ) : null}
      </Modal>
    </div>
  );
}
