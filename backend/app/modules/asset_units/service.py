"""Business logic layer for the `asset_units` serialized equipment module."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.exceptions import (
    DuplicateBusinessKeyError,
    NotFoundError,
    ValidationDomainError,
)
from app.modules.asset_units.models import AssetUnit
from app.modules.asset_units.repository import AssetUnitRepository
from app.modules.asset_units.schemas import (
    AssetUnitCreate,
    AssetUnitResponse,
    AssetUnitSummaryResponse,
    AssetUnitUpdate,
)
from app.modules.products.repository import ProductRepository
from app.shared.enums import AssetUnitStatus


class AssetUnitService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = AssetUnitRepository(db)
        self.product_repo = ProductRepository(db)

    def list_units(
        self,
        *,
        item_code: str | None = None,
        serial_number: str | None = None,
        status: AssetUnitStatus | None = None,
        current_collection_ref: str | None = None,
        is_active: bool | None = None,
        search: str | None = None,
        offset: int = 0,
        limit: int = 25,
    ) -> tuple[list[AssetUnitResponse], int]:
        rows, total = self.repo.list_units(
            item_code=item_code.strip() if item_code else None,
            serial_number=serial_number.strip() if serial_number else None,
            status=status.value if status is not None else None,
            current_collection_ref=(
                current_collection_ref.strip() if current_collection_ref else None
            ),
            is_active=is_active,
            search=search,
            offset=offset,
            limit=limit,
        )
        return [self._to_response(row) for row in rows], total

    def get_summary(self) -> AssetUnitSummaryResponse:
        return AssetUnitSummaryResponse.model_validate(self.repo.get_summary())

    def get_by_id(self, unit_id: int) -> AssetUnitResponse:
        unit = self.repo.get_by_id_with_product(unit_id)
        if unit is None:
            raise NotFoundError(f"Asset unit with id={unit_id} was not found.")
        return self._to_response(unit)

    def get_by_serial(self, serial_number: str) -> AssetUnitResponse:
        cleaned = serial_number.strip()
        unit = self.repo.get_by_serial_number(cleaned)
        if unit is None:
            raise NotFoundError(f"Asset unit with serial_number='{cleaned}' was not found.")
        return self._to_response(unit)

    def create_unit(self, payload: AssetUnitCreate) -> AssetUnitResponse:
        product = self.product_repo.get_by_item_code(payload.item_code)
        if product is None:
            raise NotFoundError(
                f"Parent product with item_code='{payload.item_code}' was not found."
            )
        if not product.is_serialized:
            raise ValidationDomainError(
                f"Product '{payload.item_code}' is not serialized and cannot own asset_units.",
                details={"item_code": payload.item_code, "product_type": product.product_type},
            )

        existing = self.repo.get_by_serial_number(payload.serial_number)
        if existing is not None:
            raise DuplicateBusinessKeyError(
                f"Asset unit with serial_number='{payload.serial_number}' already exists.",
                details={"serial_number": payload.serial_number},
            )

        unit = AssetUnit(
            item_code=payload.item_code,
            serial_number=payload.serial_number,
            unit_label=payload.unit_label,
            status=payload.status.value,
            current_collection_ref=payload.current_collection_ref,
            is_active=payload.is_active,
        )
        self.db.add(unit)
        self.db.commit()
        loaded = self.repo.get_by_id_with_product(unit.id)
        assert loaded is not None
        return self._to_response(loaded)

    def update_unit(self, unit_id: int, payload: AssetUnitUpdate) -> AssetUnitResponse:
        unit = self.repo.get_by_id_with_product(unit_id)
        if unit is None:
            raise NotFoundError(f"Asset unit with id={unit_id} was not found.")

        updates = payload.model_dump(exclude_unset=True)
        if "status" in updates and updates["status"] is not None:
            updates["status"] = updates["status"].value

        for field_name, value in updates.items():
            setattr(unit, field_name, value)

        self.db.commit()
        self.db.refresh(unit)
        loaded = self.repo.get_by_id_with_product(unit.id)
        assert loaded is not None
        return self._to_response(loaded)

    def soft_delete_unit(self, unit_id: int) -> AssetUnitResponse:
        unit = self.repo.get_by_id_with_product(unit_id)
        if unit is None:
            raise NotFoundError(f"Asset unit with id={unit_id} was not found.")

        unit.is_active = False
        self.db.commit()
        self.db.refresh(unit)
        loaded = self.repo.get_by_id_with_product(unit.id)
        assert loaded is not None
        return self._to_response(loaded)

    @staticmethod
    def _to_response(unit: AssetUnit) -> AssetUnitResponse:
        return AssetUnitResponse(
            id=unit.id,
            item_code=unit.item_code,
            serial_number=unit.serial_number,
            unit_label=unit.unit_label,
            status=AssetUnitStatus(unit.status),
            current_collection_ref=unit.current_collection_ref,
            is_active=unit.is_active,
            created_at=unit.created_at,
            updated_at=unit.updated_at,
            product_description=unit.product.description if unit.product else None,
            product_category=unit.product.category if unit.product else None,
            product_sub_category=unit.product.sub_category if unit.product else None,
        )
