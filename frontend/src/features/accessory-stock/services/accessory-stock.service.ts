import { apiClient } from "@/lib/api-client";
import type { ApiResponse, PaginatedResponse } from "@/types/api";
import type {
  AccessoryStock,
  AccessoryStockCreatePayload,
  AccessoryStockListParams,
  AccessoryStockSummary,
  AccessoryStockUpdatePayload,
  ItemAccessoryStock,
} from "../types/accessory-stock.types";

export const accessoryStockService = {
  list: (params: AccessoryStockListParams = {}, signal?: AbortSignal) =>
    apiClient.get<PaginatedResponse<AccessoryStock>>("/accessory-stock", {
      query: { ...params },
      signal,
    }),

  getSummary: (signal?: AbortSignal) =>
    apiClient.get<ApiResponse<AccessoryStockSummary>>("/accessory-stock/summary", { signal }),

  getById: (stockId: number, signal?: AbortSignal) =>
    apiClient.get<ApiResponse<AccessoryStock>>(`/accessory-stock/${stockId}`, { signal }),

  getByItemCode: (itemCode: string, isActive?: boolean, signal?: AbortSignal) =>
    apiClient.get<ApiResponse<ItemAccessoryStock>>(
      `/accessory-stock/by-item/${encodeURIComponent(itemCode)}`,
      {
        query: { is_active: isActive },
        signal,
      },
    ),

  create: (payload: AccessoryStockCreatePayload) =>
    apiClient.post<ApiResponse<AccessoryStock>>("/accessory-stock", payload),

  update: (stockId: number, payload: AccessoryStockUpdatePayload) =>
    apiClient.patch<ApiResponse<AccessoryStock>>(`/accessory-stock/${stockId}`, payload),

  softDelete: (stockId: number) =>
    apiClient.delete<ApiResponse<AccessoryStock>>(`/accessory-stock/${stockId}`),
};
