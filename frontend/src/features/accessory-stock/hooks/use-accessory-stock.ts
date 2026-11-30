"use client";

import { useCallback, useEffect, useState } from "react";
import { subscribeInventoryChanged, subscribeWindowFocus } from "@/lib/inventory-events";
import type { PaginationMeta } from "@/types/api";
import { accessoryStockService } from "../services/accessory-stock.service";
import type {
  AccessoryStock,
  AccessoryStockListParams,
  AccessoryStockSummary,
} from "../types/accessory-stock.types";

const DEFAULT_META: PaginationMeta = {
  page: 1,
  page_size: 25,
  total: 0,
  total_pages: 0,
};

export function useAccessoryStockData(params: AccessoryStockListParams) {
  const [items, setItems] = useState<AccessoryStock[]>([]);
  const [meta, setMeta] = useState<PaginationMeta>(DEFAULT_META);
  const [summary, setSummary] = useState<AccessoryStockSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [reloadTick, setReloadTick] = useState(0);

  const {
    page = 1,
    page_size = 25,
    item_code,
    collection_ref,
    status,
    is_active,
    search,
  } = params;

  const refresh = useCallback(() => {
    setReloadTick((t) => t + 1);
  }, []);

  useEffect(() => {
    const unsubEvents = subscribeInventoryChanged(
      ["accessory-stock", "do", "co"],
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
      accessoryStockService.list(
        {
          page,
          page_size,
          item_code,
          collection_ref,
          status,
          is_active,
          search,
        },
        controller.signal,
      ),
      accessoryStockService.getSummary(controller.signal),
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
  }, [page, page_size, item_code, collection_ref, status, is_active, search, reloadTick]);

  return { items, meta, summary, loading, error, refresh };
}
