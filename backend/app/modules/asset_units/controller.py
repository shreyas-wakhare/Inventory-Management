"""Controller orchestration for the `asset_units` serialized equipment module."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.dependencies import PaginationParams
from app.modules.asset_units.schemas import (
    AssetUnitCreate,
    AssetUnitResponse,
    AssetUnitSummaryResponse,
    AssetUnitUpdate,
)
from app.modules.asset_units.service import AssetUnitService
from app.shared.enums import AssetUnitStatus
from app.shared.schemas import APIResponse, PaginatedResponse, build_pagination_meta


class AssetUnitController:
    def __init__(self, db: Session) -> None:
        self.service = AssetUnitService(db)

    def list_units(
        self,
        *,
        pagination: PaginationParams,
        item_code: str | None = None,
        serial_number: str | None = None,
        status: AssetUnitStatus | None = None,
        current_collection_ref: str | None = None,
        is_active: bool | None = None,
        search: str | None = None,
    ) -> PaginatedResponse[AssetUnitResponse]:
        items, total = self.service.list_units(
            item_code=item_code,
            serial_number=serial_number,
            status=status,
            current_collection_ref=current_collection_ref,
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

    def get_summary(self) -> APIResponse[AssetUnitSummaryResponse]:
        return APIResponse(data=self.service.get_summary())

    def get_by_id(self, unit_id: int) -> APIResponse[AssetUnitResponse]:
        return APIResponse(data=self.service.get_by_id(unit_id))

    def get_by_serial(self, serial_number: str) -> APIResponse[AssetUnitResponse]:
        return APIResponse(data=self.service.get_by_serial(serial_number))

    def create_unit(self, payload: AssetUnitCreate) -> APIResponse[AssetUnitResponse]:
        return APIResponse(data=self.service.create_unit(payload), message="Asset unit created.")

    def update_unit(
        self, unit_id: int, payload: AssetUnitUpdate
    ) -> APIResponse[AssetUnitResponse]:
        return APIResponse(
            data=self.service.update_unit(unit_id, payload),
            message="Asset unit updated.",
        )

    def soft_delete_unit(self, unit_id: int) -> APIResponse[AssetUnitResponse]:
        return APIResponse(
            data=self.service.soft_delete_unit(unit_id),
            message="Asset unit deactivated.",
        )
