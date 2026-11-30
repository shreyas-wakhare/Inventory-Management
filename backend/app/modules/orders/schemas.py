"""Pydantic v2 DTOs for Delivery Orders (/api/v1/do) and Collection Orders (/api/v1/co)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.shared.enums import (
    CollectionSourceType,
    DeliveryDestinationType,
    OrderLineType,
)

QUANTIZE_3DP = Decimal("0.001")


def _strip_required(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Value must not be blank.")
    return cleaned


def _strip_optional(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned if cleaned else None


# ---------------------------------------------------------------------------
# Delivery Orders (DO) Schemas
# ---------------------------------------------------------------------------


class DeliveryCartItemInput(BaseModel):
    """Single cart line in an outbound Delivery Order submission."""

    line_type: OrderLineType
    item_code: str = Field(..., min_length=1, max_length=50)
    asset_unit_id: int | None = Field(default=None, ge=1)
    accessory_stock_id: int | None = Field(default=None, ge=1)
    qty: Decimal | None = Field(default=None)

    @field_validator("item_code")
    @classmethod
    def validate_item_code(cls, v: str) -> str:
        return _strip_required(v)

    @model_validator(mode="after")
    def validate_line_consistency(self) -> DeliveryCartItemInput:
        if self.line_type == OrderLineType.ASSET:
            if self.asset_unit_id is None:
                raise ValueError("ASSET delivery lines require asset_unit_id.")
            if self.accessory_stock_id is not None:
                raise ValueError("ASSET delivery lines must not set accessory_stock_id.")
            if self.qty is None:
                self.qty = Decimal("1.000")
            else:
                q = Decimal(self.qty).quantize(QUANTIZE_3DP)
                if q != Decimal("1.000"):
                    raise ValueError("ASSET delivery lines must have qty equal to 1.000.")
                self.qty = q
        else:
            if self.accessory_stock_id is None:
                raise ValueError("ACCESSORY delivery lines require accessory_stock_id.")
            if self.asset_unit_id is not None:
                raise ValueError("ACCESSORY delivery lines must not set asset_unit_id.")
            if self.qty is None:
                raise ValueError("ACCESSORY delivery lines require qty > 0.")
            q = Decimal(self.qty).quantize(QUANTIZE_3DP)
            if q <= Decimal("0.000"):
                raise ValueError("ACCESSORY delivery lines require qty greater than 0.")
            self.qty = q
        return self


class DeliveryOrderCreate(BaseModel):
    """Atomic outbound Delivery Order cart payload (`TO_PROJECT` or `TO_SUPPLIER`)."""

    do_number: str | None = Field(default=None, max_length=50)
    destination_type: DeliveryDestinationType
    project_code: str | None = Field(default=None, max_length=50)
    project_name: str | None = Field(default=None, max_length=150)
    supplier_name: str | None = Field(default=None, max_length=150)
    delivery_date: date | None = Field(default=None)
    remarks: str | None = None
    created_by: str | None = Field(default=None, max_length=100)
    items: list[DeliveryCartItemInput] = Field(..., min_length=1)

    @field_validator(
        "do_number",
        "project_code",
        "project_name",
        "supplier_name",
        "remarks",
        "created_by",
    )
    @classmethod
    def validate_optional_strings(cls, v: str | None) -> str | None:
        return _strip_optional(v)

    @model_validator(mode="after")
    def validate_destination_and_unique_targets(self) -> DeliveryOrderCreate:
        if self.destination_type == DeliveryDestinationType.TO_PROJECT:
            if not self.project_code:
                raise ValueError("project_code is required when destination_type is TO_PROJECT.")
        elif self.destination_type == DeliveryDestinationType.TO_SUPPLIER:
            if not self.supplier_name:
                raise ValueError(
                    "supplier_name is required when destination_type is TO_SUPPLIER."
                )

        seen_units: set[int] = set()
        seen_stocks: set[int] = set()
        for item in self.items:
            if item.asset_unit_id is not None:
                if item.asset_unit_id in seen_units:
                    raise ValueError(
                        f"Duplicate asset_unit_id={item.asset_unit_id} in delivery cart."
                    )
                seen_units.add(item.asset_unit_id)
            if item.accessory_stock_id is not None:
                if item.accessory_stock_id in seen_stocks:
                    raise ValueError(
                        f"Duplicate accessory_stock_id={item.accessory_stock_id} in delivery cart."
                    )
                seen_stocks.add(item.accessory_stock_id)
        return self


class DeliveryOrderItemResponse(BaseModel):
    """Single line item inside a Delivery Order."""

    id: int
    delivery_order_id: int
    item_code: str
    product_description: str | None = None
    product_uom: str | None = None
    line_type: OrderLineType
    asset_unit_id: int | None
    serial_number: str | None = None
    unit_label: str | None = None
    accessory_stock_id: int | None
    collection_ref: str | None = None
    qty: Decimal
    returned_qty: Decimal
    remaining_returnable_qty: Decimal
    is_returned: bool
    created_at: datetime


class DeliveryOrderResponse(BaseModel):
    """Delivery Order header enriched with grouped line-item summary metrics."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    do_number: str
    destination_type: DeliveryDestinationType
    project_code: str | None
    project_name: str | None
    supplier_name: str | None
    delivery_date: date | None
    remarks: str | None
    created_by: str | None
    created_at: datetime
    updated_at: datetime

    items_count: int = 0
    asset_lines_count: int = 0
    accessory_lines_count: int = 0
    total_qty: Decimal = Decimal("0.000")


