"use client";

import { useSearchParams } from "next/navigation";
import { useEffect, useState, type FormEvent } from "react";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Modal } from "@/components/ui/modal";
import { PaginationBar } from "@/components/ui/pagination-bar";
import { getAssetStatusTone, StatusBadge } from "@/components/ui/status-badge";
import { productsService, type Product } from "@/features/products";
import { emitInventoryChanged, subscribeInventoryChanged } from "@/lib/inventory-events";
import { useAssetUnitsData } from "../hooks/use-asset-units";
import { assetUnitsService } from "../services/asset-units.service";
import {
  ASSET_UNIT_STATUSES,
  type AssetUnit,
  type AssetUnitCreatePayload,
  type AssetUnitStatus,
  type AssetUnitUpdatePayload,
} from "../types/asset-units.types";

interface UnitFormState {
  item_code: string;
  serial_number: string;
  unit_label: string;
  status: AssetUnitStatus;
  current_collection_ref: string;
  is_active: boolean;
}

const INITIAL_FORM: UnitFormState = {
  item_code: "",
  serial_number: "",
  unit_label: "",
  status: "AVAILABLE",
  current_collection_ref: "",
  is_active: true,
};

export function AssetUnitsView() {
  const searchParams = useSearchParams();
  const initialItemCode = searchParams.get("item_code") ?? "";
  const shouldOpenCreate = searchParams.get("action") === "create";

  const [page, setPage] = useState(1);
  const [pageSize] = useState(25);
  const [itemCodeFilter, setItemCodeFilter] = useState(initialItemCode);
  const [statusFilter, setStatusFilter] = useState<"" | AssetUnitStatus>("");
  const [collectionRefFilter, setCollectionRefFilter] = useState("");
  const [activeFilter, setActiveFilter] = useState<"" | "true" | "false">("true");
  const [searchInput, setSearchInput] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");

  // Load active serialized Asset products for dropdown filtering & creation
  const [assetProducts, setAssetProducts] = useState<Product[]>([]);
  const [productsTick, setProductsTick] = useState(0);
  useEffect(() => subscribeInventoryChanged("products", () => setProductsTick((t) => t + 1)), []);
  useEffect(() => {
    const controller = new AbortController();
    productsService
      .list({ is_serialized: true, is_active: true, page: 1, page_size: 100 }, controller.signal)
      .then((res) => setAssetProducts(res.items))
      .catch(() => {
        // Non-blocking dropdown load; table error banner handles API failure
      });
    return () => controller.abort();
  }, [productsTick]);

  const { items, meta, summary, loading, error, refresh } = useAssetUnitsData({
    page,
    page_size: pageSize,
    item_code: itemCodeFilter || undefined,
    status: statusFilter || undefined,
    current_collection_ref: collectionRefFilter.trim() || undefined,
    is_active: activeFilter === "" ? undefined : activeFilter === "true",
    search: appliedSearch || undefined,
  });

  const [formModalOpen, setFormModalOpen] = useState(shouldOpenCreate);
  const [editingUnit, setEditingUnit] = useState<AssetUnit | null>(null);
  const [formState, setFormState] = useState<UnitFormState>({
    ...INITIAL_FORM,
    item_code: initialItemCode,
  });
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<unknown>(null);
  const [actionError, setActionError] = useState<unknown>(null);
  const [busyId, setBusyId] = useState<number | null>(null);

  function openCreateModal() {
    setEditingUnit(null);
    setFormState({
      ...INITIAL_FORM,
      item_code: itemCodeFilter || assetProducts[0]?.item_code || "",
    });
    setFormError(null);
    setFormModalOpen(true);
  }

  function openEditModal(unit: AssetUnit) {
    setEditingUnit(unit);
    setFormState({
      item_code: unit.item_code,
      serial_number: unit.serial_number,
      unit_label: unit.unit_label ?? "",
      status: unit.status,
      current_collection_ref: unit.current_collection_ref ?? "",
      is_active: unit.is_active,
    });
    setFormError(null);
    setFormModalOpen(true);
  }

  async function handleFormSubmit(event: FormEvent) {
    event.preventDefault();
    setSubmitting(true);
    setFormError(null);

    try {
      if (editingUnit) {
        const payload: AssetUnitUpdatePayload = {
          unit_label: formState.unit_label.trim() || null,
          status: formState.status,
          current_collection_ref: formState.current_collection_ref.trim() || null,
          is_active: formState.is_active,
        };
        await assetUnitsService.update(editingUnit.id, payload);
      } else {
        const payload: AssetUnitCreatePayload = {
          item_code: formState.item_code.trim(),
          serial_number: formState.serial_number.trim(),
          unit_label: formState.unit_label.trim() || null,
          status: formState.status,
          current_collection_ref: formState.current_collection_ref.trim() || null,
          is_active: formState.is_active,
        };
        await assetUnitsService.create(payload);
      }
      setFormModalOpen(false);
      emitInventoryChanged(["asset-units", "products"]);
      refresh();
    } catch (err: unknown) {
      setFormError(err);
    } finally {
      setSubmitting(false);
    }
  }

  async function handleSoftDelete(unit: AssetUnit) {
    if (!window.confirm(`Deactivate asset unit "${unit.serial_number}"? (Soft delete)`)) {
      return;
    }
    setActionError(null);
    setBusyId(unit.id);
    try {
      await assetUnitsService.softDelete(unit.id);
      emitInventoryChanged(["asset-units", "products"]);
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
    setStatusFilter("");
    setCollectionRefFilter("");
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
            Serialized Asset Units
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Physical equipment serial numbers (<code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs">asset_units</code>) linked to serialized{" "}
            <code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs">products.item_code</code>.
          </p>
        </div>
        <button
          type="button"
          onClick={openCreateModal}
          className="rounded-lg bg-slate-900 px-4 py-2 text-sm font-medium text-white shadow-sm hover:bg-slate-800"
        >
          + Register Asset Unit
        </button>
      </header>

      {/* Summary KPI cards */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">Active Units</p>
          <p className="mt-1 text-2xl font-semibold text-slate-900">{summary?.total ?? "—"}</p>
          <p className="mt-0.5 text-xs text-slate-500">
            Across {summary?.unique_item_codes ?? "—"} Asset SKUs
            {summary && summary.inactive_count > 0 ? ` · ${summary.inactive_count} archived` : ""}
          </p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">Available</p>
          <p className="mt-1 text-2xl font-semibold text-emerald-700">
            {summary?.by_status?.AVAILABLE ?? 0}
          </p>
          <p className="mt-0.5 text-xs text-slate-500">Ready in yard/store</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">Delivered</p>
          <p className="mt-1 text-2xl font-semibold text-amber-700">
            {summary?.by_status?.DELIVERED ?? 0}
          </p>
          <p className="mt-0.5 text-xs text-slate-500">Currently on site</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">Returned / Maint.</p>
          <p className="mt-1 text-2xl font-semibold text-slate-900">
            {(summary?.by_status?.RETURNED ?? 0) + (summary?.by_status?.MAINTENANCE ?? 0)}
          </p>
          <p className="mt-0.5 text-xs text-slate-500">
            Ret: {summary?.by_status?.RETURNED ?? 0} · Maint: {summary?.by_status?.MAINTENANCE ?? 0}
          </p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">With Collection Ref#</p>
          <p className="mt-1 text-2xl font-semibold text-indigo-700">
            {summary?.with_collection_ref_count ?? "—"}
          </p>
          <p className="mt-0.5 text-xs text-slate-500">Linked to CO ref</p>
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
              Search Serial / Label / Code
            </label>
            <div className="flex gap-2">
              <input
                type="text"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder="e.g. X-630BFM-01H, S64HCT-04P..."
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
            <label className="mb-1 block text-xs font-medium text-slate-600">Asset Item Code</label>
            <select
              value={itemCodeFilter}
              onChange={(e) => {
                setItemCodeFilter(e.target.value);
                setPage(1);
              }}
              className="w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900"
            >
              <option value="">All Asset SKUs</option>
              {assetProducts.map((p) => (
                <option key={p.item_code} value={p.item_code}>
                  {p.item_code}
                </option>
              ))}
            </select>
          </div>

          <div className="md:col-span-1 lg:col-span-2">
            <label className="mb-1 block text-xs font-medium text-slate-600">Status</label>
            <select
              value={statusFilter}
              onChange={(e) => {
                setStatusFilter(e.target.value as "" | AssetUnitStatus);
                setPage(1);
              }}
              className="w-full rounded-md border border-slate-300 bg-white px-2.5 py-1.5 text-sm text-slate-900"
            >
              <option value="">All Statuses</option>
              {ASSET_UNIT_STATUSES.map((st) => (
                <option key={st} value={st}>
                  {st}
                </option>
              ))}
            </select>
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
              className="w-full rounded-md border border-slate-300 px-2.5 py-1.5 text-sm text-slate-900"
            />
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
                <th className="px-4 py-3">Serial Number</th>
                <th className="px-4 py-3">Item Code</th>
                <th className="px-4 py-3">Unit Label / Catalog</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Collection Ref#</th>
                <th className="px-4 py-3">State</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 bg-white">
              {loading ? (
                <tr>
                  <td colSpan={8} className="px-4 py-10 text-center text-sm text-slate-500">
                    Loading serialized asset units...
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-4 py-10 text-center text-sm text-slate-500">
                    No asset units match the current filters.
                  </td>
                </tr>
              ) : (
                items.map((unit) => (
                  <tr key={unit.id} className="hover:bg-slate-50/70">
                    <td className="whitespace-nowrap px-4 py-3 font-mono text-xs text-slate-500">
                      #{unit.id}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 font-mono text-xs font-semibold text-slate-900">
                      {unit.serial_number}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 font-mono text-xs text-indigo-700">
                      {unit.item_code}
                    </td>
                    <td className="px-4 py-3">
                      <div className="text-slate-900">
                        {unit.unit_label ?? unit.product_description ?? "—"}
                      </div>
                      {unit.product_category && (
                        <div className="text-[11px] text-slate-400">
                          {unit.product_category}
                          {unit.product_sub_category ? ` · ${unit.product_sub_category}` : ""}
                        </div>
                      )}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3">
                      <StatusBadge label={unit.status} tone={getAssetStatusTone(unit.status)} />
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 font-mono text-xs text-slate-700">
                      {unit.current_collection_ref ?? "—"}
                    </td>
                    <td className="whitespace-nowrap px-4 py-3">
                      <StatusBadge
                        label={unit.is_active ? "Active" : "Inactive"}
                        tone={unit.is_active ? "emerald" : "slate"}
                      />
                    </td>
                    <td className="whitespace-nowrap px-4 py-3 text-right text-xs">
                      <div className="inline-flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() => openEditModal(unit)}
                          className="font-medium text-indigo-600 hover:text-indigo-800"
                        >
                          Edit
                        </button>
                        {unit.is_active && (
                          <button
                            type="button"
                            disabled={busyId === unit.id}
                            onClick={() => handleSoftDelete(unit)}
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
        title={editingUnit ? `Edit Asset Unit #${editingUnit.id}` : "Register Serialized Asset Unit"}
        subtitle={
          editingUnit
            ? `Serial: ${editingUnit.serial_number} (${editingUnit.item_code})`
            : "Link a unique physical serial number to an existing serialized Asset product."
        }
        onClose={() => setFormModalOpen(false)}
      >
        <form onSubmit={handleFormSubmit} className="space-y-4">
          <ErrorBanner error={formError} />

          {!editingUnit && (
            <>
              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Parent Serialized Asset (item_code) *
                </label>
                <select
                  required
                  value={formState.item_code}
                  onChange={(e) => setFormState({ ...formState, item_code: e.target.value })}
                  className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
                >
                  <option value="" disabled>
                    Select an Asset item_code...
                  </option>
                  {assetProducts.map((p) => (
                    <option key={p.item_code} value={p.item_code}>
                      {p.item_code} — {p.description}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <label className="mb-1 block text-xs font-medium text-slate-700">
                  Serial Number (Eqp Sl.No) *
                </label>
                <input
                  type="text"
                  required
                  maxLength={50}
                  value={formState.serial_number}
                  onChange={(e) => setFormState({ ...formState, serial_number: e.target.value })}
                  placeholder="e.g. S64HCT-05P"
                  className="w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-sm"
                />
              </div>
            </>
          )}

          <div>
            <label className="mb-1 block text-xs font-medium text-slate-700">Unit Label</label>
            <input
              type="text"
              maxLength={150}
              value={formState.unit_label}
              onChange={(e) => setFormState({ ...formState, unit_label: e.target.value })}
              placeholder="e.g. PP64C14 Pioneer Pump-5"
              className="w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">Status *</label>
              <select
                value={formState.status}
                onChange={(e) =>
                  setFormState({ ...formState, status: e.target.value as AssetUnitStatus })
                }
                className="w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-sm"
              >
                {ASSET_UNIT_STATUSES.map((st) => (
                  <option key={st} value={st}>
                    {st}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs font-medium text-slate-700">
                Collection Ref#
              </label>
              <input
                type="text"
                maxLength={30}
                value={formState.current_collection_ref}
                onChange={(e) =>
                  setFormState({ ...formState, current_collection_ref: e.target.value })
                }
                placeholder="e.g. CO-001"
                className="w-full rounded-md border border-slate-300 px-3 py-2 font-mono text-sm"
              />
            </div>
          </div>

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
              disabled={submitting}
              className="rounded-md bg-slate-900 px-4 py-2 text-sm font-medium text-white hover:bg-slate-800 disabled:opacity-50"
            >
              {submitting ? "Saving..." : editingUnit ? "Save Changes" : "Register Unit"}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
