import { apiClient } from "@/lib/api-client";
import type { ApiResponse, PaginatedResponse } from "@/types/api";
import type {
  Product,
  ProductCreatePayload,
  ProductDetail,
  ProductListParams,
  ProductSummary,
  ProductUpdatePayload,
} from "../types/products.types";

export const productsService = {
  list: (params: ProductListParams = {}, signal?: AbortSignal) =>
    apiClient.get<PaginatedResponse<Product>>("/products", {
      query: { ...params },
      signal,
    }),

  getSummary: (signal?: AbortSignal) =>
    apiClient.get<ApiResponse<ProductSummary>>("/products/summary", { signal }),

  getById: (productId: number, signal?: AbortSignal) =>
    apiClient.get<ApiResponse<ProductDetail>>(`/products/${productId}`, { signal }),

  getByCode: (itemCode: string, signal?: AbortSignal) =>
    apiClient.get<ApiResponse<ProductDetail>>(
      `/products/by-code/${encodeURIComponent(itemCode)}`,
      { signal },
    ),

  create: (payload: ProductCreatePayload) =>
    apiClient.post<ApiResponse<ProductDetail>>("/products", payload),

  update: (productId: number, payload: ProductUpdatePayload) =>
    apiClient.patch<ApiResponse<ProductDetail>>(`/products/${productId}`, payload),

  softDelete: (productId: number) =>
    apiClient.delete<ApiResponse<Product>>(`/products/${productId}`),
};
