"use client";

import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Modal } from "@/components/ui/modal";
import { StatusBadge } from "@/components/ui/status-badge";
import {
  accessoryStockService,
  type AccessoryStock,
} from "@/features/accessory-stock";
import { assetUnitsService, type AssetUnit } from "@/features/asset-units";
import {
  formatDisplayQty,
  formatMilliToDecimal,
  parseDecimalToMilli,
} from "@/lib/decimal";
import { emitInventoryChanged } from "@/lib/inventory-events";
import { deliveryOrdersService } from "../services/orders.service";
import type {
  DeliveryCartItemPayload,
  DeliveryDestinationType,
  DeliveryOrderDetail,
} from "../types/orders.types";

interface KnownProjectSuggestion {
  project_code: string;
  project_name: string | null;
}

type DeliveryCartLine =
  | {
      key: string;
      line_type: "ASSET";
      item_code: string;
      asset_unit_id: number;
      serial_number: string;
      unit_label: string | null;
    }
  | {
      key: string;
      line_type: "ACCESSORY";
      item_code: string;
      accessory_stock_id: number;
      collection_ref: string | null;
      max_remaining_qty: string;
      qty_input: string;
    };

interface DeliveryOrderCartModalProps {
  open: boolean;
  initialDestination: DeliveryDestinationType;
  onClose: () => void;
  onCreated: (created: DeliveryOrderDetail) => void;
}

function todayIsoDate(): string {
  return new Date().toISOString().slice(0, 10);
}

