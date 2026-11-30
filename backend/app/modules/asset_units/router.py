"""FastAPI router for the `asset_units` serialized equipment endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Query, status

from app.core.dependencies import DbSession, PaginationDep
from app.modules.asset_units.controller import AssetUnitController
from app.modules.asset_units.schemas import (
    AssetUnitCreate,
    AssetUnitResponse,
    AssetUnitSummaryResponse,
    AssetUnitUpdate,
)
from app.shared.enums import AssetUnitStatus
from app.shared.schemas import APIResponse, PaginatedResponse

router = APIRouter(prefix="/asset-units", tags=["asset-units"])


@router.get("", response_model=PaginatedResponse[AssetUnitResponse])
def list_asset_units(
    db: DbSession,
    pagination: PaginationDep,
    item_code: str | None = Query(default=None),
    serial_number: str | None = Query(default=None),
    status_filter: AssetUnitStatus | None = Query(default=None, alias="status"),
    current_collection_ref: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    search: str | None = Query(
        default=None,
        description="Search serial_number, item_code, unit_label, collection_ref, or description",
    ),
) -> PaginatedResponse[AssetUnitResponse]:
    return AssetUnitController(db).list_units(
        pagination=pagination,
        item_code=item_code,
        serial_number=serial_number,
        status=status_filter,
        current_collection_ref=current_collection_ref,
        is_active=is_active,
        search=search,
    )


@router.get("/summary", response_model=APIResponse[AssetUnitSummaryResponse])
def get_asset_units_summary(db: DbSession) -> APIResponse[AssetUnitSummaryResponse]:
    return AssetUnitController(db).get_summary()


@router.get("/by-serial/{serial_number}", response_model=APIResponse[AssetUnitResponse])
def get_asset_unit_by_serial(
    serial_number: str,
    db: DbSession,
) -> APIResponse[AssetUnitResponse]:
    return AssetUnitController(db).get_by_serial(serial_number)


@router.get("/{unit_id}", response_model=APIResponse[AssetUnitResponse])
def get_asset_unit_by_id(
    unit_id: int,
    db: DbSession,
) -> APIResponse[AssetUnitResponse]:
    return AssetUnitController(db).get_by_id(unit_id)


@router.post("", response_model=APIResponse[AssetUnitResponse], status_code=status.HTTP_201_CREATED)
def create_asset_unit(
    payload: AssetUnitCreate,
    db: DbSession,
) -> APIResponse[AssetUnitResponse]:
    return AssetUnitController(db).create_unit(payload)


@router.patch("/{unit_id}", response_model=APIResponse[AssetUnitResponse])
def update_asset_unit(
    unit_id: int,
    payload: AssetUnitUpdate,
    db: DbSession,
) -> APIResponse[AssetUnitResponse]:
    return AssetUnitController(db).update_unit(unit_id, payload)


@router.delete("/{unit_id}", response_model=APIResponse[AssetUnitResponse])
def soft_delete_asset_unit(
    unit_id: int,
    db: DbSession,
) -> APIResponse[AssetUnitResponse]:
    return AssetUnitController(db).soft_delete_unit(unit_id)
