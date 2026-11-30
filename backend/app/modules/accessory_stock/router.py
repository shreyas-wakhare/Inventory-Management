"""FastAPI router for the `accessory_stock` balances endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Query, status

from app.core.dependencies import DbSession, PaginationDep
from app.modules.accessory_stock.controller import AccessoryStockController
from app.modules.accessory_stock.schemas import (
    AccessoryStockCreate,
    AccessoryStockResponse,
    AccessoryStockSummaryResponse,
    AccessoryStockUpdate,
    ItemAccessoryStockResponse,
)
from app.shared.enums import AccessoryStockStatus
from app.shared.schemas import APIResponse, PaginatedResponse

router = APIRouter(prefix="/accessory-stock", tags=["accessory-stock"])


@router.get("", response_model=PaginatedResponse[AccessoryStockResponse])
def list_accessory_stock(
    db: DbSession,
    pagination: PaginationDep,
    item_code: str | None = Query(default=None),
    collection_ref: str | None = Query(default=None),
    status_filter: AccessoryStockStatus | None = Query(default=None, alias="status"),
    is_active: bool | None = Query(default=None),
    search: str | None = Query(
        default=None,
        description="Search item_code, collection_ref, or product description",
    ),
) -> PaginatedResponse[AccessoryStockResponse]:
    return AccessoryStockController(db).list_stock(
        pagination=pagination,
        item_code=item_code,
        collection_ref=collection_ref,
        status=status_filter,
        is_active=is_active,
        search=search,
    )


@router.get("/summary", response_model=APIResponse[AccessoryStockSummaryResponse])
def get_accessory_stock_summary(db: DbSession) -> APIResponse[AccessoryStockSummaryResponse]:
    return AccessoryStockController(db).get_summary()


@router.get("/by-item/{item_code}", response_model=APIResponse[ItemAccessoryStockResponse])
def get_accessory_stock_by_item(
    item_code: str,
    db: DbSession,
    is_active: bool | None = Query(default=None),
) -> APIResponse[ItemAccessoryStockResponse]:
    return AccessoryStockController(db).get_by_item_code(item_code, is_active=is_active)


@router.get("/{stock_id}", response_model=APIResponse[AccessoryStockResponse])
def get_accessory_stock_by_id(
    stock_id: int,
    db: DbSession,
) -> APIResponse[AccessoryStockResponse]:
    return AccessoryStockController(db).get_by_id(stock_id)


@router.post(
    "",
    response_model=APIResponse[AccessoryStockResponse],
    status_code=status.HTTP_201_CREATED,
)
def create_accessory_stock(
    payload: AccessoryStockCreate,
    db: DbSession,
) -> APIResponse[AccessoryStockResponse]:
    return AccessoryStockController(db).create_stock(payload)


@router.patch("/{stock_id}", response_model=APIResponse[AccessoryStockResponse])
def update_accessory_stock(
    stock_id: int,
    payload: AccessoryStockUpdate,
    db: DbSession,
) -> APIResponse[AccessoryStockResponse]:
    return AccessoryStockController(db).update_stock(stock_id, payload)


@router.delete("/{stock_id}", response_model=APIResponse[AccessoryStockResponse])
def soft_delete_accessory_stock(
    stock_id: int,
    db: DbSession,
) -> APIResponse[AccessoryStockResponse]:
    return AccessoryStockController(db).soft_delete_stock(stock_id)
