"""Controller orchestration for the `accessory_stock` balances module."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.dependencies import PaginationParams
from app.modules.accessory_stock.schemas import (
    AccessoryStockCreate,
    AccessoryStockResponse,
    AccessoryStockSummaryResponse,
    AccessoryStockUpdate,
    ItemAccessoryStockResponse,
)
from app.modules.accessory_stock.service import AccessoryStockService
from app.shared.enums import AccessoryStockStatus
from app.shared.schemas import APIResponse, PaginatedResponse, build_pagination_meta


class AccessoryStockController:
    def __init__(self, db: Session) -> None:
        self.service = AccessoryStockService(db)

    def list_stock(
        self,
        *,
        pagination: PaginationParams,
        item_code: str | None = None,
        collection_ref: str | None = None,
        status: AccessoryStockStatus | None = None,
        is_active: bool | None = None,
        search: str | None = None,
    ) -> PaginatedResponse[AccessoryStockResponse]:
        items, total = self.service.list_stock(
            item_code=item_code,
            collection_ref=collection_ref,
            status=status,
            is_active=is_active,
            search=search,
            offset=pagination.offset,
            limit=pagination.page_size,
        )
        return PaginatedResponse(
            items=items,
            meta=build_pagination_meta(
                page=pagination.page,
                page_size=pagination.page_size,
                total=total,
            ),
        )

    def get_summary(self) -> APIResponse[AccessoryStockSummaryResponse]:
        return APIResponse(data=self.service.get_summary())

    def get_by_item_code(
        self,
        item_code: str,
        *,
        is_active: bool | None = None,
    ) -> APIResponse[ItemAccessoryStockResponse]:
        return APIResponse(data=self.service.get_by_item_code(item_code, is_active=is_active))

    def get_by_id(self, stock_id: int) -> APIResponse[AccessoryStockResponse]:
        return APIResponse(data=self.service.get_by_id(stock_id))

    def create_stock(
        self, payload: AccessoryStockCreate
    ) -> APIResponse[AccessoryStockResponse]:
        return APIResponse(
            data=self.service.create_stock(payload),
            message="Accessory stock row created.",
        )

    def update_stock(
        self, stock_id: int, payload: AccessoryStockUpdate
    ) -> APIResponse[AccessoryStockResponse]:
        return APIResponse(
            data=self.service.update_stock(stock_id, payload),
            message="Accessory stock row updated.",
        )

    def soft_delete_stock(self, stock_id: int) -> APIResponse[AccessoryStockResponse]:
        return APIResponse(
            data=self.service.soft_delete_stock(stock_id),
            message="Accessory stock row deactivated.",
        )
