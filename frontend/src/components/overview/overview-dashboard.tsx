"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { SystemHealthBadge } from "@/components/feedback/system-health-badge";
import { ErrorBanner } from "@/components/ui/error-banner";
import {
  accessoryStockService,
  type AccessoryStockSummary,
} from "@/features/accessory-stock";
import { assetUnitsService, type AssetUnitSummary } from "@/features/asset-units";
import {
  collectionOrdersService,
  deliveryOrdersService,
  type CollectionOrderSummary,
  type DeliveryOrderSummary,
} from "@/features/orders";
import { formatDisplayQty } from "@/lib/decimal";
import {
  subscribeInventoryChanged,
  subscribeWindowFocus,
} from "@/lib/inventory-events";

interface OverviewData {
  assetUnits: AssetUnitSummary;
  accessoryStock: AccessoryStockSummary;
  deliveryOrders: DeliveryOrderSummary;
  collectionOrders: CollectionOrderSummary;
}

export function OverviewDashboard() {
  const [data, setData] = useState<OverviewData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [reloadTick, setReloadTick] = useState(0);

  const refresh = useCallback(() => setReloadTick((t) => t + 1), []);

  useEffect(() => {
    const unsubEvents = subscribeInventoryChanged(
      ["asset-units", "accessory-stock", "do", "co"],
      refresh,
    );
    const unsubFocus = subscribeWindowFocus(refresh);
    return () => {
      unsubEvents();
      unsubFocus();
    };
  }, [refresh]);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);

    Promise.all([
      assetUnitsService.getSummary(controller.signal),
      accessoryStockService.getSummary(controller.signal),
      deliveryOrdersService.getSummary(controller.signal),
      collectionOrdersService.getSummary(controller.signal),
    ])
      .then(([unitRes, stockRes, doRes, coRes]) => {
        setData({
          assetUnits: unitRes.data,
          accessoryStock: stockRes.data,
          deliveryOrders: doRes.data,
          collectionOrders: coRes.data,
        });
      })
      .catch((err: unknown) => {
        if (err instanceof DOMException && err.name === "AbortError") return;
        setError(err);
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      });

    return () => controller.abort();
  }, [reloadTick]);

  return (
    <section className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Inventory Operations Overview
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Live active telemetry across{" "}
            <code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs">asset_units</code>,{" "}
            <code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs">accessory_stock</code>,{" "}
            <code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs">delivery_orders</code>, and{" "}
            <code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs">collection_orders</code>.
          </p>
        </div>
        <button
          type="button"
          onClick={refresh}
          className="rounded-md border border-slate-300 bg-white px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          Refresh Metrics
        </button>
      </header>

      <SystemHealthBadge />
      <ErrorBanner error={error} onRetry={refresh} />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {/* Asset Units Card */}
        <div className="flex min-w-0 flex-col justify-between rounded-xl border border-slate-200 bg-white p-5">
          <div>
            <div className="flex items-center justify-between gap-2">
              <p className="truncate text-xs font-semibold uppercase tracking-wider text-slate-500">
                Serialized Equipment
              </p>
              <span className="shrink-0 rounded-full bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-600">
                /asset-units
              </span>
            </div>
            <p className="mt-3 text-3xl font-semibold text-slate-900">
              {loading && !data ? "…" : (data?.assetUnits.total ?? "—")}
            </p>
            <p className="mt-1 text-xs text-slate-500">
              Active physical units across{" "}
              {loading && !data ? "…" : (data?.assetUnits.unique_item_codes ?? "—")} Asset SKUs
              {data && data.assetUnits.inactive_count > 0
                ? ` · ${data.assetUnits.inactive_count} archived`
                : ""}
            </p>

            <dl className="mt-4 grid grid-cols-2 gap-3 border-t border-slate-100 pt-4 text-xs">
              <div className="min-w-0">
                <dt className="text-slate-500">Available</dt>
                <dd className="mt-0.5 text-base font-semibold text-emerald-700">
                  {loading && !data ? "…" : (data?.assetUnits.by_status?.AVAILABLE ?? 0)}
                </dd>
              </div>
              <div className="min-w-0">
                <dt className="text-slate-500">Delivered</dt>
                <dd className="mt-0.5 text-base font-semibold text-amber-700">
                  {loading && !data ? "…" : (data?.assetUnits.by_status?.DELIVERED ?? 0)}
                </dd>
              </div>
            </dl>
          </div>
          <Link
            href="/asset-units"
            className="mt-5 inline-flex items-center justify-center rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-100"
          >
            Open Asset Units →
          </Link>
        </div>

        {/* Accessory Stock Card */}
        <div className="flex min-w-0 flex-col justify-between rounded-xl border border-slate-200 bg-white p-5">
          <div>
            <div className="flex items-center justify-between gap-2">
              <p className="truncate text-xs font-semibold uppercase tracking-wider text-slate-500">
                Accessory Balances
              </p>
              <span className="shrink-0 rounded-full bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-600">
                /accessory-stock
              </span>
            </div>
            <p className="mt-3 text-3xl font-semibold text-slate-900">
              {loading && !data ? "…" : (data?.accessoryStock.row_count ?? "—")}
            </p>
            <p className="mt-1 text-xs text-slate-500">
              Active stock rows across{" "}
              {loading && !data ? "…" : (data?.accessoryStock.unique_item_codes ?? "—")} unique
              accessory codes
              {data && data.accessoryStock.inactive_row_count > 0
                ? ` · ${data.accessoryStock.inactive_row_count} archived`
                : ""}
            </p>

            <dl className="mt-4 grid grid-cols-3 gap-2 border-t border-slate-100 pt-4 text-xs">
              <div className="min-w-0">
                <dt className="text-slate-500">Total</dt>
                <dd className="mt-0.5 truncate font-mono text-sm font-semibold text-slate-900">
                  {loading && !data
                    ? "…"
                    : data
                      ? formatDisplayQty(data.accessoryStock.total_qty)
                      : "—"}
                </dd>
              </div>
              <div className="min-w-0">
                <dt className="text-slate-500">Out Pass</dt>
                <dd className="mt-0.5 truncate font-mono text-sm font-semibold text-amber-700">
                  {loading && !data
                    ? "…"
                    : data
                      ? formatDisplayQty(data.accessoryStock.out_pass_qty)
                      : "—"}
                </dd>
              </div>
              <div className="min-w-0">
                <dt className="text-slate-500">Remaining</dt>
                <dd className="mt-0.5 truncate font-mono text-sm font-semibold text-emerald-700">
                  {loading && !data
                    ? "…"
                    : data
                      ? formatDisplayQty(data.accessoryStock.remaining_qty)
                      : "—"}
                </dd>
              </div>
            </dl>
          </div>
          <Link
            href="/accessory-stock"
            className="mt-5 inline-flex items-center justify-center rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-100"
          >
            Open Accessory Stock →
          </Link>
        </div>

        {/* Delivery Orders (DO) Card */}
        <div className="flex min-w-0 flex-col justify-between rounded-xl border border-slate-200 bg-white p-5">
          <div>
            <div className="flex items-center justify-between gap-2">
              <p className="truncate text-xs font-semibold uppercase tracking-wider text-slate-500">
                Delivery Orders (DO)
              </p>
              <span className="shrink-0 rounded-full bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-600">
                /do
              </span>
            </div>
            <p className="mt-3 text-3xl font-semibold text-slate-900">
              {loading && !data ? "…" : (data?.deliveryOrders.total_dos ?? "—")}
            </p>
            <p className="mt-1 text-xs text-slate-500">
              {loading && !data ? "…" : (data?.deliveryOrders.to_project_count ?? 0)} To Project ·{" "}
              {loading && !data ? "…" : (data?.deliveryOrders.to_supplier_count ?? 0)} To Supplier
            </p>

            <dl className="mt-4 grid grid-cols-2 gap-3 border-t border-slate-100 pt-4 text-xs">
              <div className="min-w-0">
                <dt className="text-slate-500">Active DO Assets</dt>
                <dd className="mt-0.5 text-base font-semibold text-indigo-700">
                  {loading && !data ? "…" : (data?.deliveryOrders.active_asset_lines ?? 0)}
                </dd>
              </div>
              <div className="min-w-0">
                <dt className="text-slate-500">Delivered Acc. Qty</dt>
                <dd className="mt-0.5 truncate font-mono text-base font-semibold text-amber-700">
                  {loading && !data
                    ? "…"
                    : data
                      ? formatDisplayQty(data.deliveryOrders.total_delivered_accessory_qty)
                      : "0"}
                </dd>
              </div>
            </dl>
          </div>
          <Link
            href="/do"
            className="mt-5 inline-flex items-center justify-center rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-100"
          >
            Open Delivery Orders →
          </Link>
        </div>

        {/* Collection Orders (CO) Card */}
        <div className="flex min-w-0 flex-col justify-between rounded-xl border border-slate-200 bg-white p-5">
          <div>
            <div className="flex items-center justify-between gap-2">
              <p className="truncate text-xs font-semibold uppercase tracking-wider text-slate-500">
                Collection Orders (CO)
              </p>
              <span className="shrink-0 rounded-full bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-600">
                /co
              </span>
            </div>
            <p className="mt-3 text-3xl font-semibold text-slate-900">
              {loading && !data ? "…" : (data?.collectionOrders.total_cos ?? "—")}
            </p>
            <p className="mt-1 text-xs text-slate-500">
              {loading && !data ? "…" : (data?.collectionOrders.from_project_count ?? 0)} From Project ·{" "}
              {loading && !data ? "…" : (data?.collectionOrders.from_supplier_count ?? 0)} From Supplier
            </p>

            <dl className="mt-4 grid grid-cols-2 gap-3 border-t border-slate-100 pt-4 text-xs">
              <div className="min-w-0">
                <dt className="text-slate-500">Collected Assets</dt>
                <dd className="mt-0.5 text-base font-semibold text-indigo-700">
                  {loading && !data ? "…" : (data?.collectionOrders.collected_asset_lines ?? 0)}
                </dd>
              </div>
              <div className="min-w-0">
                <dt className="text-slate-500">Collected Acc. Qty</dt>
                <dd className="mt-0.5 truncate font-mono text-base font-semibold text-emerald-700">
                  {loading && !data
                    ? "…"
                    : data
                      ? formatDisplayQty(data.collectionOrders.total_collected_accessory_qty)
                      : "0"}
                </dd>
              </div>
            </dl>
          </div>
          <Link
            href="/co"
            className="mt-5 inline-flex items-center justify-center rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-800 hover:bg-slate-100"
          >
            Open Collection Orders →
          </Link>
        </div>
      </div>
    </section>
  );
}
