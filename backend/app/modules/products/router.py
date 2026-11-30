"""FastAPI router for the `products` master catalog endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Query, status

from app.core.dependencies import DbSession, PaginationDep
from app.modules.products.controller import ProductController
from app.modules.products.schemas import (
    ProductCreate,
    ProductDetailResponse,
    ProductResponse,
    ProductSummaryResponse,
    ProductUpdate,
)
from app.shared.enums import ProductType
from app.shared.schemas import APIResponse, PaginatedResponse

router = APIRouter(prefix="/products", tags=["products"])


@router.get("", response_model=PaginatedResponse[ProductResponse])
def list_products(
    db: DbSession,
    pagination: PaginationDep,
    product_type: ProductType | None = Query(default=None),
    is_serialized: bool | None = Query(default=None),
    category: str | None = Query(default=None),
    sub_category: str | None = Query(default=None),
    is_active: bool | None = Query(default=None),
    search: str | None = Query(default=None, description="Search item_code or description"),
) -> PaginatedResponse[ProductResponse]:
    return ProductController(db).list_products(
        pagination=pagination,
        product_type=product_type,
        is_serialized=is_serialized,
        category=category,
        sub_category=sub_category,
        is_active=is_active,
        search=search,
    )


@router.get("/summary", response_model=APIResponse[ProductSummaryResponse])
def get_products_summary(db: DbSession) -> APIResponse[ProductSummaryResponse]:
    return ProductController(db).get_summary()


@router.get("/by-code/{item_code}", response_model=APIResponse[ProductDetailResponse])
def get_product_by_code(
    item_code: str,
    db: DbSession,
) -> APIResponse[ProductDetailResponse]:
    return ProductController(db).get_by_item_code(item_code)


@router.get("/{product_id}", response_model=APIResponse[ProductDetailResponse])
def get_product_by_id(
    product_id: int,
    db: DbSession,
) -> APIResponse[ProductDetailResponse]:
    return ProductController(db).get_by_id(product_id)


@router.post(
    "",
    response_model=APIResponse[ProductDetailResponse],
    status_code=status.HTTP_201_CREATED,
)
def create_product(
    payload: ProductCreate,
    db: DbSession,
) -> APIResponse[ProductDetailResponse]:
    return ProductController(db).create_product(payload)


@router.patch("/{product_id}", response_model=APIResponse[ProductDetailResponse])
def update_product(
    product_id: int,
    payload: ProductUpdate,
    db: DbSession,
) -> APIResponse[ProductDetailResponse]:
    return ProductController(db).update_product(product_id, payload)


@router.delete("/{product_id}", response_model=APIResponse[ProductResponse])
def soft_delete_product(
    product_id: int,
    db: DbSession,
) -> APIResponse[ProductResponse]:
    return ProductController(db).soft_delete_product(product_id)
