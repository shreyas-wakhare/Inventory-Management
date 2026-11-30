"use client";

import { useSearchParams } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Modal } from "@/components/ui/modal";
import { PaginationBar } from "@/components/ui/pagination-bar";
import { getStockStatusTone, StatusBadge } from "@/components/ui/status-badge";
import { productsService, type Product } from "@/features/products";
import { computeAccessoryBalance, formatDisplayQty } from "@/lib/decimal";
import { emitInventoryChanged, subscribeInventoryChanged } from "@/lib/inventory-events";
import { useAccessoryStockData } from "../hooks/use-accessory-stock";
import { accessoryStockService } from "../services/accessory-stock.service";
import {
  ACCESSORY_STOCK_STATUSES,
  type AccessoryStock,
  type AccessoryStockCreatePayload,
  type AccessoryStockStatus,
  type AccessoryStockUpdatePayload,
  type ItemAccessoryStock,
} from "../types/accessory-stock.types";

interface StockFormState {
  item_code: string;
  collection_ref: string;
  total_qty: string;
  out_pass_qty: string;
  status: AccessoryStockStatus;
  is_active: boolean;
}

const INITIAL_FORM: StockFormState = {
  item_code: "",
  collection_ref: "",
  total_qty: "0.000",
  out_pass_qty: "0.000",
  status: "OPEN",
  is_active: true,
};

