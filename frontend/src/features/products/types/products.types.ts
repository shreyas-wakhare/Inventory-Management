import type { AccessoryStockStatus } from "@/features/accessory-stock/types/accessory-stock.types";
import type { AssetUnitStatus } from "@/features/asset-units/types/asset-units.types";

export type ProductType = "Asset" | "Accessories";

export interface Product {
  id: number;
  item_code: string;
  description: string;
  product_type: ProductType;
  is_serialized: boolean;
  uom: string;
  category: string | null;
  sub_category: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
  // Live derived quantities from active asset_units
  active_units_count: number;
  available_units_count: number;
  delivered_units_count: number;
  // Live derived exact Decimal quantities from active accessory_stock
  stock_total_qty: string;
  stock_out_pass_qty: string;
  stock_remaining_qty: string;
  stock_rows_count: number;
}

export interface ProductTransitionSummary {
  previous_product_type: ProductType;
  new_product_type: ProductType;
  initialized_accessory_stock: boolean;
  reactivated_accessory_stock_count: number;
  deactivated_asset_units_count: number;
  deactivated_accessory_stock_count: number;
  preserved_asset_units_count: number;
  preserved_accessory_stock_count: number;
}

export interface ProductDetail extends Product {
  asset_unit_count: number;
  accessory_stock_row_count: number;
  transition_summary?: ProductTransitionSummary | null;
}

export interface ProductSummary {
  total: number;
  active_count: number;
  inactive_count: number;
  serialized_count: number;
  non_serialized_count: number;
  by_product_type: Record<string, number>;
  categories: string[];
}

export interface ProductListParams {
  page?: number;
  page_size?: number;
  product_type?: ProductType;
  is_serialized?: boolean;
  category?: string;
  sub_category?: string;
  is_active?: boolean;
  search?: string;
}

export interface InitialAccessoryStockInput {
  collection_ref?: string | null;
  total_qty: string;
  out_pass_qty: string;
  remaining_qty?: string;
  status?: AccessoryStockStatus;
}

export interface InitialAssetUnitInput {
  serial_number: string;
  unit_label?: string | null;
  status?: AssetUnitStatus;
  current_collection_ref?: string | null;
}

export interface ProductCreatePayload {
  item_code: string;
  description: string;
  product_type: ProductType;
  is_serialized: boolean;
  uom: string;
  category?: string | null;
  sub_category?: string | null;
  is_active?: boolean;
  initialize_stock?: boolean;
  initial_stock?: InitialAccessoryStockInput | null;
  initial_units?: InitialAssetUnitInput[];
}

export interface ProductUpdatePayload {
  description?: string;
  product_type?: ProductType;
  is_serialized?: boolean;
  uom?: string;
  category?: string | null;
  sub_category?: string | null;
  is_active?: boolean;
  confirm_type_change?: boolean;
}
