export type AccessoryStockStatus = "OPEN" | "CLOSED";

export const ACCESSORY_STOCK_STATUSES: readonly AccessoryStockStatus[] = [
  "OPEN",
  "CLOSED",
] as const;

export interface AccessoryStock {
  id: number;
  item_code: string;
  collection_ref: string | null;
  total_qty: string;
  out_pass_qty: string;
  remaining_qty: string;
  status: AccessoryStockStatus;
  is_active: boolean;
  created_at: string;
  updated_at: string;
  product_description: string | null;
  product_uom: string | null;
  product_category: string | null;
}

export interface ItemAccessoryStock {
  item_code: string;
  product_description: string;
  product_uom: string;
  product_category: string | null;
  row_count: number;
  total_qty: string;
  out_pass_qty: string;
  remaining_qty: string;
  rows: AccessoryStock[];
}

export interface AccessoryStockSummary {
  row_count: number;
  active_row_count: number;
  inactive_row_count: number;
  unique_item_codes: number;
  total_qty: string;
  out_pass_qty: string;
  remaining_qty: string;
  by_status: Record<string, number>;
}

export interface AccessoryStockListParams {
  page?: number;
  page_size?: number;
  item_code?: string;
  collection_ref?: string;
  status?: AccessoryStockStatus;
  is_active?: boolean;
  search?: string;
}

export interface AccessoryStockCreatePayload {
  item_code: string;
  collection_ref?: string | null;
  total_qty: string;
  out_pass_qty: string;
  remaining_qty?: string;
  status?: AccessoryStockStatus;
  is_active?: boolean;
}

export interface AccessoryStockUpdatePayload {
  collection_ref?: string | null;
  total_qty?: string;
  out_pass_qty?: string;
  remaining_qty?: string;
  status?: AccessoryStockStatus;
  is_active?: boolean;
}