class DeliveryOrderDetailResponse(DeliveryOrderResponse):
    """Full Delivery Order detail including all child line items."""

    items: list[DeliveryOrderItemResponse] = Field(default_factory=list)


class DeliveryOrderSummaryResponse(BaseModel):
    """Aggregate KPI summary across all Delivery Orders."""

    total_dos: int
    to_project_count: int
    to_supplier_count: int
    total_line_items: int
    active_asset_lines: int
    total_delivered_accessory_qty: Decimal
    returned_accessory_qty: Decimal


# ---------------------------------------------------------------------------
# Collection Orders (CO) Schemas
# ---------------------------------------------------------------------------


class CollectionCartItemInput(BaseModel):
    """Single cart line in an inbound Collection Order submission."""

    line_type: OrderLineType
    item_code: str = Field(..., min_length=1, max_length=50)
    asset_unit_id: int | None = Field(default=None, ge=1)
    serial_number: str | None = Field(default=None, max_length=50)
    unit_label: str | None = Field(default=None, max_length=150)
    notes: str | None = None
    accessory_stock_id: int | None = Field(default=None, ge=1)
    collection_ref: str | None = Field(default=None, max_length=30)
    delivery_order_item_id: int | None = Field(default=None, ge=1)
    qty: Decimal | None = Field(default=None)

    @field_validator("item_code")
    @classmethod
    def validate_item_code(cls, v: str) -> str:
        return _strip_required(v)

    @field_validator("serial_number", "unit_label", "notes", "collection_ref")
    @classmethod
    def validate_optional_strings(cls, v: str | None) -> str | None:
        return _strip_optional(v)

    @model_validator(mode="after")
    def validate_line_consistency(self) -> CollectionCartItemInput:
        if self.line_type == OrderLineType.ASSET:
            if self.accessory_stock_id is not None:
                raise ValueError("ASSET collection lines must not set accessory_stock_id.")
            if self.qty is None:
                self.qty = Decimal("1.000")
            else:
                q = Decimal(self.qty).quantize(QUANTIZE_3DP)
                if q != Decimal("1.000"):
                    raise ValueError("ASSET collection lines must have qty equal to 1.000.")
                self.qty = q
        else:
            if self.asset_unit_id is not None:
                raise ValueError("ACCESSORY collection lines must not set asset_unit_id.")
            if self.serial_number is not None:
                raise ValueError("ACCESSORY collection lines must not set serial_number.")
            if self.qty is None:
                raise ValueError("ACCESSORY collection lines require qty > 0.")
            q = Decimal(self.qty).quantize(QUANTIZE_3DP)
            if q <= Decimal("0.000"):
                raise ValueError("ACCESSORY collection lines require qty greater than 0.")
            self.qty = q
        return self


