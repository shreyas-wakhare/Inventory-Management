"""Pydantic v2 DTOs for the `asset_units` serialized equipment module."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.shared.enums import AssetUnitStatus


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


class AssetUnitCreate(BaseModel):
    """Request payload for registering a physical serialized asset unit."""

    item_code: str = Field(..., min_length=1, max_length=50)
    serial_number: str = Field(..., min_length=1, max_length=50)
    unit_label: str | None = Field(default=None, max_length=150)
    status: AssetUnitStatus = AssetUnitStatus.AVAILABLE
    current_collection_ref: str | None = Field(default=None, max_length=30)
    is_active: bool = True

    @field_validator("item_code", "serial_number")
    @classmethod
    def validate_required_strings(cls, v: str) -> str:
        return _strip_required(v)

    @field_validator("unit_label", "current_collection_ref")
    @classmethod
    def validate_optional_strings(cls, v: str | None) -> str | None:
        return _strip_optional(v)


class AssetUnitUpdate(BaseModel):
    """Partial update payload for an existing serialized asset unit."""

    unit_label: str | None = Field(default=None, max_length=150)
    status: AssetUnitStatus | None = None
    current_collection_ref: str | None = Field(default=None, max_length=30)
    is_active: bool | None = None

    @field_validator("unit_label", "current_collection_ref")
    @classmethod
    def validate_optional_strings(cls, v: str | None) -> str | None:
        return _strip_optional(v)


class AssetUnitResponse(BaseModel):
    """Canonical representation of an `asset_units` record with catalog context."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    item_code: str
    serial_number: str
    unit_label: str | None
    status: AssetUnitStatus
    current_collection_ref: str | None
    is_active: bool
    created_at: datetime
    updated_at: datetime
    product_description: str | None = None
    product_category: str | None = None
    product_sub_category: str | None = None


class AssetUnitSummaryResponse(BaseModel):
    """Aggregated summary statistics across serialized physical asset units."""

    total: int
    active_count: int
    inactive_count: int
    unique_item_codes: int
    with_collection_ref_count: int
    by_status: dict[str, int]
