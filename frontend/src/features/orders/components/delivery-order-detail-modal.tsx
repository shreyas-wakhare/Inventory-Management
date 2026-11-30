"use client";

import { useEffect, useState } from "react";
import { ErrorBanner } from "@/components/ui/error-banner";
import { Modal } from "@/components/ui/modal";
import {
  getDeliveryDestinationTone,
  StatusBadge,
} from "@/components/ui/status-badge";
import { formatDisplayQty } from "@/lib/decimal";
import { deliveryOrdersService } from "../services/orders.service";
import type { DeliveryOrderDetail } from "../types/orders.types";

interface DeliveryOrderDetailModalProps {
  doId: number | null;
  onClose: () => void;
}

export function DeliveryOrderDetailModal({
  doId,
  onClose,
}: DeliveryOrderDetailModalProps) {
  const [detail, setDetail] = useState<DeliveryOrderDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<unknown>(null);

  useEffect(() => {
    if (doId === null) {
      setDetail(null);
      setError(null);
      return;
    }

    const controller = new AbortController();
    setLoading(true);
    setError(null);

    deliveryOrdersService
      .getById(doId, controller.signal)
      .then((res) => setDetail(res.data))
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
  }, [doId]);

  return (
    <Modal
      open={doId !== null}
      title={detail ? `Delivery Order ${detail.do_number}` : "Delivery Order Detail"}
      subtitle={
        detail
          ? detail.destination_type === "TO_PROJECT"
            ? `Outbound to Project: ${detail.project_code}${detail.project_name ? ` — ${detail.project_name}` : ""}`
            : `Outbound to Supplier: ${detail.supplier_name ?? "—"}`
          : "Loading delivery order lines…"
      }
      onClose={onClose}
      maxWidthClass="max-w-4xl"
    >
      <div className="space-y-5">
        <ErrorBanner error={error} />

        {loading && !detail ? (
          <div className="py-10 text-center text-sm text-slate-500">
            Loading delivery order details…
          </div>
        ) : detail ? (
          <>
            <div className="grid grid-cols-2 gap-3 rounded-lg border border-slate-200 bg-slate-50 p-4 text-xs sm:grid-cols-4">
              <div>
                <p className="font-semibold uppercase tracking-wider text-slate-500">
                  Destination
                </p>
                <div className="mt-1">
                  <StatusBadge
                    label={detail.destination_type === "TO_PROJECT" ? "To Project" : "To Supplier"}
                    tone={getDeliveryDestinationTone(detail.destination_type)}
                  />
                </div>
              </div>
              <div>
                <p className="font-semibold uppercase tracking-wider text-slate-500">
                  {detail.destination_type === "TO_PROJECT" ? "Project" : "Supplier"}
                </p>
                <p className="mt-1 font-medium text-slate-900">
                  {detail.destination_type === "TO_PROJECT"
                    ? `${detail.project_code ?? "—"}${detail.project_name ? ` (${detail.project_name})` : ""}`
                    : (detail.supplier_name ?? "—")}
                </p>
              </div>
              <div>
                <p className="font-semibold uppercase tracking-wider text-slate-500">
                  Delivery Date
                </p>
                <p className="mt-1 font-mono font-medium text-slate-900">
                  {detail.delivery_date ?? "—"}
                </p>
              </div>
              <div>
                <p className="font-semibold uppercase tracking-wider text-slate-500">
                  Recorded By
                </p>
                <p className="mt-1 font-medium text-slate-900">
                  {detail.created_by ?? "—"}
                </p>
              </div>
            </div>

            {detail.remarks && (
              <div className="rounded-lg border border-slate-200 bg-white px-4 py-2.5 text-xs text-slate-700">
                <span className="font-semibold text-slate-500">Remarks: </span>
                {detail.remarks}
              </div>
            )}

            <div className="grid grid-cols-3 gap-3 text-center">
              <div className="rounded-lg border border-slate-200 bg-white p-3">
                <p className="text-[11px] font-semibold uppercase text-slate-500">
                  Asset Lines
                </p>
                <p className="mt-1 text-lg font-semibold text-indigo-700">
                  {detail.asset_lines_count}
                </p>
              </div>
              <div className="rounded-lg border border-slate-200 bg-white p-3">
                <p className="text-[11px] font-semibold uppercase text-slate-500">
                  Accessory Lines
                </p>
                <p className="mt-1 text-lg font-semibold text-sky-700">
                  {detail.accessory_lines_count}
                </p>
              </div>
              <div className="rounded-lg border border-slate-200 bg-white p-3">
                <p className="text-[11px] font-semibold uppercase text-slate-500">
                  Total Dispatched Qty
                </p>
                <p className="mt-1 text-lg font-semibold text-slate-900">
                  {formatDisplayQty(detail.total_qty)}
                </p>
              </div>
            </div>

            <div className="overflow-x-auto rounded-lg border border-slate-200">
              <table className="min-w-full divide-y divide-slate-200 text-left text-xs">
                <thead className="bg-slate-50 font-semibold uppercase tracking-wider text-slate-500">
                  <tr>
                    <th className="px-3 py-2.5">Type</th>
                    <th className="px-3 py-2.5">Item Code &amp; Description</th>
                    <th className="px-3 py-2.5">Serial / Stock Ref</th>
                    <th className="px-3 py-2.5 text-right">Delivered Qty</th>
                    <th className="px-3 py-2.5 text-right">Returned Qty</th>
                    <th className="px-3 py-2.5">Return Status</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100 bg-white">
                  {detail.items.map((item) => (
                    <tr key={item.id} className="hover:bg-slate-50/70">
                      <td className="px-3 py-2.5">
                        <StatusBadge
                          label={item.line_type}
                          tone={item.line_type === "ASSET" ? "indigo" : "sky"}
                        />
                      </td>
                      <td className="px-3 py-2.5">
                        <div className="font-mono font-semibold text-slate-900">
                          {item.item_code}
                        </div>
                        <div className="text-[11px] text-slate-500">
                          {item.product_description ?? "—"}
                          {item.product_uom ? ` · ${item.product_uom}` : ""}
                        </div>
                      </td>
                      <td className="px-3 py-2.5 font-mono text-slate-700">
                        {item.line_type === "ASSET" ? (
                          <div>
                            <span className="font-semibold">{item.serial_number ?? `#${item.asset_unit_id}`}</span>
                            {item.unit_label && (
                              <div className="font-sans text-[11px] text-slate-500">
                                {item.unit_label}
                              </div>
                            )}
                          </div>
                        ) : (
                          <div>
                            <span>Stock #{item.accessory_stock_id}</span>
                            {item.collection_ref && (
                              <div className="text-[11px] text-slate-500">
                                Ref: {item.collection_ref}
                              </div>
                            )}
                          </div>
                        )}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono font-semibold text-slate-900">
                        {formatDisplayQty(item.qty)}
                      </td>
                      <td className="px-3 py-2.5 text-right font-mono text-slate-700">
                        {formatDisplayQty(item.returned_qty)}
                      </td>
                      <td className="px-3 py-2.5">
                        <StatusBadge
                          label={
                            item.is_returned
                              ? "Returned"
                              : item.returned_qty !== "0.000" && item.returned_qty !== "0"
                                ? "Partial"
                                : "Dispatched"
                          }
                          tone={
                            item.is_returned
                              ? "emerald"
                              : item.returned_qty !== "0.000" && item.returned_qty !== "0"
                                ? "amber"
                                : "slate"
                          }
                        />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </>
        ) : null}

        <div className="flex justify-end border-t border-slate-200 pt-4">
          <button
            type="button"
            onClick={onClose}
            className="rounded-md border border-slate-300 bg-white px-4 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
          >
            Close
          </button>
        </div>
      </div>
    </Modal>
  );
}
