"use client";

import { useCallback, useEffect, useState } from "react";
import { subscribeInventoryChanged, subscribeWindowFocus } from "@/lib/inventory-events";
import type { PaginationMeta } from "@/types/api";
import { collectionOrdersService, deliveryOrdersService } from "../services/orders.service";
import type {
  CollectionOrder,
  CollectionOrderListParams,
  CollectionOrderSummary,
  DeliveryOrder,
  DeliveryOrderListParams,
  DeliveryOrderSummary,
} from "../types/orders.types";

const DEFAULT_META: PaginationMeta = {
  page: 1,
  page_size: 25,
  total: 0,
  total_pages: 0,
};

export function useDeliveryOrdersData(params: DeliveryOrderListParams) {
  const [items, setItems] = useState<DeliveryOrder[]>([]);
  const [meta, setMeta] = useState<PaginationMeta>(DEFAULT_META);
  const [summary, setSummary] = useState<DeliveryOrderSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [reloadTick, setReloadTick] = useState(0);

  const {
    page = 1,
    page_size = 25,
    search,
    destination_type,
    project_code,
    supplier_name,
  } = params;

  const refresh = useCallback(() => {
    setReloadTick((t) => t + 1);
  }, []);

  useEffect(() => {
    const unsubEvents = subscribeInventoryChanged(
      ["do", "co", "asset-units", "accessory-stock"],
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
      deliveryOrdersService.list(
        { page, page_size, search, destination_type, project_code, supplier_name },
        controller.signal,
      ),
      deliveryOrdersService.getSummary(controller.signal),
    ])
      .then(([listRes, summaryRes]) => {
        setItems(listRes.items);
        setMeta(listRes.meta);
        setSummary(summaryRes.data);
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
  }, [page, page_size, search, destination_type, project_code, supplier_name, reloadTick]);

  return { items, meta, summary, loading, error, refresh };
}

export function useCollectionOrdersData(params: CollectionOrderListParams) {
  const [items, setItems] = useState<CollectionOrder[]>([]);
  const [meta, setMeta] = useState<PaginationMeta>(DEFAULT_META);
  const [summary, setSummary] = useState<CollectionOrderSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [reloadTick, setReloadTick] = useState(0);

  const {
    page = 1,
    page_size = 25,
    search,
    source_type,
    project_code,
    supplier_name,
  } = params;

  const refresh = useCallback(() => {
    setReloadTick((t) => t + 1);
  }, []);

  useEffect(() => {
    const unsubEvents = subscribeInventoryChanged(
      ["co", "do", "asset-units", "accessory-stock", "products"],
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
      collectionOrdersService.list(
        { page, page_size, search, source_type, project_code, supplier_name },
        controller.signal,
      ),
      collectionOrdersService.getSummary(controller.signal),
    ])
      .then(([listRes, summaryRes]) => {
        setItems(listRes.items);
        setMeta(listRes.meta);
        setSummary(summaryRes.data);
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
  }, [page, page_size, search, source_type, project_code, supplier_name, reloadTick]);

  return { items, meta, summary, loading, error, refresh };
}
