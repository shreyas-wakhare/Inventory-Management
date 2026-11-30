"""Controller orchestration for Delivery Orders (/api/v1/do) and Collection Orders (/api/v1/co)."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.dependencies import PaginationParams
from app.modules.orders.schemas import (
    CollectionOrderCreate,
    CollectionOrderDetailResponse,
    CollectionOrderResponse,
    CollectionOrderSummaryResponse,
    DeliveryOrderCreate,
    DeliveryOrderDetailResponse,
    DeliveryOrderResponse,
    DeliveryOrderSummaryResponse,
)
from app.modules.orders.service import OrdersService
from app.shared.enums import CollectionSourceType, DeliveryDestinationType
from app.shared.schemas import APIResponse, PaginatedResponse, build_pagination_meta


def _resolve_pagination(
    pagination: PaginationParams,
    limit_override: int | None,
    offset_override: int | None,
) -> tuple[int, int, int]:
    effective_limit = limit_override if limit_override is not None else pagination.page_size
    effective_offset = offset_override if offset_override is not None else pagination.offset
    effective_page = (
        (effective_offset // effective_limit) + 1
        if offset_override is not None
        else pagination.page
    )
    return effective_page, effective_limit, effective_offset


class DeliveryOrderController:
    def __init__(self, db: Session) -> None:
        self.service = OrdersService(db)

    def list_delivery_orders(
        self,
        *,
        pagination: PaginationParams,
        limit_override: int | None = None,
        offset_override: int | None = None,
        search: str | None = None,
        destination_type: DeliveryDestinationType | None = None,
        project_code: str | None = None,
        supplier_name: str | None = None,
    ) -> PaginatedResponse[DeliveryOrderResponse]:
        page, limit, offset = _resolve_pagination(
            pagination, limit_override, offset_override
        )
        items, total = self.service.list_delivery_orders(
            search=search,
            destination_type=destination_type,
            project_code=project_code,
            supplier_name=supplier_name,
            offset=offset,
            limit=limit,
        )
        return PaginatedResponse(
            items=items,
            meta=build_pagination_meta(page=page, page_size=limit, total=total),
        )

    def get_summary(self) -> APIResponse[DeliveryOrderSummaryResponse]:
        return APIResponse(data=self.service.get_delivery_orders_summary())

    def get_by_id(self, do_id: int) -> APIResponse[DeliveryOrderDetailResponse]:
        return APIResponse(data=self.service.get_delivery_order_by_id(do_id))

    def create_delivery_order(
        self, payload: DeliveryOrderCreate
    ) -> APIResponse[DeliveryOrderDetailResponse]:
        return APIResponse(
            data=self.service.create_delivery_order(payload),
            message="Delivery Order created.",
        )


class CollectionOrderController:
    def __init__(self, db: Session) -> None:
        self.service = OrdersService(db)

    def list_collection_orders(
        self,
        *,
        pagination: PaginationParams,
        limit_override: int | None = None,
        offset_override: int | None = None,
        search: str | None = None,
        source_type: CollectionSourceType | None = None,
        project_code: str | None = None,
        supplier_name: str | None = None,
    ) -> PaginatedResponse[CollectionOrderResponse]:
        page, limit, offset = _resolve_pagination(
            pagination, limit_override, offset_override
        )
        items, total = self.service.list_collection_orders(
            search=search,
            source_type=source_type,
            project_code=project_code,
            supplier_name=supplier_name,
            offset=offset,
            limit=limit,
        )
        return PaginatedResponse(
            items=items,
            meta=build_pagination_meta(page=page, page_size=limit, total=total),
        )

    def get_summary(self) -> APIResponse[CollectionOrderSummaryResponse]:
        return APIResponse(data=self.service.get_collection_orders_summary())

    def get_by_id(self, co_id: int) -> APIResponse[CollectionOrderDetailResponse]:
        return APIResponse(data=self.service.get_collection_order_by_id(co_id))

    def create_collection_order(
        self, payload: CollectionOrderCreate
    ) -> APIResponse[CollectionOrderDetailResponse]:
        return APIResponse(
            data=self.service.create_collection_order(payload),
            message="Collection Order created.",
        )
