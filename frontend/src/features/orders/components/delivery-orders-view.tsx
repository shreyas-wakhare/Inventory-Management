"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { ErrorBanner } from "@/components/ui/error-banner";
import { PaginationBar } from "@/components/ui/pagination-bar";
import {
  getDeliveryDestinationTone,
  StatusBadge,
} from "@/components/ui/status-badge";
import { formatDisplayQty } from "@/lib/decimal";
import { useDeliveryOrdersData } from "../hooks/use-orders";
import type {
  DeliveryDestinationType,
  DeliveryOrderDetail,
} from "../types/orders.types";
import { DeliveryOrderCartModal } from "./delivery-order-cart-modal";
import { DeliveryOrderDetailModal } from "./delivery-order-detail-modal";

export function DeliveryOrdersView() {
  const [page, setPage] = useState(1);
  const [pageSize] = useState(25);
  const [destinationFilter, setDestinationFilter] = useState<
    "" | DeliveryDestinationType
  >("");
  const [searchInput, setSearchInput] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");

  const { items, meta, summary, loading, error, refresh } = useDeliveryOrdersData({
    page,
    page_size: pageSize,
    destination_type: destinationFilter || undefined,
    search: appliedSearch || undefined,
  });

  const [cartModalOpen, setCartModalOpen] = useState(false);
  const [cartDestination, setCartDestination] =
    useState<DeliveryDestinationType>("TO_PROJECT");
  const [detailDoId, setDetailDoId] = useState<number | null>(null);
  const [lastCreated, setLastCreated] = useState<DeliveryOrderDetail | null>(null);

  function openNewDo(destination: DeliveryDestinationType) {
    setCartDestination(destination);
    setCartModalOpen(true);
  }

  function handleSearchSubmit(event: FormEvent) {
    event.preventDefault();
    setPage(1);
    setAppliedSearch(searchInput.trim());
  }

  return (
    <section className="space-y-6">
      {/* Page Header */}
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-slate-900">
            Delivery Orders (DO)
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Outbound equipment &amp; accessory dispatches to project sites or external
            suppliers (<code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs">/api/v1/do</code>).
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => openNewDo("TO_PROJECT")}
            className="rounded-lg bg-indigo-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-indigo-700"
          >
            + New DO (To Project)
          </button>
          <button
            type="button"
            onClick={() => openNewDo("TO_SUPPLIER")}
            className="rounded-lg border border-amber-300 bg-amber-50 px-3.5 py-2 text-xs font-semibold text-amber-900 hover:bg-amber-100"
          >
            + New DO (To Supplier)
          </button>
        </div>
      </header>

      {/* Summary KPI Cards */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">Total DOs</p>
          <p className="mt-2 text-2xl font-semibold text-slate-900">
            {summary ? summary.total_dos : "—"}
          </p>
          <p className="mt-0.5 text-[11px] text-slate-500">
            {summary ? `${summary.total_line_items} line items` : "Loading…"}
          </p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">To Project</p>
          <p className="mt-2 text-2xl font-semibold text-indigo-700">
            {summary ? summary.to_project_count : "—"}
          </p>
          <p className="mt-0.5 text-[11px] text-slate-500">Site dispatches</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">To Supplier</p>
          <p className="mt-2 text-2xl font-semibold text-amber-700">
            {summary ? summary.to_supplier_count : "—"}
          </p>
          <p className="mt-0.5 text-[11px] text-slate-500">Vendor dispatches</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">Active Asset Lines</p>
          <p className="mt-2 text-2xl font-semibold text-slate-900">
            {summary ? summary.active_asset_lines : "—"}
          </p>
          <p className="mt-0.5 text-[11px] text-slate-500">Unreturned DO units</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">Delivered Accessory Qty</p>
          <p className="mt-2 text-2xl font-semibold text-sky-700">
            {summary ? formatDisplayQty(summary.total_delivered_accessory_qty) : "—"}
          </p>
          <p className="mt-0.5 text-[11px] text-slate-500">
            {summary
              ? `Returned: ${formatDisplayQty(summary.returned_accessory_qty)}`
              : "Loading…"}
          </p>
        </div>
      </div>

      {/* Success Feedback Banner */}
      {lastCreated && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-900">
          <div>
            <span className="font-semibold">
              Delivery Order {lastCreated.do_number} created
            </span>{" "}
            ({lastCreated.destination_type === "TO_PROJECT"
              ? `Project ${lastCreated.project_code}`
              : `Supplier ${lastCreated.supplier_name}`}
            , {lastCreated.items_count} line{lastCreated.items_count === 1 ? "" : "s"}). Live
            inventory counts synced across{" "}
            <Link href="/products" className="font-semibold underline">
              Products
            </Link>
            ,{" "}
            <Link href="/asset-units" className="font-semibold underline">
              Asset Units
            </Link>
            , and{" "}
            <Link href="/accessory-stock" className="font-semibold underline">
              Accessory Stock
            </Link>
            .
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setDetailDoId(lastCreated.id)}
              className="rounded-md bg-emerald-700 px-2.5 py-1 font-semibold text-white hover:bg-emerald-800"
            >
              View {lastCreated.do_number}
            </button>
            <button
              type="button"
              onClick={() => setLastCreated(null)}
              className="text-emerald-700 hover:underline"
            >
              Dismiss
            </button>
          </div>
        </div>
      )}

      <ErrorBanner error={error} onRetry={refresh} />

      {/* Filter Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4">
        <div className="flex flex-wrap items-center gap-2">
          {(
            [
              { value: "", label: "All Destinations" },
              { value: "TO_PROJECT", label: "To Project" },
              { value: "TO_SUPPLIER", label: "To Supplier" },
            ] as const
          ).map((opt) => (
            <button
              key={opt.value || "ALL"}
              type="button"
              onClick={() => {
                setDestinationFilter(opt.value);
                setPage(1);
              }}
              className={`rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                destinationFilter === opt.value
                  ? "bg-slate-900 text-white"
                  : "border border-slate-200 bg-slate-50 text-slate-700 hover:bg-slate-100"
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>

        <form onSubmit={handleSearchSubmit} className="flex items-center gap-2">
          <input
            type="text"
            value={searchInput}
            onChange={(e) => setSearchInput(e.target.value)}
            placeholder="Search DO#, project, supplier, remarks…"
            className="w-64 rounded-md border border-slate-300 px-3 py-1.5 text-xs text-slate-900 focus:border-slate-500 focus:outline-none"
          />
          <button
            type="submit"
            className="rounded-md bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
          >
            Search
          </button>
          {appliedSearch && (
            <button
              type="button"
              onClick={() => {
                setSearchInput("");
                setAppliedSearch("");
                setPage(1);
              }}
              className="rounded-md border border-slate-300 px-2.5 py-1.5 text-xs font-medium text-slate-600 hover:bg-slate-50"
            >
              Reset
            </button>
          )}
        </form>
      </div>

      {/* DO Directory Table */}
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-3">DO Number</th>
                <th className="px-4 py-3">Destination</th>
                <th className="px-4 py-3">Project / Supplier</th>
                <th className="px-4 py-3">Delivery Date</th>
                <th className="px-4 py-3 text-right">Lines</th>
                <th className="px-4 py-3 text-right">Total Qty</th>
                <th className="px-4 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading && items.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-sm text-slate-500">
                    Loading delivery orders…
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-sm text-slate-500">
                    No delivery orders found matching your current filter.
                  </td>
                </tr>
              ) : (
                items.map((order) => (
                  <tr key={order.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3">
                      <button
                        type="button"
                        onClick={() => setDetailDoId(order.id)}
                        className="font-mono text-sm font-semibold text-indigo-700 hover:underline"
                      >
                        {order.do_number}
                      </button>
                      {order.remarks && (
                        <div className="mt-0.5 max-w-xs truncate text-xs text-slate-500">
                          {order.remarks}
                        </div>
                      )}
                    </td>
                    <td className="px-4 py-3">
                      <StatusBadge
                        label={
                          order.destination_type === "TO_PROJECT"
                            ? "To Project"
                            : "To Supplier"
                        }
                        tone={getDeliveryDestinationTone(order.destination_type)}
                      />
                    </td>
                    <td className="px-4 py-3 text-xs">
                      {order.destination_type === "TO_PROJECT" ? (
                        <div>
                          <span className="font-mono font-semibold text-slate-900">
                            {order.project_code}
                          </span>
                          {order.project_name && (
                            <div className="text-slate-500">{order.project_name}</div>
                          )}
                        </div>
                      ) : (
                        <span className="font-medium text-slate-900">
                          {order.supplier_name ?? "—"}
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3 font-mono text-xs text-slate-700">
                      {order.delivery_date ?? "—"}
                    </td>
                    <td className="px-4 py-3 text-right text-xs text-slate-700">
                      <span className="font-semibold text-slate-900">
                        {order.items_count}
                      </span>
                      <div className="text-[11px] text-slate-500">
                        {order.asset_lines_count}A / {order.accessory_lines_count}Acc
                      </div>
                    </td>
                    <td className="px-4 py-3 text-right font-mono text-xs font-semibold text-slate-900">
                      {formatDisplayQty(order.total_qty)}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <button
                        type="button"
                        onClick={() => setDetailDoId(order.id)}
                        className="rounded-md border border-slate-300 bg-white px-2.5 py-1 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                      >
                        View Detail
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
        <PaginationBar meta={meta} onPageChange={setPage} />
      </div>

      {/* Modals */}
      <DeliveryOrderCartModal
        open={cartModalOpen}
        initialDestination={cartDestination}
        onClose={() => setCartModalOpen(false)}
        onCreated={(created) => {
          setLastCreated(created);
          refresh();
        }}
      />
      <DeliveryOrderDetailModal
        doId={detailDoId}
        onClose={() => setDetailDoId(null)}
      />
    </section>
  );
}