class CollectionOrderCreate(BaseModel):
    """Atomic inbound Collection Order cart payload (`FROM_PROJECT` or `FROM_SUPPLIER`)."""

    co_number: str | None = Field(default=None, max_length=50)
    source_type: CollectionSourceType
    project_code: str | None = Field(default=None, max_length=50)
    project_name: str | None = Field(default=None, max_length=150)
    supplier_name: str | None = Field(default=None, max_length=150)
    collection_date: date | None = Field(default=None)
    remarks: str | None = None
    created_by: str | None = Field(default=None, max_length=100)
    items: list[CollectionCartItemInput] = Field(..., min_length=1)

    @field_validator(
        "co_number",
        "project_code",
        "project_name",
        "supplier_name",
        "remarks",
        "created_by",
    )
    @classmethod
    def validate_optional_strings(cls, v: str | None) -> str | None:
        return _strip_optional(v)

    @model_validator(mode="after")
    def validate_source_and_unique_targets(self) -> CollectionOrderCreate:
        if self.source_type == CollectionSourceType.FROM_PROJECT:
            if not self.project_code:
                raise ValueError("project_code is required when source_type is FROM_PROJECT.")
        elif self.source_type == CollectionSourceType.FROM_SUPPLIER:
            if not self.supplier_name:
                raise ValueError(
                    "supplier_name is required when source_type is FROM_SUPPLIER."
                )

        seen_units: set[int] = set()
        seen_serials: set[str] = set()
        seen_stocks: set[int] = set()
        seen_do_items: set[int] = set()
        seen_supplier_stock_keys: set[tuple[str, str | None]] = set()

        for item in self.items:
            if self.source_type == CollectionSourceType.FROM_PROJECT:
                if item.line_type == OrderLineType.ASSET:
                    if item.asset_unit_id is None:
                        raise ValueError(
                            "FROM_PROJECT ASSET lines require asset_unit_id."
                        )
                else:
                    if item.accessory_stock_id is None:
                        raise ValueError(
                            "FROM_PROJECT ACCESSORY lines require accessory_stock_id."
                        )
            else:
                # FROM_SUPPLIER
                if item.delivery_order_item_id is not None:
                    raise ValueError(
                        "FROM_SUPPLIER collection lines must not set delivery_order_item_id."
                    )
                if item.line_type == OrderLineType.ASSET:
                    if item.asset_unit_id is not None:
                        raise ValueError(
                            "FROM_SUPPLIER ASSET lines create new units and must not set asset_unit_id."
                        )
                    if not item.serial_number:
                        raise ValueError(
                            "FROM_SUPPLIER ASSET lines require serial_number."
                        )

            if item.asset_unit_id is not None:
                if item.asset_unit_id in seen_units:
                    raise ValueError(
                        f"Duplicate asset_unit_id={item.asset_unit_id} in collection cart."
                    )
                seen_units.add(item.asset_unit_id)

            if item.serial_number is not None:
                sn_key = item.serial_number.lower()
                if sn_key in seen_serials:
                    raise ValueError(
                        f"Duplicate serial_number='{item.serial_number}' in collection cart."
                    )
                seen_serials.add(sn_key)

            if item.accessory_stock_id is not None:
                if item.accessory_stock_id in seen_stocks:
                    raise ValueError(
                        f"Duplicate accessory_stock_id={item.accessory_stock_id} in collection cart."
                    )
                seen_stocks.add(item.accessory_stock_id)
            elif (
                self.source_type == CollectionSourceType.FROM_SUPPLIER
                and item.line_type == OrderLineType.ACCESSORY
            ):
                stock_key = (item.item_code, item.collection_ref)
                if stock_key in seen_supplier_stock_keys:
                    raise ValueError(
                        f"Duplicate supplier accessory target ({item.item_code}, {item.collection_ref}) in collection cart."
                    )
                seen_supplier_stock_keys.add(stock_key)

            if item.delivery_order_item_id is not None:
                if item.delivery_order_item_id in seen_do_items:
                    raise ValueError(
                        f"Duplicate delivery_order_item_id={item.delivery_order_item_id} in collection cart."
                    )
                seen_do_items.add(item.delivery_order_item_id)

        return self


class CollectionOrderItemResponse(BaseModel):
    """Single line item inside a Collection Order."""

    id: int
    collection_order_id: int
    item_code: str
    product_description: str | None = None
    product_uom: str | None = None
    line_type: OrderLineType
    asset_unit_id: int | None
    serial_number: str | None = None
    unit_label: str | None = None
    accessory_stock_id: int | None
    collection_ref: str | None = None
    delivery_order_item_id: int | None
    qty: Decimal
    created_at: datetime


class CollectionOrderResponse(BaseModel):
    """Collection Order header enriched with grouped line-item summary metrics."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    co_number: str
    source_type: CollectionSourceType
    project_code: str | None
    project_name: str | None
    supplier_name: str | None
    collection_date: date | None
    remarks: str | None
    created_by: str | None
    created_at: datetime
    updated_at: datetime

    items_count: int = 0
    asset_lines_count: int = 0
    accessory_lines_count: int = 0
    total_qty: Decimal = Decimal("0.000")


class CollectionOrderDetailResponse(CollectionOrderResponse):
    """Full Collection Order detail including all child line items."""

    items: list[CollectionOrderItemResponse] = Field(default_factory=list)


class CollectionOrderSummaryResponse(BaseModel):
    """Aggregate KPI summary across all Collection Orders."""

    total_cos: int
    from_project_count: int
    from_supplier_count: int
    total_line_items: int
    collected_asset_lines: int
    total_collected_accessory_qty: Decimal
