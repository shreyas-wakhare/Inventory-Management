"""FastAPI routers for Delivery Orders (/api/v1/do) and Collection Orders (/api/v1/co)."""

from __future__ import annotations

from fastapi import APIRouter, Query, status

from app.core.dependencies import DbSession, PaginationDep
from app.modules.orders.controller import (
    CollectionOrderController,
    DeliveryOrderController,
)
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
from app.shared.enums import CollectionSourceType, DeliveryDestinationType
from app.shared.schemas import APIResponse, PaginatedResponse

do_router = APIRouter(prefix="/do", tags=["delivery-orders"])
co_router = APIRouter(prefix="/co", tags=["collection-orders"])


# ---------------------------------------------------------------------------
# Delivery Orders (/api/v1/do)
# ---------------------------------------------------------------------------


@do_router.get("", response_model=PaginatedResponse[DeliveryOrderResponse])
def list_delivery_orders(
    db: DbSession,
    pagination: PaginationDep,
    search: str | None = Query(
        default=None,
        description="Search do_number, project_code, project_name, supplier_name, or remarks",
    ),
    destination_type: DeliveryDestinationType | None = Query(default=None),
    project_code: str | None = Query(default=None),
    supplier_name: str | None = Query(default=None),
    limit: int | None = Query(
        default=None, ge=1, le=100, description="Optional limit override"
    ),
    offset: int | None = Query(
        default=None, ge=0, description="Optional offset override"
    ),
) -> PaginatedResponse[DeliveryOrderResponse]:
    return DeliveryOrderController(db).list_delivery_orders(
        pagination=pagination,
        limit_override=limit,
        offset_override=offset,
        search=search,
        destination_type=destination_type,
        project_code=project_code,
        supplier_name=supplier_name,
    )


@do_router.get("/summary", response_model=APIResponse[DeliveryOrderSummaryResponse])
def get_delivery_orders_summary(
    db: DbSession,
) -> APIResponse[DeliveryOrderSummaryResponse]:
    return DeliveryOrderController(db).get_summary()


@do_router.get("/{do_id}", response_model=APIResponse[DeliveryOrderDetailResponse])
def get_delivery_order_by_id(
    do_id: int,
    db: DbSession,
) -> APIResponse[DeliveryOrderDetailResponse]:
    return DeliveryOrderController(db).get_by_id(do_id)


@do_router.post(
    "",
    response_model=APIResponse[DeliveryOrderDetailResponse],
    status_code=status.HTTP_201_CREATED,
)
def create_delivery_order(
    payload: DeliveryOrderCreate,
    db: DbSession,
) -> APIResponse[DeliveryOrderDetailResponse]:
    return DeliveryOrderController(db).create_delivery_order(payload)


# ---------------------------------------------------------------------------
# Collection Orders (/api/v1/co)
# ---------------------------------------------------------------------------


@co_router.get("", response_model=PaginatedResponse[CollectionOrderResponse])
def list_collection_orders(
    db: DbSession,
    pagination: PaginationDep,
    search: str | None = Query(
        default=None,
        description="Search co_number, project_code, project_name, supplier_name, or remarks",
    ),
    source_type: CollectionSourceType | None = Query(default=None),
    project_code: str | None = Query(default=None),
    supplier_name: str | None = Query(default=None),
    limit: int | None = Query(
        default=None, ge=1, le=100, description="Optional limit override"
    ),
    offset: int | None = Query(
        default=None, ge=0, description="Optional offset override"
    ),
) -> PaginatedResponse[CollectionOrderResponse]:
    return CollectionOrderController(db).list_collection_orders(
        pagination=pagination,
        limit_override=limit,
        offset_override=offset,
        search=search,
        source_type=source_type,
        project_code=project_code,
        supplier_name=supplier_name,
    )


@co_router.get("/summary", response_model=APIResponse[CollectionOrderSummaryResponse])
def get_collection_orders_summary(
    db: DbSession,
) -> APIResponse[CollectionOrderSummaryResponse]:
    return CollectionOrderController(db).get_summary()


@co_router.get("/{co_id}", response_model=APIResponse[CollectionOrderDetailResponse])
def get_collection_order_by_id(
    co_id: int,
    db: DbSession,
) -> APIResponse[CollectionOrderDetailResponse]:
    return CollectionOrderController(db).get_by_id(co_id)


@co_router.post(
    "",
    response_model=APIResponse[CollectionOrderDetailResponse],
    status_code=status.HTTP_201_CREATED,
)
def create_collection_order(
    payload: CollectionOrderCreate,
    db: DbSession,
) -> APIResponse[CollectionOrderDetailResponse]:
    return CollectionOrderController(db).create_collection_order(payload)
