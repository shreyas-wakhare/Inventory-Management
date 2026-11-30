import { apiClient } from "@/lib/api-client";
import type { ApiResponse, PaginatedResponse } from "@/types/api";
import type {
  AssetUnit,
  AssetUnitCreatePayload,
  AssetUnitListParams,
  AssetUnitSummary,
  AssetUnitUpdatePayload,
} from "../types/asset-units.types";

export const assetUnitsService = {
  list: (params: AssetUnitListParams = {}, signal?: AbortSignal) =>
    apiClient.get<PaginatedResponse<AssetUnit>>("/asset-units", {
      query: { ...params },
      signal,
    }),

  getSummary: (signal?: AbortSignal) =>
    apiClient.get<ApiResponse<AssetUnitSummary>>("/asset-units/summary", { signal }),

  getById: (unitId: number, signal?: AbortSignal) =>
    apiClient.get<ApiResponse<AssetUnit>>(`/asset-units/${unitId}`, { signal }),

  getBySerial: (serialNumber: string, signal?: AbortSignal) =>
    apiClient.get<ApiResponse<AssetUnit>>(
      `/asset-units/by-serial/${encodeURIComponent(serialNumber)}`,
      { signal },
    ),

  create: (payload: AssetUnitCreatePayload) =>
    apiClient.post<ApiResponse<AssetUnit>>("/asset-units", payload),

  update: (unitId: number, payload: AssetUnitUpdatePayload) =>
    apiClient.patch<ApiResponse<AssetUnit>>(`/asset-units/${unitId}`, payload),

  softDelete: (unitId: number) =>
    apiClient.delete<ApiResponse<AssetUnit>>(`/asset-units/${unitId}`),
};
