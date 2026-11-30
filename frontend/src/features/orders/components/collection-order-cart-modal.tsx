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
import { productsService, type Product } from "@/features/products";
import {
  formatDisplayQty,
  formatMilliToDecimal,
  parseDecimalToMilli,
} from "@/lib/decimal";
import { emitInventoryChanged } from "@/lib/inventory-events";
import {
  collectionOrdersService,
  deliveryOrdersService,
} from "../services/orders.service";
import type {
  CollectionCartItemPayload,
  CollectionOrderDetail,
  CollectionSourceType,
  DeliveryOrderItem,
} from "../types/orders.types";

interface KnownProjectSuggestion {
  project_code: string;
  project_name: string | null;
}

type CollectionCartLine =
  | {
      key: string;
      mode: "FROM_PROJECT";
      line_type: "ASSET";
      item_code: string;
      asset_unit_id: number;
      serial_number: string;
      unit_label: string | null;
      delivery_order_item_id?: number;
      do_number?: string;
    }
  | {
      key: string;
      mode: "FROM_PROJECT";
      line_type: "ACCESSORY";
      item_code: string;
      accessory_stock_id: number;
      collection_ref: string | null;
      delivery_order_item_id?: number;
      do_number?: string;
      max_returnable_qty: string;
      qty_input: string;
    }
  | {
      key: string;
      mode: "FROM_SUPPLIER";
      line_type: "ASSET";
      item_code: string;
      product_description: string;
      serial_number: string;
      unit_label: string | null;
    }
  | {
      key: string;
      mode: "FROM_SUPPLIER";
      line_type: "ACCESSORY";
      item_code: string;
      product_description: string;
      accessory_stock_id?: number;
      collection_ref: string | null;
      qty_input: string;
    };

interface ProjectReturnableDoLine {
  do_number: string;
  item: DeliveryOrderItem;
}

interface CollectionOrderCartModalProps {
  open: boolean;
  initialSource: CollectionSourceType;
  onClose: () => void;
  onCreated: (created: CollectionOrderDetail) => void;
}

function todayIsoDate(): string {
  return new Date().toISOString().slice(0, 10);
}

