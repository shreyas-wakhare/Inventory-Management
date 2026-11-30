export type AssetUnitStatus = "AVAILABLE" | "DELIVERED" | "RETURNED" | "MAINTENANCE";

export const ASSET_UNIT_STATUSES: readonly AssetUnitStatus[] = [
  "AVAILABLE",
  "DELIVERED",
  "RETURNED",
  "MAINTENANCE",
] as const;

export interface AssetUnit {
  id: number;
  item_code: string;
  serial_number: string;
  unit_label: string | null;
  status: AssetUnitStatus;
  current_collection_ref: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
  product_description: string | null;
  product_category: string | null;
  product_sub_category: string | null;
}

export interface AssetUnitSummary {
  total: number;
  active_count: number;
  inactive_count: number;
  unique_item_codes: number;
  with_collection_ref_count: number;
  by_status: Record<string, number>;
}

export interface AssetUnitListParams {
  page?: number;
  page_size?: number;
  item_code?: string;
  serial_number?: string;
  status?: AssetUnitStatus;
  current_collection_ref?: string;
  is_active?: boolean;
  search?: string;
}

export interface AssetUnitCreatePayload {
  item_code: string;
  serial_number: string;
  unit_label?: string | null;
  status?: AssetUnitStatus;
  current_collection_ref?: string | null;
  is_active?: boolean;
}

export interface AssetUnitUpdatePayload {
  unit_label?: string | null;
  status?: AssetUnitStatus;
  current_collection_ref?: string | null;
  is_active?: boolean;
}