export function DeliveryOrderCartModal({
  open,
  initialDestination,
  onClose,
  onCreated,
}: DeliveryOrderCartModalProps) {
  const [destinationType, setDestinationType] =
    useState<DeliveryDestinationType>(initialDestination);
  const [doNumber, setDoNumber] = useState("");
  const [projectCode, setProjectCode] = useState("");
  const [projectName, setProjectName] = useState("");
  const [supplierName, setSupplierName] = useState("");
  const [deliveryDate, setDeliveryDate] = useState(todayIsoDate);
  const [createdBy, setCreatedBy] = useState("");
  const [remarks, setRemarks] = useState("");

  const [pickerTab, setPickerTab] = useState<"ASSET" | "ACCESSORY">("ASSET");
  const [assetSearch, setAssetSearch] = useState("");
  const [accessorySearch, setAccessorySearch] = useState("");

  const [knownProjects, setKnownProjects] = useState<KnownProjectSuggestion[]>([]);
  const [availableUnits, setAvailableUnits] = useState<AssetUnit[]>([]);
  const [availableStock, setAvailableStock] = useState<AccessoryStock[]>([]);
  const [loadingInventory, setLoadingInventory] = useState(false);
  const [inventoryError, setInventoryError] = useState<unknown>(null);

  const [qtyDrafts, setQtyDrafts] = useState<Record<number, string>>({});
  const [cart, setCart] = useState<DeliveryCartLine[]>([]);
  const [clientError, setClientError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<unknown>(null);

  const loadLiveSources = useCallback((signal?: AbortSignal) => {
    setLoadingInventory(true);
    setInventoryError(null);
    Promise.all([
      deliveryOrdersService.list(
        { destination_type: "TO_PROJECT", page: 1, page_size: 100 },
        signal,
      ),
      assetUnitsService.list(
        { status: "AVAILABLE", is_active: true, page: 1, page_size: 100 },
        signal,
      ),
      accessoryStockService.list({ is_active: true, page: 1, page_size: 100 }, signal),
    ])
      .then(([doRes, unitsRes, stockRes]) => {
        const seen = new Map<string, string | null>();
        for (const order of doRes.items) {
          if (order.project_code && !seen.has(order.project_code)) {
            seen.set(order.project_code, order.project_name);
          }
        }
        setKnownProjects(
          Array.from(seen.entries()).map(([project_code, project_name]) => ({
            project_code,
            project_name,
          })),
        );
        setAvailableUnits(unitsRes.items);
        setAvailableStock(
          stockRes.items.filter((row) => (parseDecimalToMilli(row.remaining_qty) ?? 0n) > 0n),
        );
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setInventoryError(err);
      })
      .finally(() => {
        if (!signal?.aborted) {
          setLoadingInventory(false);
        }
      });
  }, []);

  useEffect(() => {
    if (!open) return;
    setDestinationType(initialDestination);
    setDoNumber("");
    setProjectCode("");
    setProjectName("");
    setSupplierName("");
    setDeliveryDate(todayIsoDate());
    setCreatedBy("");
    setRemarks("");
    setPickerTab("ASSET");
    setAssetSearch("");
    setAccessorySearch("");
    setQtyDrafts({});
    setCart([]);
    setClientError(null);
    setSubmitError(null);

    const controller = new AbortController();
    loadLiveSources(controller.signal);
    return () => controller.abort();
  }, [open, initialDestination, loadLiveSources]);

  const inCartUnitIds = useMemo(
    () =>
      new Set(
        cart
          .filter((l): l is Extract<DeliveryCartLine, { line_type: "ASSET" }> => l.line_type === "ASSET")
          .map((l) => l.asset_unit_id),
      ),
    [cart],
  );

  const inCartStockIds = useMemo(
    () =>
      new Set(
        cart
          .filter(
            (l): l is Extract<DeliveryCartLine, { line_type: "ACCESSORY" }> =>
              l.line_type === "ACCESSORY",
          )
          .map((l) => l.accessory_stock_id),
      ),
    [cart],
  );

  const filteredUnits = useMemo(() => {
    const q = assetSearch.trim().toLowerCase();
    if (!q) return availableUnits;
    return availableUnits.filter(
      (u) =>
        u.serial_number.toLowerCase().includes(q) ||
        u.item_code.toLowerCase().includes(q) ||
        (u.unit_label ?? "").toLowerCase().includes(q),
    );
  }, [availableUnits, assetSearch]);

  const filteredStock = useMemo(() => {
    const q = accessorySearch.trim().toLowerCase();
    if (!q) return availableStock;
    return availableStock.filter(
      (s) =>
        s.item_code.toLowerCase().includes(q) ||
        (s.collection_ref ?? "").toLowerCase().includes(q),
    );
  }, [availableStock, accessorySearch]);

  function handleSelectProject(proj: KnownProjectSuggestion) {
    setProjectCode(proj.project_code);
    setProjectName(proj.project_name ?? "");
    setClientError(null);
  }

  function addAssetToCart(unit: AssetUnit) {
    if (inCartUnitIds.has(unit.id)) return;
    setClientError(null);
    setSubmitError(null);
    setCart((prev) => [
      ...prev,
      {
        key: `ASSET-${unit.id}`,
        line_type: "ASSET",
        item_code: unit.item_code,
        asset_unit_id: unit.id,
        serial_number: unit.serial_number,
        unit_label: unit.unit_label,
      },
    ]);
  }

  function addAccessoryToCart(stock: AccessoryStock) {
    if (inCartStockIds.has(stock.id)) return;
    const rawQty = (qtyDrafts[stock.id] ?? "1").trim();
    const qtyMilli = parseDecimalToMilli(rawQty);
    const maxMilli = parseDecimalToMilli(stock.remaining_qty) ?? 0n;

    if (qtyMilli === null || qtyMilli <= 0n) {
      setClientError(
        `Enter a valid positive quantity (up to 3 decimals) for ${stock.item_code}.`,
      );
      return;
    }
    if (qtyMilli > maxMilli) {
      setClientError(
        `Requested qty (${formatDisplayQty(formatMilliToDecimal(qtyMilli))}) exceeds available stock (${formatDisplayQty(stock.remaining_qty)}) for ${stock.item_code}.`,
      );
      return;
    }

    setClientError(null);
    setSubmitError(null);
    setCart((prev) => [
      ...prev,
      {
        key: `ACC-${stock.id}`,
        line_type: "ACCESSORY",
        item_code: stock.item_code,
        accessory_stock_id: stock.id,
        collection_ref: stock.collection_ref,
        max_remaining_qty: stock.remaining_qty,
        qty_input: formatMilliToDecimal(qtyMilli),
      },
    ]);
  }

  function updateCartAccessoryQty(key: string, value: string) {
    setClientError(null);
    setSubmitError(null);
    setCart((prev) =>
      prev.map((line) =>
        line.key === key && line.line_type === "ACCESSORY"
          ? { ...line, qty_input: value }
          : line,
      ),
    );
  }

  function removeCartLine(key: string) {
    setCart((prev) => prev.filter((line) => line.key !== key));
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setClientError(null);
    setSubmitError(null);

    if (destinationType === "TO_PROJECT" && !projectCode.trim()) {
      setClientError("Project Code is required for a To Project Delivery Order.");
      return;
    }
    if (destinationType === "TO_SUPPLIER" && !supplierName.trim()) {
      setClientError("Supplier Name is required for a To Supplier Delivery Order.");
      return;
    }
    if (cart.length === 0) {
      setClientError("Add at least one Asset unit or Accessory line to the delivery cart.");
      return;
    }

    const itemsPayload: DeliveryCartItemPayload[] = [];
    for (const line of cart) {
      if (line.line_type === "ASSET") {
        itemsPayload.push({
          line_type: "ASSET",
          item_code: line.item_code,
          asset_unit_id: line.asset_unit_id,
          qty: "1.000",
        });
      } else {
        const qtyMilli = parseDecimalToMilli(line.qty_input);
        const maxMilli = parseDecimalToMilli(line.max_remaining_qty) ?? 0n;
        if (qtyMilli === null || qtyMilli <= 0n) {
          setClientError(
            `Invalid quantity "${line.qty_input}" on ${line.item_code}. Use up to 3 decimal places.`,
          );
          return;
        }
        if (qtyMilli > maxMilli) {
          setClientError(
            `Quantity for ${line.item_code} (${formatDisplayQty(formatMilliToDecimal(qtyMilli))}) exceeds available stock (${formatDisplayQty(line.max_remaining_qty)}).`,
          );
          return;
        }
        itemsPayload.push({
          line_type: "ACCESSORY",
          item_code: line.item_code,
          accessory_stock_id: line.accessory_stock_id,
          qty: formatMilliToDecimal(qtyMilli),
        });
      }
    }

    setSubmitting(true);
    try {
      const res = await deliveryOrdersService.create({
        do_number: doNumber.trim() || null,
        destination_type: destinationType,
        project_code: destinationType === "TO_PROJECT" ? projectCode.trim() : null,
        project_name:
          destinationType === "TO_PROJECT" ? projectName.trim() || null : null,
        supplier_name: destinationType === "TO_SUPPLIER" ? supplierName.trim() : null,
        delivery_date: deliveryDate || null,
        created_by: createdBy.trim() || null,
        remarks: remarks.trim() || null,
        items: itemsPayload,
      });

      emitInventoryChanged(["do", "products", "asset-units", "accessory-stock"]);
      onCreated(res.data);
      onClose();
    } catch (err: unknown) {
      // Fail-safe UX: keep user's cart intact so they can adjust quantities/items and retry
      setSubmitError(err);
    } finally {
      setSubmitting(false);
    }
  }

  const assetLinesInCart = cart.filter((l) => l.line_type === "ASSET").length;
  const accessoryLinesInCart = cart.filter((l) => l.line_type === "ACCESSORY").length;

  return (
    <Modal
      open={open}
      title="Create Delivery Order (DO)"
      subtitle="Atomic outbound dispatch for serialized assets and accessory stock"
      onClose={onClose}
      maxWidthClass="max-w-5xl"
    >
      <form onSubmit={handleSubmit} className="space-y-5">
        {/* Prominent 2-Option Destination Selector */}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <button
            type="button"
            onClick={() => {
              setDestinationType("TO_PROJECT");
              setClientError(null);
            }}
            className={`rounded-xl border p-3.5 text-left transition ${
              destinationType === "TO_PROJECT"
                ? "border-indigo-600 bg-indigo-50/70 ring-1 ring-indigo-600"
                : "border-slate-200 bg-white hover:bg-slate-50"
            }`}
          >
            <div className="flex items-center justify-between">
              <span className="text-sm font-semibold text-slate-900">To Project</span>
              <StatusBadge label="TO_PROJECT" tone="indigo" />
            </div>
            <p className="mt-1 text-xs text-slate-600">
              Dispatch equipment &amp; accessories to a project site (e.g., Ps020D, Ps019R).
            </p>
          </button>

          <button
            type="button"
            onClick={() => {
              setDestinationType("TO_SUPPLIER");
              setClientError(null);
            }}
            className={`rounded-xl border p-3.5 text-left transition ${
              destinationType === "TO_SUPPLIER"
                ? "border-amber-600 bg-amber-50/70 ring-1 ring-amber-600"
                : "border-slate-200 bg-white hover:bg-slate-50"
            }`}
          >
            <div className="flex items-center justify-between">
              <span className="text-sm font-semibold text-slate-900">To Supplier</span>
              <StatusBadge label="TO_SUPPLIER" tone="amber" />
            </div>
            <p className="mt-1 text-xs text-slate-600">
              Send equipment or accessories out to an external supplier or vendor.
            </p>
          </button>
        </div>

        {/* Order Header Fields */}
        <div className="grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-slate-50/60 p-4 sm:grid-cols-3">
          {destinationType === "TO_PROJECT" ? (
            <>
              <div>
                <label className="block text-xs font-semibold text-slate-700">
                  Project Code <span className="text-rose-600">*</span>
                </label>
                <input
                  type="text"
                  value={projectCode}
                  onChange={(e) => setProjectCode(e.target.value)}
                  placeholder="e.g., Ps020D"
                  required
                  className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none"
                />
                {knownProjects.length > 0 && (
                  <div className="mt-1.5 flex flex-wrap gap-1">
                    {knownProjects.slice(0, 6).map((proj) => (
                      <button
                        key={proj.project_code}
                        type="button"
                        onClick={() => handleSelectProject(proj)}
                        className={`rounded border px-2 py-0.5 font-mono text-[11px] transition ${
                          projectCode === proj.project_code
                            ? "border-indigo-600 bg-indigo-600 text-white"
                            : "border-slate-300 bg-white text-slate-700 hover:bg-slate-100"
                        }`}
                      >
                        {proj.project_code}
                      </button>
                    ))}
                  </div>
                )}
              </div>
              <div>
                <label className="block text-xs font-semibold text-slate-700">
                  Project Name (optional)
                </label>
                <input
                  type="text"
                  value={projectName}
                  onChange={(e) => setProjectName(e.target.value)}
                  placeholder="Auto-filled for known projects"
                  className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none"
                />
              </div>
            </>
          ) : (
            <div className="sm:col-span-2">
              <label className="block text-xs font-semibold text-slate-700">
                Supplier Name <span className="text-rose-600">*</span>
              </label>
              <input
                type="text"
                value={supplierName}
                onChange={(e) => setSupplierName(e.target.value)}
                placeholder="e.g., Emirates Pump Service LLC"
                required
                className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-amber-500 focus:outline-none"
              />
            </div>
          )}

          <div>
            <label className="block text-xs font-semibold text-slate-700">
              DO Number (blank = auto)
            </label>
            <input
              type="text"
              value={doNumber}
              onChange={(e) => setDoNumber(e.target.value)}
              placeholder="Auto (e.g., DO-075)"
              className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 font-mono text-sm text-slate-900 focus:border-slate-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700">
              Delivery Date
            </label>
            <input
              type="date"
              value={deliveryDate}
              onChange={(e) => setDeliveryDate(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-slate-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700">
              Created By
            </label>
            <input
              type="text"
              value={createdBy}
              onChange={(e) => setCreatedBy(e.target.value)}
              placeholder="Operator name"
              className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-slate-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700">
              Remarks
            </label>
            <input
              type="text"
              value={remarks}
              onChange={(e) => setRemarks(e.target.value)}
              placeholder="Optional dispatch notes"
              className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-slate-500 focus:outline-none"
            />
          </div>
        </div>

        {/* Inline Validation & API Error Banners (Cart Preserved on Error) */}
        {clientError && (
          <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs font-medium text-rose-800">
            {clientError}
          </div>
        )}
        <ErrorBanner error={submitError} />
        <ErrorBanner error={inventoryError} onRetry={() => loadLiveSources()} />

        {/* Two-Column Inventory Picker + Live Delivery Cart */}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          {/* Picker (7 cols) */}
          <div className="rounded-xl border border-slate-200 bg-white lg:col-span-7">
            <div className="flex items-center justify-between border-b border-slate-200 px-4 py-2.5">
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => setPickerTab("ASSET")}
                  className={`rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                    pickerTab === "ASSET"
                      ? "bg-indigo-600 text-white"
                      : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                  }`}
                >
                  Available Assets ({availableUnits.length})
                </button>
                <button
                  type="button"
                  onClick={() => setPickerTab("ACCESSORY")}
                  className={`rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                    pickerTab === "ACCESSORY"
                      ? "bg-sky-600 text-white"
                      : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                  }`}
                >
                  Open Accessories ({availableStock.length})
                </button>
              </div>
              <button
                type="button"
                onClick={() => loadLiveSources()}
                className="text-xs font-medium text-slate-500 hover:text-slate-800"
              >
                {loadingInventory ? "Refreshing…" : "Refresh Stock"}
              </button>
            </div>

            <div className="p-3">
              {pickerTab === "ASSET" ? (
                <>
                  <input
                    type="text"
                    value={assetSearch}
                    onChange={(e) => setAssetSearch(e.target.value)}
                    placeholder="Filter by serial number, item code, or label…"
                    className="mb-2.5 w-full rounded-md border border-slate-300 px-3 py-1.5 text-xs focus:border-indigo-500 focus:outline-none"
                  />
                  <div className="max-h-72 space-y-1.5 overflow-y-auto pr-1">
                    {loadingInventory && availableUnits.length === 0 ? (
                      <p className="py-6 text-center text-xs text-slate-500">
                        Loading available asset units…
                      </p>
                    ) : filteredUnits.length === 0 ? (
                      <p className="py-6 text-center text-xs text-slate-500">
                        No active AVAILABLE units match your search.
                      </p>
                    ) : (
                      filteredUnits.map((unit) => {
                        const added = inCartUnitIds.has(unit.id);
                        return (
                          <div
                            key={unit.id}
                            className="flex items-center justify-between gap-2 rounded-lg border border-slate-200 px-3 py-2 text-xs hover:bg-slate-50"
                          >
                            <div>
                              <div className="font-mono font-semibold text-slate-900">
                                {unit.serial_number}
                              </div>
                              <div className="text-[11px] text-slate-500">
                                {unit.item_code}
                                {unit.unit_label ? ` · ${unit.unit_label}` : ""}
                              </div>
                            </div>
                            <button
                              type="button"
                              disabled={added}
                              onClick={() => addAssetToCart(unit)}
                              className={`rounded-md px-2.5 py-1 text-xs font-semibold ${
                                added
                                  ? "cursor-not-allowed bg-slate-100 text-slate-400"
                                  : "bg-indigo-600 text-white hover:bg-indigo-700"
                              }`}
                            >
                              {added ? "In Cart" : "+ Add"}
                            </button>
                          </div>
                        );
                      })
                    )}
                  </div>
                </>
              ) : (
                <>
                  <input
                    type="text"
                    value={accessorySearch}
                    onChange={(e) => setAccessorySearch(e.target.value)}
                    placeholder="Filter by item code or collection ref…"
                    className="mb-2.5 w-full rounded-md border border-slate-300 px-3 py-1.5 text-xs focus:border-sky-500 focus:outline-none"
                  />
                  <div className="max-h-72 space-y-1.5 overflow-y-auto pr-1">
                    {loadingInventory && availableStock.length === 0 ? (
                      <p className="py-6 text-center text-xs text-slate-500">
                        Loading open accessory stock…
                      </p>
                    ) : filteredStock.length === 0 ? (
                      <p className="py-6 text-center text-xs text-slate-500">
                        No open accessory stock rows with remaining qty &gt; 0 match.
                      </p>
                    ) : (
                      filteredStock.map((stock) => {
                        const added = inCartStockIds.has(stock.id);
                        return (
                          <div
                            key={stock.id}
                            className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 px-3 py-2 text-xs hover:bg-slate-50"
                          >
                            <div>
                              <div className="font-mono font-semibold text-slate-900">
                                {stock.item_code}
                              </div>
                              <div className="text-[11px] text-slate-500">
                                Stock #{stock.id}
                                {stock.collection_ref ? ` · Ref ${stock.collection_ref}` : ""} ·
                                Avail:{" "}
                                <span className="font-mono font-semibold text-emerald-700">
                                  {formatDisplayQty(stock.remaining_qty)}
                                </span>
                              </div>
                            </div>
                            <div className="flex items-center gap-1.5">
                              <input
                                type="text"
                                inputMode="decimal"
                                disabled={added}
                                value={qtyDrafts[stock.id] ?? "1"}
                                onChange={(e) =>
                                  setQtyDrafts((prev) => ({
                                    ...prev,
                                    [stock.id]: e.target.value,
                                  }))
                                }
                                aria-label={`Dispatch qty for ${stock.item_code}`}
                                className="w-20 rounded-md border border-slate-300 px-2 py-1 text-right font-mono text-xs disabled:bg-slate-100"
                              />
                              <button
                                type="button"
                                disabled={added}
                                onClick={() => addAccessoryToCart(stock)}
                                className={`rounded-md px-2.5 py-1 text-xs font-semibold ${
                                  added
                                    ? "cursor-not-allowed bg-slate-100 text-slate-400"
                                    : "bg-sky-600 text-white hover:bg-sky-700"
                                }`}
                              >
                                {added ? "In Cart" : "+ Add"}
                              </button>
                            </div>
                          </div>
                        );
                      })
                    )}
                  </div>
                </>
              )}
            </div>
          </div>

          {/* Cart Review Panel (5 cols) */}
          <div className="flex flex-col rounded-xl border border-slate-200 bg-slate-50/70 lg:col-span-5">
            <div className="flex items-center justify-between border-b border-slate-200 px-4 py-2.5">
              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700">
                  Delivery Cart ({cart.length})
                </h3>
                <p className="text-[11px] text-slate-500">
                  {assetLinesInCart} Asset{assetLinesInCart === 1 ? "" : "s"} ·{" "}
                  {accessoryLinesInCart} Accessory line{accessoryLinesInCart === 1 ? "" : "s"}
                </p>
              </div>
              {cart.length > 0 && (
                <button
                  type="button"
                  onClick={() => setCart([])}
                  className="text-xs font-medium text-rose-600 hover:underline"
                >
                  Clear Cart
                </button>
              )}
            </div>

            <div className="max-h-72 flex-1 space-y-2 overflow-y-auto p-3">
              {cart.length === 0 ? (
                <div className="rounded-lg border border-dashed border-slate-300 bg-white px-4 py-8 text-center text-xs text-slate-500">
                  Select available assets or accessories on the left to build this Delivery Order.
                </div>
              ) : (
                cart.map((line) => {
                  if (line.line_type === "ASSET") {
                    return (
                      <div
                        key={line.key}
                        className="flex items-start justify-between gap-2 rounded-lg border border-slate-200 bg-white p-2.5 text-xs"
                      >
                        <div>
                          <div className="flex items-center gap-1.5">
                            <StatusBadge label="ASSET" tone="indigo" />
                            <span className="font-mono font-semibold text-slate-900">
                              {line.serial_number}
                            </span>
                          </div>
                          <div className="mt-1 text-[11px] text-slate-500">
                            {line.item_code}
                            {line.unit_label ? ` · ${line.unit_label}` : ""} · Qty 1
                          </div>
                        </div>
                        <button
                          type="button"
                          onClick={() => removeCartLine(line.key)}
                          className="text-xs font-medium text-slate-400 hover:text-rose-600"
                        >
                          Remove
                        </button>
                      </div>
                    );
                  }

                  const qtyMilli = parseDecimalToMilli(line.qty_input);
                  const maxMilli = parseDecimalToMilli(line.max_remaining_qty) ?? 0n;
                  const invalid = qtyMilli === null || qtyMilli <= 0n || qtyMilli > maxMilli;
                  const afterMilli = !invalid && qtyMilli !== null ? maxMilli - qtyMilli : null;

                  return (
                    <div
                      key={line.key}
                      className={`rounded-lg border bg-white p-2.5 text-xs ${
                        invalid ? "border-rose-300" : "border-slate-200"
                      }`}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="flex items-center gap-1.5">
                            <StatusBadge label="ACCESSORY" tone="sky" />
                            <span className="font-mono font-semibold text-slate-900">
                              {line.item_code}
                            </span>
                          </div>
                          <div className="mt-1 text-[11px] text-slate-500">
                            Stock #{line.accessory_stock_id}
                            {line.collection_ref ? ` · Ref ${line.collection_ref}` : ""} · Max{" "}
                            <span className="font-mono">
                              {formatDisplayQty(line.max_remaining_qty)}
                            </span>
                          </div>
                        </div>
                        <button
                          type="button"
                          onClick={() => removeCartLine(line.key)}
                          className="text-xs font-medium text-slate-400 hover:text-rose-600"
                        >
                          Remove
                        </button>
                      </div>
                      <div className="mt-2 flex items-center justify-between gap-2">
                        <input
                          type="text"
                          inputMode="decimal"
                          value={line.qty_input}
                          onChange={(e) => updateCartAccessoryQty(line.key, e.target.value)}
                          className="w-24 rounded-md border border-slate-300 px-2 py-1 text-right font-mono text-xs"
                        />
                        <span className="text-[11px]">
                          {invalid ? (
                            <span className="font-medium text-rose-600">
                              Must be &gt; 0 and ≤ {formatDisplayQty(line.max_remaining_qty)}
                            </span>
                          ) : afterMilli !== null ? (
                            <span className="text-slate-500">
                              After DO:{" "}
                              <span className="font-mono font-semibold text-slate-800">
                                {formatDisplayQty(formatMilliToDecimal(afterMilli))}
                              </span>
                              {afterMilli === 0n ? " (CLOSED)" : ""}
                            </span>
                          ) : null}
                        </span>
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          </div>
        </div>

        {/* Footer Actions */}
        <div className="flex items-center justify-end gap-2 border-t border-slate-200 pt-4">
          <button
            type="button"
            onClick={onClose}
            className="rounded-md border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={submitting || cart.length === 0}
            className="rounded-md bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {submitting ? "Dispatching DO…" : "Create Delivery Order"}
          </button>
        </div>
      </form>
    </Modal>
  );
}