export function CollectionOrderCartModal({
  open,
  initialSource,
  onClose,
  onCreated,
}: CollectionOrderCartModalProps) {
  const [sourceType, setSourceType] = useState<CollectionSourceType>(initialSource);
  const [coNumber, setCoNumber] = useState("");
  const [projectCode, setProjectCode] = useState("");
  const [projectName, setProjectName] = useState("");
  const [supplierName, setSupplierName] = useState("");
  const [collectionDate, setCollectionDate] = useState(todayIsoDate);
  const [createdBy, setCreatedBy] = useState("");
  const [remarks, setRemarks] = useState("");

  const [pickerTab, setPickerTab] = useState<"ASSET" | "ACCESSORY">("ASSET");
  const [searchTerm, setSearchTerm] = useState("");

  // Live backend sources
  const [knownProjects, setKnownProjects] = useState<KnownProjectSuggestion[]>([]);
  const [deliveredUnits, setDeliveredUnits] = useState<AssetUnit[]>([]);
  const [allActiveStock, setAllActiveStock] = useState<AccessoryStock[]>([]);
  const [activeProducts, setActiveProducts] = useState<Product[]>([]);
  const [projectDoLines, setProjectDoLines] = useState<ProjectReturnableDoLine[]>([]);
  const [loadingSources, setLoadingSources] = useState(false);
  const [sourcesError, setSourcesError] = useState<unknown>(null);

  // Per-row qty draft inputs for FROM_PROJECT accessory returns
  const [returnQtyDrafts, setReturnQtyDrafts] = useState<Record<string, string>>({});

  // FROM_SUPPLIER form inputs
  const [supAssetCode, setSupAssetCode] = useState("");
  const [supSerialNumber, setSupSerialNumber] = useState("");
  const [supUnitLabel, setSupUnitLabel] = useState("");

  const [supAccCode, setSupAccCode] = useState("");
  const [supStockId, setSupStockId] = useState<string>("");
  const [supCollectionRef, setSupCollectionRef] = useState("");
  const [supAccQty, setSupAccQty] = useState("1");

  // Cart & submission state
  const [cart, setCart] = useState<CollectionCartLine[]>([]);
  const [clientError, setClientError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<unknown>(null);

  const loadLiveSources = useCallback((signal?: AbortSignal) => {
    setLoadingSources(true);
    setSourcesError(null);
    Promise.all([
      deliveryOrdersService.list(
        { destination_type: "TO_PROJECT", page: 1, page_size: 100 },
        signal,
      ),
      assetUnitsService.list(
        { status: "DELIVERED", is_active: true, page: 1, page_size: 100 },
        signal,
      ),
      accessoryStockService.list({ is_active: true, page: 1, page_size: 100 }, signal),
      productsService.list({ is_active: true, page: 1, page_size: 100 }, signal),
    ])
      .then(([doRes, unitsRes, stockRes, prodRes]) => {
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
        setDeliveredUnits(unitsRes.items);
        setAllActiveStock(stockRes.items);
        setActiveProducts(prodRes.items);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setSourcesError(err);
      })
      .finally(() => {
        if (!signal?.aborted) {
          setLoadingSources(false);
        }
      });
  }, []);

  useEffect(() => {
    if (!open) return;
    setSourceType(initialSource);
    setCoNumber("");
    setProjectCode("");
    setProjectName("");
    setSupplierName("");
    setCollectionDate(todayIsoDate());
    setCreatedBy("");
    setRemarks("");
    setPickerTab("ASSET");
    setSearchTerm("");
    setProjectDoLines([]);
    setReturnQtyDrafts({});
    setSupAssetCode("");
    setSupSerialNumber("");
    setSupUnitLabel("");
    setSupAccCode("");
    setSupStockId("");
    setSupCollectionRef("");
    setSupAccQty("1");
    setCart([]);
    setClientError(null);
    setSubmitError(null);

    const controller = new AbortController();
    loadLiveSources(controller.signal);
    return () => controller.abort();
  }, [open, initialSource, loadLiveSources]);

  // Load returnable DO lines whenever project_code changes in FROM_PROJECT mode
  useEffect(() => {
    if (!open || sourceType !== "FROM_PROJECT") return;
    const code = projectCode.trim();
    if (!code) {
      setProjectDoLines([]);
      return;
    }

    const controller = new AbortController();
    deliveryOrdersService
      .list(
        { destination_type: "TO_PROJECT", project_code: code, page: 1, page_size: 15 },
        controller.signal,
      )
      .then((listRes) =>
        Promise.all(
          listRes.items.map((header) =>
            deliveryOrdersService.getById(header.id, controller.signal),
          ),
        ),
      )
      .then((details) => {
        const lines: ProjectReturnableDoLine[] = [];
        for (const res of details) {
          for (const item of res.data.items) {
            const rem = parseDecimalToMilli(item.remaining_returnable_qty) ?? 0n;
            if (!item.is_returned && rem > 0n) {
              lines.push({ do_number: res.data.do_number, item });
            }
          }
        }
        setProjectDoLines(lines);
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setProjectDoLines([]);
      });

    return () => controller.abort();
  }, [open, sourceType, projectCode]);

  const stockById = useMemo(() => {
    const map = new Map<number, AccessoryStock>();
    for (const s of allActiveStock) map.set(s.id, s);
    return map;
  }, [allActiveStock]);

  const returnableOutPassStock = useMemo(
    () =>
      allActiveStock.filter((row) => (parseDecimalToMilli(row.out_pass_qty) ?? 0n) > 0n),
    [allActiveStock],
  );

  const assetProducts = useMemo(
    () => activeProducts.filter((p) => p.product_type === "Asset" && p.is_serialized),
    [activeProducts],
  );

  const accessoryProducts = useMemo(
    () => activeProducts.filter((p) => p.product_type === "Accessories" && !p.is_serialized),
    [activeProducts],
  );

  const supplierStockOptionsForProduct = useMemo(() => {
    if (!supAccCode) return [];
    return allActiveStock.filter((s) => s.item_code === supAccCode);
  }, [allActiveStock, supAccCode]);

  const inCartUnitIds = useMemo(
    () =>
      new Set(
        cart
          .filter(
            (l): l is Extract<CollectionCartLine, { mode: "FROM_PROJECT"; line_type: "ASSET" }> =>
              l.mode === "FROM_PROJECT" && l.line_type === "ASSET",
          )
          .map((l) => l.asset_unit_id),
      ),
    [cart],
  );

  const inCartStockIds = useMemo(
    () =>
      new Set(
        cart
          .filter((l) => l.line_type === "ACCESSORY" && l.accessory_stock_id !== undefined)
          .map((l) => (l as { accessory_stock_id: number }).accessory_stock_id),
      ),
    [cart],
  );

  const inCartSerials = useMemo(
    () =>
      new Set(
        cart
          .filter(
            (l): l is Extract<CollectionCartLine, { mode: "FROM_SUPPLIER"; line_type: "ASSET" }> =>
              l.mode === "FROM_SUPPLIER" && l.line_type === "ASSET",
          )
          .map((l) => l.serial_number.toLowerCase()),
      ),
    [cart],
  );

  const sortedDeliveredUnits = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    const pCode = projectCode.trim().toLowerCase();
    const filtered = deliveredUnits.filter((u) => {
      if (!q) return true;
      return (
        u.serial_number.toLowerCase().includes(q) ||
        u.item_code.toLowerCase().includes(q) ||
        (u.current_collection_ref ?? "").toLowerCase().includes(q)
      );
    });
    // Sort units matching selected project_code first
    return [...filtered].sort((a, b) => {
      const aMatch = pCode && (a.current_collection_ref ?? "").toLowerCase() === pCode ? 0 : 1;
      const bMatch = pCode && (b.current_collection_ref ?? "").toLowerCase() === pCode ? 0 : 1;
      if (aMatch !== bMatch) return aMatch - bMatch;
      return a.serial_number.localeCompare(b.serial_number);
    });
  }, [deliveredUnits, searchTerm, projectCode]);

  const returnableDoAccessoryLines = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    return projectDoLines.filter((entry) => {
      if (entry.item.line_type !== "ACCESSORY") return false;
      const stock = entry.item.accessory_stock_id
        ? stockById.get(entry.item.accessory_stock_id)
        : undefined;
      const stockOutMilli = stock ? (parseDecimalToMilli(stock.out_pass_qty) ?? 0n) : 0n;
      if (stockOutMilli <= 0n) return false;
      if (!q) return true;
      return (
        entry.item.item_code.toLowerCase().includes(q) ||
        entry.do_number.toLowerCase().includes(q)
      );
    });
  }, [projectDoLines, stockById, searchTerm]);

  const filteredOutPassStock = useMemo(() => {
    const q = searchTerm.trim().toLowerCase();
    if (!q) return returnableOutPassStock;
    return returnableOutPassStock.filter(
      (s) =>
        s.item_code.toLowerCase().includes(q) ||
        (s.collection_ref ?? "").toLowerCase().includes(q),
    );
  }, [returnableOutPassStock, searchTerm]);

  function handleSwitchSource(nextSource: CollectionSourceType) {
    if (nextSource === sourceType) return;
    setSourceType(nextSource);
    setCart([]);
    setClientError(null);
    setSubmitError(null);
  }

  function addProjectAssetReturn(unit: AssetUnit) {
    if (inCartUnitIds.has(unit.id)) return;
    const matchingDoLine = projectDoLines.find(
      (entry) => entry.item.line_type === "ASSET" && entry.item.asset_unit_id === unit.id,
    );
    setClientError(null);
    setSubmitError(null);
    setCart((prev) => [
      ...prev,
      {
        key: `PROJ-ASSET-${unit.id}`,
        mode: "FROM_PROJECT",
        line_type: "ASSET",
        item_code: unit.item_code,
        asset_unit_id: unit.id,
        serial_number: unit.serial_number,
        unit_label: unit.unit_label,
        delivery_order_item_id: matchingDoLine?.item.id,
        do_number: matchingDoLine?.do_number,
      },
    ]);
  }

  function addProjectAccessoryReturn(opts: {
    stock: AccessoryStock;
    doItem?: DeliveryOrderItem;
    doNumber?: string;
    draftKey: string;
  }) {
    const { stock, doItem, doNumber, draftKey } = opts;
    if (inCartStockIds.has(stock.id)) return;

    const stockOutMilli = parseDecimalToMilli(stock.out_pass_qty) ?? 0n;
    const doRemMilli = doItem
      ? (parseDecimalToMilli(doItem.remaining_returnable_qty) ?? 0n)
      : stockOutMilli;
    const maxMilli = stockOutMilli < doRemMilli ? stockOutMilli : doRemMilli;

    const rawQty = (returnQtyDrafts[draftKey] ?? formatMilliToDecimal(maxMilli)).trim();
    const qtyMilli = parseDecimalToMilli(rawQty);
    if (qtyMilli === null || qtyMilli <= 0n) {
      setClientError(
        `Enter a valid positive return quantity (up to 3 decimals) for ${stock.item_code}.`,
      );
      return;
    }
    if (qtyMilli > maxMilli) {
      setClientError(
        `Return qty (${formatDisplayQty(formatMilliToDecimal(qtyMilli))}) exceeds max returnable (${formatDisplayQty(formatMilliToDecimal(maxMilli))}) for ${stock.item_code}.`,
      );
      return;
    }

    setClientError(null);
    setSubmitError(null);
    setCart((prev) => [
      ...prev,
      {
        key: `PROJ-ACC-${stock.id}`,
        mode: "FROM_PROJECT",
        line_type: "ACCESSORY",
        item_code: stock.item_code,
        accessory_stock_id: stock.id,
        collection_ref: stock.collection_ref,
        delivery_order_item_id: doItem?.id,
        do_number: doNumber,
        max_returnable_qty: formatMilliToDecimal(maxMilli),
        qty_input: formatMilliToDecimal(qtyMilli),
      },
    ]);
  }

  function addSupplierAssetReceipt() {
    const product = assetProducts.find((p) => p.item_code === supAssetCode);
    const sn = supSerialNumber.trim();
    if (!product) {
      setClientError("Select an active Asset product first.");
      return;
    }
    if (!sn) {
      setClientError("Enter a unique serial number for the incoming Asset unit.");
      return;
    }
    if (inCartSerials.has(sn.toLowerCase())) {
      setClientError(`Serial number "${sn}" is already in the collection cart.`);
      return;
    }

    setClientError(null);
    setSubmitError(null);
    setCart((prev) => [
      ...prev,
      {
        key: `SUP-ASSET-${sn}`,
        mode: "FROM_SUPPLIER",
        line_type: "ASSET",
        item_code: product.item_code,
        product_description: product.description,
        serial_number: sn,
        unit_label: supUnitLabel.trim() || null,
      },
    ]);
    setSupSerialNumber("");
    setSupUnitLabel("");
  }

  function addSupplierAccessoryReceipt() {
    const product = accessoryProducts.find((p) => p.item_code === supAccCode);
    if (!product) {
      setClientError("Select an active Accessories product first.");
      return;
    }
    const qtyMilli = parseDecimalToMilli(supAccQty);
    if (qtyMilli === null || qtyMilli <= 0n) {
      setClientError("Enter a valid positive receipt quantity (up to 3 decimal places).");
      return;
    }

    const chosenStockId = supStockId ? Number(supStockId) : undefined;
    if (chosenStockId !== undefined && inCartStockIds.has(chosenStockId)) {
      setClientError(`Accessory stock #${chosenStockId} is already in the collection cart.`);
      return;
    }

    const chosenStock = chosenStockId ? stockById.get(chosenStockId) : undefined;
    const targetRef = chosenStock
      ? chosenStock.collection_ref
      : supCollectionRef.trim() || null;

    if (chosenStockId === undefined) {
      const dupNewLot = cart.some(
        (l) =>
          l.mode === "FROM_SUPPLIER" &&
          l.line_type === "ACCESSORY" &&
          l.accessory_stock_id === undefined &&
          l.item_code === product.item_code &&
          l.collection_ref === targetRef,
      );
      if (dupNewLot) {
        setClientError(
          `A supplier accessory line for ${product.item_code} (${targetRef ?? "auto CO#"}) is already in the cart.`,
        );
        return;
      }
    }

    setClientError(null);
    setSubmitError(null);
    setCart((prev) => [
      ...prev,
      {
        key: `SUP-ACC-${product.item_code}-${chosenStockId ?? targetRef ?? "AUTO"}-${Date.now()}`,
        mode: "FROM_SUPPLIER",
        line_type: "ACCESSORY",
        item_code: product.item_code,
        product_description: product.description,
        accessory_stock_id: chosenStockId,
        collection_ref: targetRef,
        qty_input: formatMilliToDecimal(qtyMilli),
      },
    ]);
    setSupStockId("");
    setSupCollectionRef("");
    setSupAccQty("1");
  }

  function updateCartQty(key: string, value: string) {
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

    if (sourceType === "FROM_PROJECT" && !projectCode.trim()) {
      setClientError("Project Code is required for a From Project Collection Order.");
      return;
    }
    if (sourceType === "FROM_SUPPLIER" && !supplierName.trim()) {
      setClientError("Supplier Name is required for a From Supplier Collection Order.");
      return;
    }
    if (cart.length === 0) {
      setClientError("Add at least one item to the collection cart before submitting.");
      return;
    }

    const itemsPayload: CollectionCartItemPayload[] = [];
    for (const line of cart) {
      if (line.mode === "FROM_PROJECT" && line.line_type === "ASSET") {
        itemsPayload.push({
          line_type: "ASSET",
          item_code: line.item_code,
          asset_unit_id: line.asset_unit_id,
          delivery_order_item_id: line.delivery_order_item_id,
          qty: "1.000",
        });
      } else if (line.mode === "FROM_PROJECT" && line.line_type === "ACCESSORY") {
        const qtyMilli = parseDecimalToMilli(line.qty_input);
        const maxMilli = parseDecimalToMilli(line.max_returnable_qty) ?? 0n;
        if (qtyMilli === null || qtyMilli <= 0n || qtyMilli > maxMilli) {
          setClientError(
            `Return qty for ${line.item_code} must be > 0 and ≤ ${formatDisplayQty(line.max_returnable_qty)}.`,
          );
          return;
        }
        itemsPayload.push({
          line_type: "ACCESSORY",
          item_code: line.item_code,
          accessory_stock_id: line.accessory_stock_id,
          delivery_order_item_id: line.delivery_order_item_id,
          qty: formatMilliToDecimal(qtyMilli),
        });
      } else if (line.mode === "FROM_SUPPLIER" && line.line_type === "ASSET") {
        itemsPayload.push({
          line_type: "ASSET",
          item_code: line.item_code,
          serial_number: line.serial_number,
          unit_label: line.unit_label,
          qty: "1.000",
        });
      } else if (line.mode === "FROM_SUPPLIER" && line.line_type === "ACCESSORY") {
        const qtyMilli = parseDecimalToMilli(line.qty_input);
        if (qtyMilli === null || qtyMilli <= 0n) {
          setClientError(
            `Invalid receipt quantity "${line.qty_input}" on ${line.item_code}.`,
          );
          return;
        }
        itemsPayload.push({
          line_type: "ACCESSORY",
          item_code: line.item_code,
          accessory_stock_id: line.accessory_stock_id,
          collection_ref: line.accessory_stock_id ? undefined : line.collection_ref,
          qty: formatMilliToDecimal(qtyMilli),
        });
      }
    }

    setSubmitting(true);
    try {
      const res = await collectionOrdersService.create({
        co_number: coNumber.trim() || null,
        source_type: sourceType,
        project_code: sourceType === "FROM_PROJECT" ? projectCode.trim() : null,
        project_name:
          sourceType === "FROM_PROJECT" ? projectName.trim() || null : null,
        supplier_name: sourceType === "FROM_SUPPLIER" ? supplierName.trim() : null,
        collection_date: collectionDate || null,
        created_by: createdBy.trim() || null,
        remarks: remarks.trim() || null,
        items: itemsPayload,
      });

      emitInventoryChanged(["co", "do", "products", "asset-units", "accessory-stock"]);
      onCreated(res.data);
      onClose();
    } catch (err: unknown) {
      // Fail-safe UX: preserve cart on 409/422 so user can adjust & retry
      setSubmitError(err);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <Modal
      open={open}
      title="Create Collection Order (CO)"
      subtitle="Atomic inbound returns from projects or new stock receipts from suppliers"
      onClose={onClose}
      maxWidthClass="max-w-5xl"
    >
      <form onSubmit={handleSubmit} className="space-y-5">
        {/* Prominent 2-Option Source Selector */}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <button
            type="button"
            onClick={() => handleSwitchSource("FROM_PROJECT")}
            className={`rounded-xl border p-3.5 text-left transition ${
              sourceType === "FROM_PROJECT"
                ? "border-sky-600 bg-sky-50/70 ring-1 ring-sky-600"
                : "border-slate-200 bg-white hover:bg-slate-50"
            }`}
          >
            <div className="flex items-center justify-between">
              <span className="text-sm font-semibold text-slate-900">From Project</span>
              <StatusBadge label="FROM_PROJECT" tone="sky" />
            </div>
            <p className="mt-1 text-xs text-slate-600">
              Return delivered assets (`AVAILABLE`) and accessories (`out_pass_qty` down) from a site.
            </p>
          </button>

          <button
            type="button"
            onClick={() => handleSwitchSource("FROM_SUPPLIER")}
            className={`rounded-xl border p-3.5 text-left transition ${
              sourceType === "FROM_SUPPLIER"
                ? "border-emerald-600 bg-emerald-50/70 ring-1 ring-emerald-600"
                : "border-slate-200 bg-white hover:bg-slate-50"
            }`}
          >
            <div className="flex items-center justify-between">
              <span className="text-sm font-semibold text-slate-900">From Supplier</span>
              <StatusBadge label="FROM_SUPPLIER" tone="emerald" />
            </div>
            <p className="mt-1 text-xs text-slate-600">
              Receive brand-new serialized asset units or replenish/add accessory stock from a vendor.
            </p>
          </button>
        </div>

        {/* Header Fields */}
        <div className="grid grid-cols-1 gap-3 rounded-xl border border-slate-200 bg-slate-50/60 p-4 sm:grid-cols-3">
          {sourceType === "FROM_PROJECT" ? (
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
                  className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-sky-500 focus:outline-none"
                />
                {knownProjects.length > 0 && (
                  <div className="mt-1.5 flex flex-wrap gap-1">
                    {knownProjects.slice(0, 6).map((proj) => (
                      <button
                        key={proj.project_code}
                        type="button"
                        onClick={() => {
                          setProjectCode(proj.project_code);
                          setProjectName(proj.project_name ?? "");
                          setClientError(null);
                        }}
                        className={`rounded border px-2 py-0.5 font-mono text-[11px] transition ${
                          projectCode === proj.project_code
                            ? "border-sky-600 bg-sky-600 text-white"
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
                  className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-sky-500 focus:outline-none"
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
                placeholder="e.g., Gulf Dewatering Supply LLC"
                required
                className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-emerald-500 focus:outline-none"
              />
            </div>
          )}

          <div>
            <label className="block text-xs font-semibold text-slate-700">
              CO Number (blank = auto)
            </label>
            <input
              type="text"
              value={coNumber}
              onChange={(e) => setCoNumber(e.target.value)}
              placeholder="Auto (e.g., CO-001)"
              className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 font-mono text-sm text-slate-900 focus:border-slate-500 focus:outline-none"
            />
          </div>

          <div>
            <label className="block text-xs font-semibold text-slate-700">
              Collection Date
            </label>
            <input
              type="date"
              value={collectionDate}
              onChange={(e) => setCollectionDate(e.target.value)}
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
              placeholder="Optional receipt/return notes"
              className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-sm text-slate-900 focus:border-slate-500 focus:outline-none"
            />
          </div>
        </div>

        {/* Inline Validation & API Error Banners (Cart Preserved) */}
        {clientError && (
          <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-2.5 text-xs font-medium text-rose-800">
            {clientError}
          </div>
        )}
        <ErrorBanner error={submitError} />
        <ErrorBanner error={sourcesError} onRetry={() => loadLiveSources()} />

        {/* Two-Column Picker + Collection Cart */}
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-12">
          {/* Left Panel (7 cols) */}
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
                  {sourceType === "FROM_PROJECT"
                    ? `Delivered Assets (${deliveredUnits.length})`
                    : "New Serialized Asset"}
                </button>
                <button
                  type="button"
                  onClick={() => setPickerTab("ACCESSORY")}
                  className={`rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                    pickerTab === "ACCESSORY"
                      ? "bg-emerald-600 text-white"
                      : "bg-slate-100 text-slate-700 hover:bg-slate-200"
                  }`}
                >
                  {sourceType === "FROM_PROJECT"
                    ? `Returnable Accessories (${returnableOutPassStock.length})`
                    : "Accessory Stock Receipt"}
                </button>
              </div>
              <button
                type="button"
                onClick={() => loadLiveSources()}
                className="text-xs font-medium text-slate-500 hover:text-slate-800"
              >
                {loadingSources ? "Refreshing…" : "Refresh"}
              </button>
            </div>

            <div className="p-3">
              {sourceType === "FROM_PROJECT" ? (
                <>
                  <input
                    type="text"
                    value={searchTerm}
                    onChange={(e) => setSearchTerm(e.target.value)}
                    placeholder={
                      pickerTab === "ASSET"
                        ? "Filter delivered units by serial, item code, or project ref…"
                        : "Filter returnable DO lines or out-passed stock…"
                    }
                    className="mb-2.5 w-full rounded-md border border-slate-300 px-3 py-1.5 text-xs focus:border-sky-500 focus:outline-none"
                  />

                  {pickerTab === "ASSET" ? (
                    <div className="max-h-72 space-y-1.5 overflow-y-auto pr-1">
                      {sortedDeliveredUnits.length === 0 ? (
                        <p className="py-6 text-center text-xs text-slate-500">
                          No active DELIVERED asset units available to return.
                        </p>
                      ) : (
                        sortedDeliveredUnits.map((unit) => {
                          const added = inCartUnitIds.has(unit.id);
                          const matchesProject =
                            Boolean(projectCode.trim()) &&
                            (unit.current_collection_ref ?? "").toLowerCase() ===
                              projectCode.trim().toLowerCase();
                          return (
                            <div
                              key={unit.id}
                              className={`flex items-center justify-between gap-2 rounded-lg border px-3 py-2 text-xs ${
                                matchesProject
                                  ? "border-sky-300 bg-sky-50/50"
                                  : "border-slate-200 bg-white hover:bg-slate-50"
                              }`}
                            >
                              <div>
                                <div className="flex items-center gap-1.5">
                                  <span className="font-mono font-semibold text-slate-900">
                                    {unit.serial_number}
                                  </span>
                                  {matchesProject && (
                                    <StatusBadge label="Matches Project" tone="sky" />
                                  )}
                                </div>
                                <div className="text-[11px] text-slate-500">
                                  {unit.item_code}
                                  {unit.current_collection_ref
                                    ? ` · Site/Ref: ${unit.current_collection_ref}`
                                    : ""}
                                </div>
                              </div>
                              <button
                                type="button"
                                disabled={added}
                                onClick={() => addProjectAssetReturn(unit)}
                                className={`rounded-md px-2.5 py-1 text-xs font-semibold ${
                                  added
                                    ? "cursor-not-allowed bg-slate-100 text-slate-400"
                                    : "bg-indigo-600 text-white hover:bg-indigo-700"
                                }`}
                              >
                                {added ? "In Cart" : "+ Return"}
                              </button>
                            </div>
                          );
                        })
                      )}
                    </div>
                  ) : (
                    <div className="max-h-72 space-y-3 overflow-y-auto pr-1">
                      {/* Returnable DO lines for selected project */}
                      {returnableDoAccessoryLines.length > 0 && (
                        <div>
                          <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-sky-700">
                            Returnable DO Lines for {projectCode.trim()}
                          </p>
                          <div className="space-y-1.5">
                            {returnableDoAccessoryLines.map(({ do_number, item }) => {
                              const stock = item.accessory_stock_id
                                ? stockById.get(item.accessory_stock_id)
                                : undefined;
                              if (!stock) return null;
                              const added = inCartStockIds.has(stock.id);
                              const draftKey = `DO-${item.id}`;
                              const stockOutMilli =
                                parseDecimalToMilli(stock.out_pass_qty) ?? 0n;
                              const doRemMilli =
                                parseDecimalToMilli(item.remaining_returnable_qty) ?? 0n;
                              const maxMilli =
                                stockOutMilli < doRemMilli ? stockOutMilli : doRemMilli;

                              return (
                                <div
                                  key={draftKey}
                                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-sky-200 bg-sky-50/40 px-3 py-2 text-xs"
                                >
                                  <div>
                                    <div className="flex items-center gap-1.5">
                                      <span className="font-mono font-semibold text-slate-900">
                                        {item.item_code}
                                      </span>
                                      <span className="rounded bg-white px-1.5 py-0.5 font-mono text-[10px] text-sky-800">
                                        {do_number}
                                      </span>
                                    </div>
                                    <div className="text-[11px] text-slate-600">
                                      Stock #{stock.id} · Max Returnable:{" "}
                                      <span className="font-mono font-semibold text-emerald-700">
                                        {formatDisplayQty(formatMilliToDecimal(maxMilli))}
                                      </span>
                                    </div>
                                  </div>
                                  <div className="flex items-center gap-1.5">
                                    <input
                                      type="text"
                                      inputMode="decimal"
                                      disabled={added}
                                      value={
                                        returnQtyDrafts[draftKey] ??
                                        formatMilliToDecimal(maxMilli)
                                      }
                                      onChange={(e) =>
                                        setReturnQtyDrafts((prev) => ({
                                          ...prev,
                                          [draftKey]: e.target.value,
                                        }))
                                      }
                                      className="w-20 rounded-md border border-slate-300 bg-white px-2 py-1 text-right font-mono text-xs disabled:bg-slate-100"
                                    />
                                    <button
                                      type="button"
                                      disabled={added}
                                      onClick={() =>
                                        addProjectAccessoryReturn({
                                          stock,
                                          doItem: item,
                                          doNumber: do_number,
                                          draftKey,
                                        })
                                      }
                                      className={`rounded-md px-2.5 py-1 text-xs font-semibold ${
                                        added
                                          ? "cursor-not-allowed bg-slate-100 text-slate-400"
                                          : "bg-sky-600 text-white hover:bg-sky-700"
                                      }`}
                                    >
                                      {added ? "In Cart" : "+ Return"}
                                    </button>
                                  </div>
                                </div>
                              );
                            })}
                          </div>
                        </div>
                      )}

                      {/* All out-passed accessory stock rows */}
                      <div>
                        <p className="mb-1.5 text-[11px] font-semibold uppercase tracking-wider text-slate-500">
                          All Out-Passed Accessory Stock Rows
                        </p>
                        <div className="space-y-1.5">
                          {filteredOutPassStock.length === 0 ? (
                            <p className="py-4 text-center text-xs text-slate-500">
                              No accessory stock rows currently have out_pass_qty &gt; 0.
                            </p>
                          ) : (
                            filteredOutPassStock.map((stock) => {
                              const added = inCartStockIds.has(stock.id);
                              const draftKey = `STK-${stock.id}`;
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
                                      {stock.collection_ref
                                        ? ` · Ref ${stock.collection_ref}`
                                        : ""}{" "}
                                      · Out-Passed:{" "}
                                      <span className="font-mono font-semibold text-amber-700">
                                        {formatDisplayQty(stock.out_pass_qty)}
                                      </span>
                                    </div>
                                  </div>
                                  <div className="flex items-center gap-1.5">
                                    <input
                                      type="text"
                                      inputMode="decimal"
                                      disabled={added}
                                      value={returnQtyDrafts[draftKey] ?? stock.out_pass_qty}
                                      onChange={(e) =>
                                        setReturnQtyDrafts((prev) => ({
                                          ...prev,
                                          [draftKey]: e.target.value,
                                        }))
                                      }
                                      className="w-20 rounded-md border border-slate-300 px-2 py-1 text-right font-mono text-xs disabled:bg-slate-100"
                                    />
                                    <button
                                      type="button"
                                      disabled={added}
                                      onClick={() =>
                                        addProjectAccessoryReturn({ stock, draftKey })
                                      }
                                      className={`rounded-md px-2.5 py-1 text-xs font-semibold ${
                                        added
                                          ? "cursor-not-allowed bg-slate-100 text-slate-400"
                                          : "bg-emerald-600 text-white hover:bg-emerald-700"
                                      }`}
                                    >
                                      {added ? "In Cart" : "+ Return"}
                                    </button>
                                  </div>
                                </div>
                              );
                            })
                          )}
                        </div>
                      </div>
                    </div>
                  )}
                </>
              ) : pickerTab === "ASSET" ? (
                /* FROM_SUPPLIER -> New Serialized Asset Unit Builder */
                <div className="space-y-3 p-1">
                  <p className="text-xs text-slate-600">
                    Add a brand-new serialized physical unit received from the supplier. It will be
                    created as <span className="font-semibold text-emerald-700">AVAILABLE</span>{" "}
                    and increment total Asset Units.
                  </p>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700">
                      Asset Product (SKU) <span className="text-rose-600">*</span>
                    </label>
                    <select
                      value={supAssetCode}
                      onChange={(e) => setSupAssetCode(e.target.value)}
                      className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
                    >
                      <option value="">Select active Asset SKU…</option>
                      {assetProducts.map((p) => (
                        <option key={p.id} value={p.item_code}>
                          {p.item_code} — {p.description} (Active: {p.active_units_count})
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div>
                      <label className="block text-xs font-semibold text-slate-700">
                        New Serial Number <span className="text-rose-600">*</span>
                      </label>
                      <input
                        type="text"
                        value={supSerialNumber}
                        onChange={(e) => setSupSerialNumber(e.target.value)}
                        placeholder="e.g., X-630BFM-09H"
                        className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 font-mono text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-slate-700">
                        Unit Label (optional)
                      </label>
                      <input
                        type="text"
                        value={supUnitLabel}
                        onChange={(e) => setSupUnitLabel(e.target.value)}
                        placeholder="e.g., Pump Unit #9"
                        className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-xs text-slate-900 focus:border-indigo-500 focus:outline-none"
                      />
                    </div>
                  </div>
                  <button
                    type="button"
                    onClick={addSupplierAssetReceipt}
                    className="rounded-md bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
                  >
                    + Add New Asset Unit to Cart
                  </button>
                </div>
              ) : (
                /* FROM_SUPPLIER -> Accessory Stock Receipt Builder */
                <div className="space-y-3 p-1">
                  <p className="text-xs text-slate-600">
                    Replenish an existing accessory stock lot or create a new collection batch.
                    Increases both <code className="rounded bg-slate-100 px-1">total_qty</code> and{" "}
                    <code className="rounded bg-slate-100 px-1">remaining_qty</code>.
                  </p>
                  <div>
                    <label className="block text-xs font-semibold text-slate-700">
                      Accessory Product (SKU) <span className="text-rose-600">*</span>
                    </label>
                    <select
                      value={supAccCode}
                      onChange={(e) => {
                        setSupAccCode(e.target.value);
                        setSupStockId("");
                      }}
                      className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 focus:border-emerald-500 focus:outline-none"
                    >
                      <option value="">Select active Accessories SKU…</option>
                      {accessoryProducts.map((p) => (
                        <option key={p.id} value={p.item_code}>
                          {p.item_code} — {p.description} (Rem:{" "}
                          {formatDisplayQty(p.stock_remaining_qty)} {p.uom})
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div>
                      <label className="block text-xs font-semibold text-slate-700">
                        Target Stock Row
                      </label>
                      <select
                        value={supStockId}
                        onChange={(e) => setSupStockId(e.target.value)}
                        disabled={!supAccCode}
                        className="mt-1 w-full rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs text-slate-900 disabled:bg-slate-100"
                      >
                        <option value="">Create / Match by Collection Ref</option>
                        {supplierStockOptionsForProduct.map((s) => (
                          <option key={s.id} value={String(s.id)}>
                            Stock #{s.id} ({s.collection_ref ?? "No Ref"}) — Rem{" "}
                            {formatDisplayQty(s.remaining_qty)}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-slate-700">
                        Receipt Qty (up to 3 decimals) <span className="text-rose-600">*</span>
                      </label>
                      <input
                        type="text"
                        inputMode="decimal"
                        value={supAccQty}
                        onChange={(e) => setSupAccQty(e.target.value)}
                        placeholder="e.g., 10.500"
                        className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 text-right font-mono text-xs text-slate-900 focus:border-emerald-500 focus:outline-none"
                      />
                    </div>
                  </div>
                  {!supStockId && (
                    <div>
                      <label className="block text-xs font-semibold text-slate-700">
                        Collection Ref (optional — defaults to CO#)
                      </label>
                      <input
                        type="text"
                        value={supCollectionRef}
                        onChange={(e) => setSupCollectionRef(e.target.value)}
                        placeholder="Leave blank to use auto CO#"
                        className="mt-1 w-full rounded-md border border-slate-300 px-3 py-1.5 font-mono text-xs text-slate-900 focus:border-emerald-500 focus:outline-none"
                      />
                    </div>
                  )}
                  <button
                    type="button"
                    onClick={addSupplierAccessoryReceipt}
                    className="rounded-md bg-emerald-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
                  >
                    + Add Stock Receipt to Cart
                  </button>
                </div>
              )}
            </div>
          </div>

          {/* Right Panel: Collection Cart (5 cols) */}
          <div className="flex flex-col rounded-xl border border-slate-200 bg-slate-50/70 lg:col-span-5">
            <div className="flex items-center justify-between border-b border-slate-200 px-4 py-2.5">
              <div>
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-700">
                  Collection Cart ({cart.length})
                </h3>
                <p className="text-[11px] text-slate-500">
                  {sourceType === "FROM_PROJECT" ? "Project Returns" : "Supplier Receipts"}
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
                  Add items on the left to build this Collection Order.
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
                            {line.mode === "FROM_PROJECT" && line.do_number
                              ? ` · Linked ${line.do_number}`
                              : line.mode === "FROM_SUPPLIER"
                                ? " · New AVAILABLE unit"
                                : ""}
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
                  const maxMilli =
                    line.mode === "FROM_PROJECT"
                      ? (parseDecimalToMilli(line.max_returnable_qty) ?? 0n)
                      : null;
                  const invalid =
                    qtyMilli === null ||
                    qtyMilli <= 0n ||
                    (maxMilli !== null && qtyMilli > maxMilli);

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
                            {line.accessory_stock_id
                              ? `Stock #${line.accessory_stock_id}`
                              : `New/Match Ref: ${line.collection_ref ?? "Auto CO#"}`}
                            {line.mode === "FROM_PROJECT" && line.do_number
                              ? ` · ${line.do_number}`
                              : ""}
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
                          onChange={(e) => updateCartQty(line.key, e.target.value)}
                          className="w-24 rounded-md border border-slate-300 px-2 py-1 text-right font-mono text-xs"
                        />
                        {line.mode === "FROM_PROJECT" ? (
                          <span className="text-[11px] text-slate-500">
                            Max:{" "}
                            <span className="font-mono font-semibold">
                              {formatDisplayQty(line.max_returnable_qty)}
                            </span>
                          </span>
                        ) : (
                          <span className="text-[11px] font-medium text-emerald-700">
                            +Total &amp; +Remaining
                          </span>
                        )}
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
            {submitting ? "Recording CO…" : "Create Collection Order"}
          </button>
        </div>
      </form>
    </Modal>
  );
}
