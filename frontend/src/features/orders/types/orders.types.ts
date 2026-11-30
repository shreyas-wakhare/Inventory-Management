export type DeliveryDestinationType = "TO_PROJECT" | "TO_SUPPLIER";
export type CollectionSourceType = "FROM_PROJECT" | "FROM_SUPPLIER";
export type OrderLineType = "ASSET" | "ACCESSORY";

export const DELIVERY_DESTINATION_TYPES: readonly DeliveryDestinationType[] = [
  "TO_PROJECT",
  "TO_SUPPLIER",
] as const;

export const COLLECTION_SOURCE_TYPES: readonly CollectionSourceType[] = [
  "FROM_PROJECT",
  "FROM_SUPPLIER",
] as const;

// ---------------------------------------------------------------------------
// Delivery Orders (DO)
// ---------------------------------------------------------------------------

export interface DeliveryOrder {
  id: number;
  do_number: string;
  destination_type: DeliveryDestinationType;
  project_code: string | null;
  project_name: string | null;
  supplier_name: string | null;
  delivery_date: string | null;
  remarks: string | null;
  created_by: string | null;
  created_at: string;
  updated_at: string;
  items_count: number;
  asset_lines_count: number;
  accessory_lines_count: number;
  total_qty: string;
}

export interface DeliveryOrderItem {
  id: number;
  delivery_order_id: number;
  item_code: string;
  product_description: string | null;
  product_uom: string | null;
  line_type: OrderLineType;
  asset_unit_id: number | null;
  serial_number: string | null;
  unit_label: string | null;
  accessory_stock_id: number | null;
  collection_ref: string | null;
  qty: string;
  returned_qty: string;
  remaining_returnable_qty: string;
  is_returned: boolean;
  created_at: string;
}

export interface DeliveryOrderDetail extends DeliveryOrder {
  items: DeliveryOrderItem[];
}

export interface DeliveryOrderSummary {
  total_dos: number;
  to_project_count: number;
  to_supplier_count: number;
  total_line_items: number;
  active_asset_lines: number;
  total_delivered_accessory_qty: string;
  returned_accessory_qty: string;
}

export interface DeliveryOrderListParams {
  page?: number;
  page_size?: number;
  search?: string;
  destination_type?: DeliveryDestinationType;
  project_code?: string;
  supplier_name?: string;
}

export interface DeliveryCartItemPayload {
  line_type: OrderLineType;
  item_code: string;
  asset_unit_id?: number;
  accessory_stock_id?: number;
  qty?: string;
}

export interface DeliveryOrderCreatePayload {
  do_number?: string | null;
  destination_type: DeliveryDestinationType;
  project_code?: string | null;
  project_name?: string | null;
  supplier_name?: string | null;
  delivery_date?: string | null;
  remarks?: string | null;
  created_by?: string | null;
  items: DeliveryCartItemPayload[];
}

// ---------------------------------------------------------------------------
// Collection Orders (CO)
// ---------------------------------------------------------------------------

export interface CollectionOrder {
  id: number;
  co_number: string;
  source_type: CollectionSourceType;
  project_code: string | null;
  project_name: string | null;
  supplier_name: string | null;
  collection_date: string | null;
  remarks: string | null;
  created_by: string | null;
  created_at: string;
  updated_at: string;
  items_count: number;
  asset_lines_count: number;
  accessory_lines_count: number;
  total_qty: string;
}

export interface CollectionOrderItem {
  id: number;
  collection_order_id: number;
  item_code: string;
  product_description: string | null;
  product_uom: string | null;
  line_type: OrderLineType;
  asset_unit_id: number | null;
  serial_number: string | null;
  unit_label: string | null;
  accessory_stock_id: number | null;
  collection_ref: string | null;
  delivery_order_item_id: number | null;
  qty: string;
  created_at: string;
}

export interface CollectionOrderDetail extends CollectionOrder {
  items: CollectionOrderItem[];
}

export interface CollectionOrderSummary {
  total_cos: number;
  from_project_count: number;
  from_supplier_count: number;
  total_line_items: number;
  collected_asset_lines: number;
  total_collected_accessory_qty: string;
}

export interface CollectionOrderListParams {
  page?: number;
  page_size?: number;
  search?: string;
  source_type?: CollectionSourceType;
  project_code?: string;
  supplier_name?: string;
}

export interface CollectionCartItemPayload {
  line_type: OrderLineType;
  item_code: string;
  asset_unit_id?: number;
  serial_number?: string;
  unit_label?: string | null;
  accessory_stock_id?: number;
  collection_ref?: string | null;
  delivery_order_item_id?: number;
  qty?: string;
}

export interface CollectionOrderCreatePayload {
  co_number?: string | null;
  source_type: CollectionSourceType;
  project_code?: string | null;
  project_name?: string | null;
  supplier_name?: string | null;
  collection_date?: string | null;
  remarks?: string | null;
  created_by?: string | null;
  items: CollectionCartItemPayload[];
}
