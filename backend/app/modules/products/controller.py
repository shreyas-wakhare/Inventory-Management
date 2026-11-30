"""Controller orchestration for the `products` master catalog module."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.dependencies import PaginationParams
from app.modules.products.schemas import (
    ProductCreate,
    ProductDetailResponse,
    ProductResponse,
    ProductSummaryResponse,
    ProductUpdate,
)
from app.modules.products.service import ProductService
from app.shared.enums import ProductType
from app.shared.schemas import APIResponse, PaginatedResponse, build_pagination_meta


class ProductController:
    def __init__(self, db: Session) -> None:
        self.service = ProductService(db)

    def list_products(
        self,
        *,
        pagination: PaginationParams,
        product_type: ProductType | None = None,
        is_serialized: bool | None = None,
        category: str | None = None,
        sub_category: str | None = None,
        is_active: bool | None = None,
        search: str | None = None,
    ) -> PaginatedResponse[ProductResponse]:
        items, total = self.service.list_products(
            product_type=product_type,
            is_serialized=is_serialized,
            category=category,
            sub_category=sub_category,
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

    def get_summary(self) -> APIResponse[ProductSummaryResponse]:
        return APIResponse(data=self.service.get_summary())

    def get_by_id(self, product_id: int) -> APIResponse[ProductDetailResponse]:
        return APIResponse(data=self.service.get_by_id(product_id))

    def get_by_item_code(self, item_code: str) -> APIResponse[ProductDetailResponse]:
        return APIResponse(data=self.service.get_by_item_code(item_code))

    def create_product(self, payload: ProductCreate) -> APIResponse[ProductDetailResponse]:
        return APIResponse(data=self.service.create_product(payload), message="Product created.")

    def update_product(
        self, product_id: int, payload: ProductUpdate
    ) -> APIResponse[ProductDetailResponse]:
        return APIResponse(
            data=self.service.update_product(product_id, payload),
            message="Product updated.",
        )

    def soft_delete_product(self, product_id: int) -> APIResponse[ProductResponse]:
        return APIResponse(
            data=self.service.soft_delete_product(product_id),
            message="Product deactivated.",
        )
