import { apiClient } from "@/lib/api-client";
import type { ApiResponse, PaginatedResponse } from "@/types/api";
import type {
  CollectionOrder,
  CollectionOrderCreatePayload,
  CollectionOrderDetail,
  CollectionOrderListParams,
  CollectionOrderSummary,
  DeliveryOrder,
  DeliveryOrderCreatePayload,
  DeliveryOrderDetail,
  DeliveryOrderListParams,
  DeliveryOrderSummary,
} from "../types/orders.types";

export const deliveryOrdersService = {
  list: (params: DeliveryOrderListParams = {}, signal?: AbortSignal) =>
    apiClient.get<PaginatedResponse<DeliveryOrder>>("/do", {
      query: { ...params },
      signal,
    }),

  getSummary: (signal?: AbortSignal) =>
    apiClient.get<ApiResponse<DeliveryOrderSummary>>("/do/summary", { signal }),

  getById: (doId: number, signal?: AbortSignal) =>
    apiClient.get<ApiResponse<DeliveryOrderDetail>>(`/do/${doId}`, { signal }),

  create: (payload: DeliveryOrderCreatePayload) =>
    apiClient.post<ApiResponse<DeliveryOrderDetail>>("/do", payload),
};

export const collectionOrdersService = {
  list: (params: CollectionOrderListParams = {}, signal?: AbortSignal) =>
    apiClient.get<PaginatedResponse<CollectionOrder>>("/co", {
      query: { ...params },
      signal,
    }),

  getSummary: (signal?: AbortSignal) =>
    apiClient.get<ApiResponse<CollectionOrderSummary>>("/co/summary", { signal }),

  getById: (coId: number, signal?: AbortSignal) =>
    apiClient.get<ApiResponse<CollectionOrderDetail>>(`/co/${coId}`, { signal }),

  create: (payload: CollectionOrderCreatePayload) =>
    apiClient.post<ApiResponse<CollectionOrderDetail>>("/co", payload),
};