export function AccessoryStockView() {
  const searchParams = useSearchParams();
  const initialItemCode = searchParams.get("item_code") ?? "";

  const [page, setPage] = useState(1);
  const [pageSize] = useState(25);
  const [itemCodeFilter, setItemCodeFilter] = useState(initialItemCode);
  const [collectionRefFilter, setCollectionRefFilter] = useState("");
  const [statusFilter, setStatusFilter] = useState<"" | AccessoryStockStatus>("");
  const [activeFilter, setActiveFilter] = useState<"" | "true" | "false">("true");
  const [searchInput, setSearchInput] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");

  // Load active non-serialized Accessories products for creation dropdown
  const [accessoryProducts, setAccessoryProducts] = useState<Product[]>([]);
  const [productsTick, setProductsTick] = useState(0);
  useEffect(() => subscribeInventoryChanged("products", () => setProductsTick((t) => t + 1)), []);
  useEffect(() => {
    const controller = new AbortController();
    productsService
      .list({ is_serialized: false, is_active: true, page: 1, page_size: 100 }, controller.signal)
      .then((res) => setAccessoryProducts(res.items))
      .catch(() => {
        // Non-blocking dropdown fetch
      });
    return () => controller.abort();
  }, [productsTick]);

  const { items, meta, summary, loading, error, refresh } = useAccessoryStockData({
    page,
    page_size: pageSize,
    item_code: itemCodeFilter.trim() || undefined,
    collection_ref: collectionRefFilter.trim() || undefined,
    status: statusFilter || undefined,
    is_active: activeFilter === "" ? undefined : activeFilter === "true",
    search: appliedSearch || undefined,
  });

  // Create / Edit modal state
  const [formModalOpen, setFormModalOpen] = useState(false);
  const [editingRow, setEditingRow] = useState<AccessoryStock | null>(null);
  const [formState, setFormState] = useState<StockFormState>(INITIAL_FORM);
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<unknown>(null);

  // Per-item breakdown modal state (shows all collection_ref rows for one item_code)
  const [breakdownModalOpen, setBreakdownModalOpen] = useState(false);
  const [breakdownLoading, setBreakdownLoading] = useState(false);
  const [breakdownError, setBreakdownError] = useState<unknown>(null);
  const [breakdownData, setBreakdownData] = useState<ItemAccessoryStock | null>(null);

  const [actionError, setActionError] = useState<unknown>(null);
  const [busyId, setBusyId] = useState<number | null>(null);

  const balancePreview = computeAccessoryBalance(formState.total_qty, formState.out_pass_qty);

  function openCreateModal() {
    setEditingRow(null);
    setFormState({
      ...INITIAL_FORM,
      item_code: itemCodeFilter || accessoryProducts[0]?.item_code || "",
    });
    setFormError(null);
    setFormModalOpen(true);
  }

  function openEditModal(row: AccessoryStock) {
    setEditingRow(row);
    setFormState({
      item_code: row.item_code,
      collection_ref: row.collection_ref ?? "",
      total_qty: row.total_qty,
      out_pass_qty: row.out_pass_qty,
      status: row.status,
      is_active: row.is_active,
    });
    setFormError(null);
    setFormModalOpen(true);
  }

  async function openItemBreakdown(itemCode: string) {
    setBreakdownModalOpen(true);
    setBreakdownLoading(true);
    setBreakdownError(null);
    setBreakdownData(null);
    try {
      const res = await accessoryStockService.getByItemCode(itemCode);
      setBreakdownData(res.data);
    } catch (err: unknown) {
      setBreakdownError(err);
    } finally {
      setBreakdownLoading(false);
    }
  }

  async function handleFormSubmit(event: FormEvent) {
    event.preventDefault();
    if (!balancePreview.valid || !balancePreview.totalQty || !balancePreview.outPassQty) {
      setFormError(new Error(balancePreview.error ?? "Invalid quantities."));
      return;
    }

    setSubmitting(true);
    setFormError(null);

    try {
      if (editingRow) {
        const payload: AccessoryStockUpdatePayload = {
          collection_ref: formState.collection_ref.trim() || null,
          total_qty: balancePreview.totalQty,
          out_pass_qty: balancePreview.outPassQty,
          remaining_qty: balancePreview.remainingQty,
          status: formState.status,
          is_active: formState.is_active,
        };
        await accessoryStockService.update(editingRow.id, payload);
      } else {
        const payload: AccessoryStockCreatePayload = {
          item_code: formState.item_code.trim(),
          collection_ref: formState.collection_ref.trim() || null,
          total_qty: balancePreview.totalQty,
          out_pass_qty: balancePreview.outPassQty,
          remaining_qty: balancePreview.remainingQty,
          status: formState.status,
          is_active: formState.is_active,
        };
        await accessoryStockService.create(payload);
      }
      setFormModalOpen(false);
      emitInventoryChanged(["accessory-stock", "products"]);
      refresh();
    } catch (err: unknown) {
      setFormError(err);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSoftDelete(row: AccessoryStock) {
    const refLabel = row.collection_ref ? ` (${row.collection_ref})` : "";
    if (!window.confirm(`Deactivate stock row #${row.id} for "${row.item_code}"${refLabel}?`)) {
      return;
    }
    setActionError(null);
    setBusyId(row.id);
    try {
      await accessoryStockService.softDelete(row.id);
      emitInventoryChanged(["accessory-stock", "products"]);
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
    setItemCodeFilter("");
    setCollectionRefFilter("");
    setStatusFilter("");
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
            Accessory Stock Balances
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Collection-scoped stock rows (<code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs">accessory_stock</code>). Click any{" "}
            <span className="font-medium text-slate-800">Item Code</span> to inspect combined totals
            across multiple <code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs">collection_ref</code> entries.
          </p>
        </div>
        <button
          type="button"
          onClick={openCreateModal}
          className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white shadow-sm hover:bg-slate-800"
        >
          + Add Stock Row
        </button>
      </header>

      {/* Summary KPI cards */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">Active Rows / SKUs</p>
          <p className="mt-1 text-2xl font-semibold text-slate-900">
            {summary ? `${summary.row_count} / ${summary.unique_item_codes}` : "—"}
          </p>
          <p className="mt-0.5 text-xs text-slate-500">
            Open: {summary?.by_status?.OPEN ?? 0} · Closed: {summary?.by_status?.CLOSED ?? 0}
          </p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">Total Qty</p>
          <p className="mt-1 font-mono text-2xl font-semibold text-slate-900">
            {summary ? formatDisplayQty(summary.total_qty) : "—"}
          </p>
          <p className="mt-0.5 text-xs text-slate-500">Exact NUMERIC(12, 3)</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">Out Pass Qty</p>
          <p className="mt-1 font-mono text-2xl font-semibold text-amber-700">
            {summary ? formatDisplayQty(summary.out_pass_qty) : "—"}
          </p>
          <p className="mt-0.5 text-xs text-slate-500">Dispatched from stock</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">Remaining Qty</p>
          <p className="mt-1 font-mono text-2xl font-semibold text-emerald-700">
            {summary ? formatDisplayQty(summary.remaining_qty) : "—"}
          </p>
          <p className="mt-0.5 text-xs text-slate-500">Total − Out Pass</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">Active Rows</p>
          <p className="mt-1 text-2xl font-semibold text-slate-900">
            {summary?.active_row_count ?? "—"}
          </p>
          <p className="mt-0.5 text-xs text-slate-500">
            Inactive: {summary?.inactive_row_count ?? "—"}
          </p>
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
              Search Item Code / Ref / Description
            </label>
            <div className="flex gap-2">
              <input
                type="text"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder="e.g. X-2400LED-FL, Gasket, CO-001..."
                className="w-full rounded-md border border-slate-300 px-3 py-1.5 text-sm text-slate-900"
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
            <label className="mb-1 block text-xs font-medium text-slate-600">
              Exact Item Code
            </label>
            <input
              type="text"
              value={itemCodeFilter}
              onChange={(e) => {
                setItemCodeFilter(e.target.value);
                setPage(1);
              }}
              placeholder="e.g. S-08GSK3MM-#150"
              className="w-full rounded-md border border-slate-300 px-2.5 py-1.5 font-mono text-xs text-slate-900"
            />
          </div>

          <div className="md:col-span-1 lg:col-span-2">
            <label className="mb-1 block text-xs font-medium text-slate-600">
              Collection Ref#
            </label>
            <input
              type="text"
              value={collectionRefFilter}
              onChange={(e) => {
                setCollectionRefFilter(e.target.value);
                setPage(1);
              }}
              placeholder="e.g. CO-001"
              className="w-full rounded-md border border-slate-300 px-2.5 py-1.5 font-mono text-xs text-slate-900"
            />
          </div>

          <div className="md:col-span-1 lg:col-span-2">
            <label className="mb-1 block text-xs font-medium text-slate-600">Row Status</label>
            <select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value as "" | AccessoryStockStatus);
                setPage(1);
              }}
              className="w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900"
            >
              <option value="">All</option>
              {ACCESSORY_STOCK_STATUSES.map((st) => (
                <option key={st} value={st}>
                  {st}
                </option>
              ))}
            </select>
          </div>

          <div className="md:col-span-1 lg:col-span-2">
            <label className="mb-1 block text-xs font-medium text-slate-600">State</label>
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
                <th className="px-4 py-3">Collection Ref#</th>
                <th className="px-4 py-3 text-right">Total</th>
                <th className="px-4 py-3 text-right">Out Pass</th>
                <th className="px-4 py-3 text-right">Remaining</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {loading ? (
                <tr>
                  <td colSpan={9} className="px-4 py-10 text-center text-sm text-slate-500">
                    Loading accessory stock balances...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={9} className="px-4 py-10 text-center text-sm text-slate-500">
                    No accessory stock rows match the current filters.
                  </td>
                </tr>
              ) : (
                items.map((row) => (
                  <tr key={row.id} className="hover:bg-slate-50/70">
                    <td className="whitespace-nowrap px-4 py-3 font-mono text-xs text-slate-500">
                      #{row.id}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3">
                      <button
                        type="button"
                        onClick={() => openItemBreakdown(row.item_code)}
                        className="font-mono text-xs font-semibold text-sky-700 underline decoration-sky-300 underline-offset-2 hover:text-sky-900"
                        title="View all collection_ref rows & combined total for this item_code"
                      >
                        {row.item_code}
                      </button>
                    </td>
                    <td className="max-w-xs truncate px-4 py-3 text-slate-800" title={row.product_description ?? undefined}>
                      <div>{row.product_description ?? "—"}</div>
                      <div className="text-[11px] text-slate-400">
                        {row.product_uom ?? ""}
                        {row.product_category ? ` · ${row.product_category}` : ""}
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 font-mono text-xs text-slate-700">
                      {row.collection_ref ?? "—"}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-right font-mono text-xs text-slate-900">
                      {formatDisplayQty(row.total_qty)}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-right font-mono text-xs text-amber-700">
                      {formatDisplayQty(row.out_pass_qty)}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-right font-mono text-xs font-semibold text-emerald-700">
                      {formatDisplayQty(row.remaining_qty)}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3">
                      <div className="flex items-center gap-1.5">
                        <StatusBadge label={row.status} tone={getStockStatusTone(row.status)} />
                        {!row.is_active && <StatusBadge label="Inactive" tone="rose" />}
                      </div>
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-right text-xs">
                      <div className="inline-flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => openItemBreakdown(row.item_code)}
                          className="font-medium text-slate-600 hover:text-slate-900"
                        >
                          SKU Rows
                        </button>
                        <button
                          type="button"
                          onClick={() => openEditModal(row)}
                          className="font-medium text-indigo-600 hover:text-indigo-800"
                        >
                          Edit
                        </button>
                        {row.is_active && (
                          <button
                            type="button"
                            disabled={busyId === row.id}
                            onClick={() => handleSoftDelete(row)}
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

      {/* Create / Edit Stock Row Modal */}
      <Modal
        open={formModalOpen}
        title={editingRow ? `Edit Stock Row #${editingRow.id}` : "Add Accessory Stock Row"}
        subtitle={
          editingRow
            ? `Item Code: ${editingRow.item_code} · Enforces remaining_qty = total_qty - out_pass_qty`
            : "Multiple rows per item_code are supported across distinct Collection Ref# entries."
        }
        onClose={() => setFormModalOpen(false)}
      >
        <form onSubmit={handleFormSubmit} className="space-y-4">
          <ErrorBanner error={formError} />

          {!editingRow && (
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Accessory Product (item_code) *
              </label>
              <select
                required
                value={formState.item_code}
                onChange={(e) => setFormState({ ...formState, item_code: e.target.value })}
                className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                <option value="" disabled>
                  Select an Accessories item_code...
                </option>
                {accessoryProducts.map((p) => (
                  <option key={p.item_code} value={p.item_code}>
                    {p.item_code} — {p.description} ({p.uom})
                  </option>
                ))}
              </select>
            </div>
          )}

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Collection Ref#
              </label>
              <input
                type="text"
                maxLength={30}
                value={formState.collection_ref}
                onChange={(e) => setFormState({ ...formState, collection_ref: e.target.value })}
                placeholder="e.g. CO-001"
                className="w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Status *</label>
              <select
                value={formState.status}
                onChange={(e) =>
                  setFormState({ ...formState, status: e.target.value as AccessoryStockStatus })
                }
                className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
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
              <label className="mb-1 block text-xs font-medium text-slate-700">Total Qty *</label>
              <input
                type="text"
                inputMode="decimal"
                required
                value={formState.total_qty}
                onChange={(e) => setFormState({ ...formState, total_qty: e.target.value })}
                className="w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Out Pass Qty *
              </label>
              <input
                type="text"
                inputMode="decimal"
                required
                value={formState.out_pass_qty}
                onChange={(e) => setFormState({ ...formState, out_pass_qty: e.target.value })}
                className="w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-sm"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Remaining Qty (auto)
              </label>
              <input
                type="text"
                readOnly
                value={balancePreview.valid ? (balancePreview.remainingQty ?? "") : "Invalid"}
                className={`w-full rounded-md border px-3 py-2 font-mono text-sm ${
                  balancePreview.valid
                    ? "border-emerald-200 bg-emerald-50 text-emerald-800"
                    : "border-rose-200 bg-rose-50 text-rose-700"
                }`}
              />
            </div>
          </div>

          {!balancePreview.valid && balancePreview.error && (
            <p className="text-xs font-medium text-rose-600">{balancePreview.error}</p>
          )}

          <label className="inline-flex items-center gap-2 pt-1 text-sm text-slate-700">
            <input
              type="checkbox"
              checked={formState.is_active}
              onChange={(e) => setFormState({ ...formState, is_active: e.target.checked })}
              className="h-4 w-4 rounded border-slate-300"
            />
            Active
          </label>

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
              disabled={submitting || !balancePreview.valid}
              className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              {submitting ? "Saving..." : editingRow ? "Save Changes" : "Add Stock Row"}
            </button>
          </div>
        </form>
      </Modal>

      {/* Multi-Collection-Ref Breakdown Modal (`GET /api/v1/accessory-stock/by-item/{item_code}`) */}
      <Modal
        open={breakdownModalOpen}
        title={breakdownData ? `Stock Breakdown: ${breakdownData.item_code}` : "SKU Stock Breakdown"}
        subtitle={
          breakdownData
            ? `${breakdownData.product_description} (${breakdownData.product_uom})`
            : undefined
        }
        onClose={() => setBreakdownModalOpen(false)}
        maxWidthClass="max-w-2xl"
      >
        {breakdownLoading ? (
          <p className="py-6 text-center text-sm text-slate-500">
            Loading all collection_ref rows...
          </p>
        ) : breakdownError ? (
          <ErrorBanner error={breakdownError} />
        ) : breakdownData ? (
          <div className="space-y-4">
            <div className="grid grid-cols-4 gap-3 rounded-lg border border-slate-200 bg-slate-50 p-3 text-center">
              <div>
                <p className="text-[11px] font-medium uppercase text-slate-500">Rows</p>
                <p className="mt-0.5 font-mono text-lg font-semibold text-slate-900">
                  {breakdownData.row_count}
                </p>
              </div>
              <div>
                <p className="text-[11px] font-medium uppercase text-slate-500">Total</p>
                <p className="mt-0.5 font-mono text-lg font-semibold text-slate-900">
                  {formatDisplayQty(breakdownData.total_qty)}
                </p>
              </div>
              <div>
                <p className="text-[11px] font-medium uppercase text-slate-500">Out Pass</p>
                <p className="mt-0.5 font-mono text-lg font-semibold text-amber-700">
                  {formatDisplayQty(breakdownData.out_pass_qty)}
                </p>
              </div>
              <div>
                <p className="text-[11px] font-medium uppercase text-slate-500">Remaining</p>
                <p className="mt-0.5 font-mono text-lg font-semibold text-emerald-700">
                  {formatDisplayQty(breakdownData.remaining_qty)}
                </p>
              </div>
            </div>

            <div className="overflow-x-auto rounded-lg border border-slate-200">
              <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                <thead className="bg-slate-50 font-semibold uppercase text-slate-500">
                  <tr>
                    <th className="px-3 py-2">Row ID</th>
                    <th className="px-3 py-2">Collection Ref#</th>
                    <th className="px-3 py-2 text-right">Total</th>
                    <th className="px-3 py-2 text-right">Out Pass</th>
                    <th className="px-3 py-2 text-right">Remaining</th>
                    <th className="px-3 py-2">Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 bg-white">
                  {breakdownData.rows.map((r) => (
                    <tr key={r.id}>
                      <td className="px-3 py-2 font-mono text-slate-500">#{r.id}</td>
                      <td className="px-3 py-2 font-mono font-medium text-slate-900">
                        {r.collection_ref ?? "—"}
                      </td>
                      <td className="px-3 py-2 text-right font-mono">
                        {formatDisplayQty(r.total_qty)}
                      </td>
                      <td className="px-3 py-2 text-right font-mono text-amber-700">
                        {formatDisplayQty(r.out_pass_qty)}
                      </td>
                      <td className="px-3 py-2 text-right font-mono font-semibold text-emerald-700">
                        {formatDisplayQty(r.remaining_qty)}
                      </td>
                      <td className="px-3 py-2">
                        <StatusBadge label={r.status} tone={getStockStatusTone(r.status)} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="flex justify-end">
              <button
                type="button"
                onClick={() => setBreakdownModalOpen(false)}
                className="rounded-md border border-slate-300 px-4 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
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
