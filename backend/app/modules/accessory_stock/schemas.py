"""Pydantic v2 DTOs for the `accessory_stock` balances module."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.shared.enums import AccessoryStockStatus

QUANTIZE_3DP = Decimal("0.001")


def _quantize_non_negative(value: Decimal) -> Decimal:
    q = value.quantize(QUANTIZE_3DP)
    if q < Decimal("0.000"):
        raise ValueError("Quantity must be greater than or equal to 0.")
    return q


class AccessoryStockCreate(BaseModel):
    """Request payload for creating an accessory stock balance row."""

    item_code: str = Field(..., min_length=1, max_length=50)
    collection_ref: str | None = Field(default=None, max_length=30)
    total_qty: Decimal = Field(default=Decimal("0.000"), ge=Decimal("0.000"))
    out_pass_qty: Decimal = Field(default=Decimal("0.000"), ge=Decimal("0.000"))
    remaining_qty: Decimal | None = Field(
        default=None,
        ge=Decimal("0.000"),
        description="Optional; defaults to total_qty - out_pass_qty and must match if supplied.",
    )
    status: AccessoryStockStatus = AccessoryStockStatus.OPEN
    is_active: bool = True

    @field_validator("item_code")
    @classmethod
    def validate_item_code(cls, v: str) -> str:
        cleaned = v.strip()
        if not cleaned:
            raise ValueError("item_code cannot be blank.")
        return cleaned

    @field_validator("collection_ref")
    @classmethod
    def validate_collection_ref(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned if cleaned else None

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
    def validate_balance_equation(self) -> AccessoryStockCreate:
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


class AccessoryStockUpdate(BaseModel):
    """Partial update payload for an existing accessory stock balance row."""

    collection_ref: str | None = Field(default=None, max_length=30)
    total_qty: Decimal | None = Field(default=None, ge=Decimal("0.000"))
    out_pass_qty: Decimal | None = Field(default=None, ge=Decimal("0.000"))
    remaining_qty: Decimal | None = Field(default=None, ge=Decimal("0.000"))
    status: AccessoryStockStatus | None = None
    is_active: bool | None = None

    @field_validator("collection_ref")
    @classmethod
    def validate_collection_ref(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned if cleaned else None

    @field_validator("total_qty", "out_pass_qty", "remaining_qty")
    @classmethod
    def validate_optional_qty(cls, v: Decimal | None) -> Decimal | None:
        if v is None:
            return None
        return _quantize_non_negative(v)


class AccessoryStockResponse(BaseModel):
    """Canonical representation of an `accessory_stock` row with catalog context."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    item_code: str
    collection_ref: str | None
    total_qty: Decimal
    out_pass_qty: Decimal
    remaining_qty: Decimal
    status: AccessoryStockStatus
    is_active: bool
    created_at: datetime
    updated_at: datetime
    product_description: str | None = None
    product_uom: str | None = None
    product_category: str | None = None


class ItemAccessoryStockResponse(BaseModel):
    """Aggregated stock totals plus all collection-scoped rows for one accessory item_code."""

    item_code: str
    product_description: str
    product_uom: str
    product_category: str | None
    row_count: int
    total_qty: Decimal
    out_pass_qty: Decimal
    remaining_qty: Decimal
    rows: list[AccessoryStockResponse]


class AccessoryStockSummaryResponse(BaseModel):
    """Aggregated stock statistics across all `accessory_stock` rows."""

    row_count: int
    active_row_count: int
    inactive_row_count: int
    unique_item_codes: int
    total_qty: Decimal
    out_pass_qty: Decimal
    remaining_qty: Decimal
    by_status: dict[str, int]
