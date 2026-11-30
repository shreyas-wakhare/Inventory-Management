"""Pydantic v2 DTOs for the `products` master catalog module."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.shared.enums import AccessoryStockStatus, AssetUnitStatus, ProductType

QUANTIZE_3DP = Decimal("0.001")


def _strip_required(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Value cannot be blank.")
    return cleaned


def _strip_optional(value: str | None) -> str | None:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned if cleaned else None


def _quantize_non_negative(value: Decimal) -> Decimal:
    q = value.quantize(QUANTIZE_3DP)
    if q < Decimal("0.000"):
        raise ValueError("Quantity must be greater than or equal to 0.")
    return q


class InitialAccessoryStockInput(BaseModel):
    """Optional initial `accessory_stock` row initialized atomically with a new Accessory product."""

    collection_ref: str | None = Field(default=None, max_length=30)
    total_qty: Decimal = Field(default=Decimal("0.000"), ge=Decimal("0.000"))
    out_pass_qty: Decimal = Field(default=Decimal("0.000"), ge=Decimal("0.000"))
    remaining_qty: Decimal | None = Field(
        default=None,
        ge=Decimal("0.000"),
        description="Optional; defaults to total_qty - out_pass_qty and must match if provided.",
    )
    status: AccessoryStockStatus = AccessoryStockStatus.OPEN

    @field_validator("collection_ref")
    @classmethod
    def validate_collection_ref(cls, v: str | None) -> str | None:
        return _strip_optional(v)

    @field_validator("total_qty", "out_pass_qty")
    @classmethod
    def validate_qty(cls, v: Decimal) -> Decimal:
        return _quantize_non_negative(v)

    @field_validator("remaining_qty")
    @classmethod
    def validate_optional_remaining(cls, v: Decimal | None) -> Decimal | None:
        if v is None:
            return None
        return _quantize_non_negative(v)

    @model_validator(mode="after")
    def validate_balance_equation(self) -> InitialAccessoryStockInput:
        if self.out_pass_qty > self.total_qty:
            raise ValueError("out_pass_qty cannot exceed total_qty.")
        expected = (self.total_qty - self.out_pass_qty).quantize(QUANTIZE_3DP)
        if self.remaining_qty is None:
            self.remaining_qty = expected
        elif self.remaining_qty != expected:
            raise ValueError(
                f"remaining_qty ({self.remaining_qty}) must equal "
                f"total_qty - out_pass_qty ({expected})."
            )
        return self


class InitialAssetUnitInput(BaseModel):
    """Optional initial serialized `asset_units` entry created atomically with a new Asset product."""

    serial_number: str = Field(..., min_length=1, max_length=50)
    unit_label: str | None = Field(default=None, max_length=150)
    status: AssetUnitStatus = AssetUnitStatus.AVAILABLE
    current_collection_ref: str | None = Field(default=None, max_length=30)

    @field_validator("serial_number")
    @classmethod
    def validate_serial_number(cls, v: str) -> str:
        return _strip_required(v)

    @field_validator("unit_label", "current_collection_ref")
    @classmethod
    def validate_optional_strings(cls, v: str | None) -> str | None:
        return _strip_optional(v)


class ProductCreate(BaseModel):
    """Request payload for creating a product with optional atomic inventory initialization."""

    item_code: str = Field(..., min_length=1, max_length=50)
    description: str = Field(..., min_length=1, max_length=150)
    product_type: ProductType
    is_serialized: bool | None = Field(
        default=None,
        description="Defaults to True for Asset and False for Accessories when omitted.",
    )
    uom: str = Field(..., min_length=1, max_length=20)
    category: str | None = Field(default=None, max_length=50)
    sub_category: str | None = Field(default=None, max_length=50)
    is_active: bool = True
    initialize_stock: bool = Field(
        default=True,
        description=(
            "For non-serialized Accessories, automatically create an initial "
            "accessory_stock row in the same transaction."
        ),
    )
    initial_stock: InitialAccessoryStockInput | None = Field(
        default=None,
        description="Optional opening balance overrides for a newly created Accessories product.",
    )
    initial_units: list[InitialAssetUnitInput] = Field(
        default_factory=list,
        description="Optional serialized physical units to create atomically with an Asset product.",
    )

    @field_validator("item_code", "description", "uom")
    @classmethod
    def validate_required_strings(cls, v: str) -> str:
        return _strip_required(v)

    @field_validator("category", "sub_category")
    @classmethod
    def validate_optional_strings(cls, v: str | None) -> str | None:
        return _strip_optional(v)

    @model_validator(mode="after")
    def resolve_defaults_and_validate_initialization(self) -> ProductCreate:
        if self.is_serialized is None:
            self.is_serialized = self.product_type == ProductType.ASSET

        if self.initial_stock is not None and (
            self.product_type != ProductType.ACCESSORIES or self.is_serialized
        ):
            raise ValueError(
                "initial_stock is only valid for non-serialized Accessories products."
            )

        if self.initial_units and (
            self.product_type != ProductType.ASSET or not self.is_serialized
        ):
            raise ValueError(
                "initial_units is only valid for serialized Asset products."
            )

        if self.initial_units:
            seen: set[str] = set()
            duplicates: list[str] = []
            for unit in self.initial_units:
                if unit.serial_number in seen:
                    duplicates.append(unit.serial_number)
                seen.add(unit.serial_number)
            if duplicates:
                raise ValueError(
                    f"Duplicate serial_number(s) in initial_units: {', '.join(sorted(set(duplicates)))}"
                )

        return self


class ProductUpdate(BaseModel):
    """Partial update payload for an existing product."""

    description: str | None = Field(default=None, min_length=1, max_length=150)
    product_type: ProductType | None = None
    is_serialized: bool | None = None
    uom: str | None = Field(default=None, min_length=1, max_length=20)
    category: str | None = Field(default=None, max_length=50)
    sub_category: str | None = Field(default=None, max_length=50)
    is_active: bool | None = None
    confirm_type_change: bool = Field(
        default=False,
        description=(
            "Explicit confirmation required when transitioning product_type "
            "while active linked asset_units or non-zero accessory_stock rows exist."
        ),
    )

    @field_validator("description", "uom")
    @classmethod
    def validate_non_blank_when_provided(cls, v: str | None) -> str | None:
        if v is None:
            return None
        return _strip_required(v)

    @field_validator("category", "sub_category")
    @classmethod
    def validate_optional_strings(cls, v: str | None) -> str | None:
        return _strip_optional(v)


class ProductTransitionSummary(BaseModel):
    """Describes cross-table reconciliation performed during a product_type transition."""

    previous_product_type: ProductType
    new_product_type: ProductType
    initialized_accessory_stock: bool = False
    reactivated_accessory_stock_count: int = 0
    deactivated_asset_units_count: int = 0
    deactivated_accessory_stock_count: int = 0
    preserved_asset_units_count: int = 0
    preserved_accessory_stock_count: int = 0


class ProductResponse(BaseModel):
    """Canonical representation of a `products` record enriched with live derived inventory quantities."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    item_code: str
    description: str
    product_type: ProductType
    is_serialized: bool
    uom: str
    category: str | None
    sub_category: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime

    # Live derived quantities from active asset_units (is_active = true)
    active_units_count: int = 0
    available_units_count: int = 0
    delivered_units_count: int = 0

    # Live derived exact Decimal quantities from active accessory_stock (is_active = true)
    stock_total_qty: Decimal = Decimal("0.000")
    stock_out_pass_qty: Decimal = Decimal("0.000")
    stock_remaining_qty: Decimal = Decimal("0.000")
    stock_rows_count: int = 0


class ProductDetailResponse(ProductResponse):
    """Product detail including active linked inventory counts and optional transition report."""

    asset_unit_count: int = 0
    accessory_stock_row_count: int = 0
    transition_summary: ProductTransitionSummary | None = None


class ProductSummaryResponse(BaseModel):
    """Aggregated summary statistics for the master catalog."""

    total: int
    active_count: int
    inactive_count: int
    serialized_count: int
    non_serialized_count: int
    by_product_type: dict[str, int]
    categories: list[str]
