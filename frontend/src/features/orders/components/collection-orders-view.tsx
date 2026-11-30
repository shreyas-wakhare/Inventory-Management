"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { ErrorBanner } from "@/components/ui/error-banner";
import { PaginationBar } from "@/components/ui/pagination-bar";
import {
  getCollectionSourceTone,
  StatusBadge,
} from "@/components/ui/status-badge";
import { formatDisplayQty } from "@/lib/decimal";
import { useCollectionOrdersData } from "../hooks/use-orders";
import type {
  CollectionOrderDetail,
  CollectionSourceType,
} from "../types/orders.types";
import { CollectionOrderCartModal } from "./collection-order-cart-modal";
import { CollectionOrderDetailModal } from "./collection-order-detail-modal";

export function CollectionOrdersView() {
  const [page, setPage] = useState(1);
  const [pageSize] = useState(25);
  const [sourceFilter, setSourceFilter] = useState<"" | CollectionSourceType>("");
  const [searchInput, setSearchInput] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");

  const { items, meta, summary, loading, error, refresh } =
    useCollectionOrdersData({
      page,
      page_size: pageSize,
      source_type: sourceFilter || undefined,
      search: appliedSearch || undefined,
    });

  const [cartModalOpen, setCartModalOpen] = useState(false);
  const [cartSource, setCartSource] =
    useState<CollectionSourceType>("FROM_PROJECT");
  const [detailCoId, setDetailCoId] = useState<number | null>(null);
  const [lastCreated, setLastCreated] = useState<CollectionOrderDetail | null>(null);

  function openNewCo(source: CollectionSourceType) {
    setCartSource(source);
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
            Collection Orders (CO)
          </h1>
          <p className="mt-1 text-sm text-slate-600">
            Inbound equipment returns from project sites and new stock receipts from
            suppliers (<code className="rounded bg-slate-100 px-1.5 py-0.5 text-xs">/api/v1/co</code>).
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => openNewCo("FROM_PROJECT")}
            className="rounded-lg bg-sky-600 px-3.5 py-2 text-xs font-semibold text-white hover:bg-sky-700"
          >
            + New CO (From Project)
          </button>
          <button
            type="button"
            onClick={() => openNewCo("FROM_SUPPLIER")}
            className="rounded-lg border border-emerald-300 bg-emerald-50 px-3.5 py-2 text-xs font-semibold text-emerald-900 hover:bg-emerald-100"
          >
            + New CO (From Supplier)
          </button>
        </div>
      </header>

      {/* Summary KPI Cards */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-5">
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">Total COs</p>
          <p className="mt-2 text-2xl font-semibold text-slate-900">
            {summary ? summary.total_cos : "—"}
          </p>
          <p className="mt-0.5 text-[11px] text-slate-500">
            {summary ? `${summary.total_line_items} line items` : "Loading…"}
          </p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">From Project</p>
          <p className="mt-2 text-2xl font-semibold text-sky-700">
            {summary ? summary.from_project_count : "—"}
          </p>
          <p className="mt-0.5 text-[11px] text-slate-500">Site returns</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">From Supplier</p>
          <p className="mt-2 text-2xl font-semibold text-emerald-700">
            {summary ? summary.from_supplier_count : "—"}
          </p>
          <p className="mt-0.5 text-[11px] text-slate-500">Vendor receipts</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">Collected Asset Lines</p>
          <p className="mt-2 text-2xl font-semibold text-indigo-700">
            {summary ? summary.collected_asset_lines : "—"}
          </p>
          <p className="mt-0.5 text-[11px] text-slate-500">Returned &amp; received units</p>
        </div>
        <div className="rounded-xl border border-slate-200 bg-white p-4">
          <p className="text-xs font-medium text-slate-500">Collected Accessory Qty</p>
          <p className="mt-2 text-2xl font-semibold text-emerald-700">
            {summary ? formatDisplayQty(summary.total_collected_accessory_qty) : "—"}
          </p>
          <p className="mt-0.5 text-[11px] text-slate-500">Total inbound qty</p>
        </div>
      </div>

      {/* Success Banner */}
      {lastCreated && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs text-emerald-900">
          <div>
            <span className="font-semibold">
              Collection Order {lastCreated.co_number} recorded
            </span>{" "}
            ({lastCreated.source_type === "FROM_PROJECT"
              ? `Project ${lastCreated.project_code}`
              : `Supplier ${lastCreated.supplier_name}`}
            , {lastCreated.items_count} line{lastCreated.items_count === 1 ? "" : "s"}). Live
            inventory synced across{" "}
            <Link href="/products" className="font-semibold underline">
              Products
            </Link>
            ,{" "}
            <Link href="/asset-units" className="font-semibold underline">
              Asset Units
            </Link>
            ,{" "}
            <Link href="/accessory-stock" className="font-semibold underline">
              Accessory Stock
            </Link>
            , and{" "}
            <Link href="/do" className="font-semibold underline">
              Delivery Orders
            </Link>
            .
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={() => setDetailCoId(lastCreated.id)}
              className="rounded-md bg-emerald-700 px-2.5 py-1 font-semibold text-white hover:bg-emerald-800"
            >
              View {lastCreated.co_number}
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
              { value: "", label: "All Sources" },
              { value: "FROM_PROJECT", label: "From Project" },
              { value: "FROM_SUPPLIER", label: "From Supplier" },
            ] as const
          ).map((opt) => (
            <button
              key={opt.value || "ALL"}
              type="button"
              onClick={() => {
                setSourceFilter(opt.value);
                setPage(1);
              }}
              className={`rounded-md px-3 py-1.5 text-xs font-semibold transition ${
                sourceFilter === opt.value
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
            placeholder="Search CO#, project, supplier, remarks…"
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

      {/* CO Directory Table */}
      <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
        <div className="overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-left text-sm">
            <thead className="bg-slate-50 text-xs font-semibold uppercase tracking-wider text-slate-500">
              <tr>
                <th className="px-4 py-3">CO Number</th>
                <th className="px-4 py-3">Source</th>
                <th className="px-4 py-3">Project / Supplier</th>
                <th className="px-4 py-3">Collection Date</th>
                <th className="px-4 py-3 text-right">Lines</th>
                <th className="px-4 py-3 text-right">Total Qty</th>
                <th className="px-4 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {loading && items.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-sm text-slate-500">
                    Loading collection orders…
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={7} className="px-4 py-10 text-center text-sm text-slate-500">
                    No collection orders recorded yet. Use &ldquo;+ New CO&rdquo; above to log a
                    project return or supplier receipt.
                  </td>
                </tr>
              ) : (
                items.map((order) => (
                  <tr key={order.id} className="hover:bg-slate-50/70">
                    <td className="px-4 py-3">
                      <button
                        type="button"
                        onClick={() => setDetailCoId(order.id)}
                        className="font-mono text-sm font-semibold text-emerald-700 hover:underline"
                      >
                        {order.co_number}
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
                          order.source_type === "FROM_PROJECT"
                            ? "From Project"
                            : "From Supplier"
                        }
                        tone={getCollectionSourceTone(order.source_type)}
                      />
                    </td>
                    <td className="px-4 py-3 text-xs">
                      {order.source_type === "FROM_PROJECT" ? (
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
                      {order.collection_date ?? "—"}
                    </td>
                    <td className="px-4 py-3 text-right text-xs text-slate-700">
                      <span className="font-semibold text-slate-900">
                        {order.items_count}
                      </span>
                      <div className="text-[11px] text-slate-500">
                        {order.asset_lines_count}A / {order.accessory_lines_count}Acc
                      </div>
                    </td>
                    <td className="px-4 py-3 text-right font-mono text-xs font-semibold text-emerald-700">
                      {formatDisplayQty(order.total_qty)}
                    </td>
                    <td className="px-4 py-3 text-right">
                      <button
                        type="button"
                        onClick={() => setDetailCoId(order.id)}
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
      <CollectionOrderCartModal
        open={cartModalOpen}
        initialSource={cartSource}
        onClose={() => setCartModalOpen(false)}
        onCreated={(created) => {
          setLastCreated(created);
          refresh();
        }}
      />
      <CollectionOrderDetailModal
        coId={detailCoId}
        onClose={() => setDetailCoId(null)}
      />
    </section>
  );
}
