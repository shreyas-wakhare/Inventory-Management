"use client";

import { useCallback, useEffect, useState } from "react";
import { subscribeInventoryChanged, subscribeWindowFocus } from "@/lib/inventory-events";
import type { PaginationMeta } from "@/types/api";
import { productsService } from "../services/products.service";
import type {
  Product,
  ProductListParams,
  ProductSummary,
} from "../types/products.types";

const DEFAULT_META: PaginationMeta = {
  page: 1,
  page_size: 25,
  total: 0,
  total_pages: 0,
};

export function useProductsData(params: ProductListParams) {
  const [items, setItems] = useState<Product[]>([]);
  const [meta, setMeta] = useState<PaginationMeta>(DEFAULT_META);
  const [summary, setSummary] = useState<ProductSummary | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<unknown>(null);
  const [reloadTick, setReloadTick] = useState(0);

  const {
    page = 1,
    page_size = 25,
    product_type,
    is_serialized,
    category,
    sub_category,
    is_active,
    search,
  } = params;

  const refresh = useCallback(() => {
    setReloadTick((t) => t + 1);
  }, []);

  useEffect(() => {
    const unsubEvents = subscribeInventoryChanged(
      ["products", "asset-units", "accessory-stock", "do", "co"],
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
      productsService.list(
        {
          page,
          page_size,
          product_type,
          is_serialized,
          category,
          sub_category,
          is_active,
          search,
        },
        controller.signal,
      ),
      productsService.getSummary(controller.signal),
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
  }, [
    page,
    page_size,
    product_type,
    is_serialized,
    category,
    sub_category,
    is_active,
    search,
    reloadTick,
  ]);

  return { items, meta, summary, loading, error, refresh };
}
