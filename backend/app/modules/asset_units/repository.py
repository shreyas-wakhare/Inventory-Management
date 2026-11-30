"""SQLAlchemy 2.0 repository for the `asset_units` serialized equipment table."""

from __future__ import annotations

from sqlalchemy import func, or_, select
from sqlalchemy.orm import joinedload

from app.modules.asset_units.models import AssetUnit
from app.modules.products.models import Product
from app.shared.repository import BaseRepository


class AssetUnitRepository(BaseRepository[AssetUnit]):
    model = AssetUnit

    def get_by_id_with_product(self, unit_id: int) -> AssetUnit | None:
        stmt = (
            select(AssetUnit)
            .options(joinedload(AssetUnit.product))
            .where(AssetUnit.id == unit_id)
        )
        return self.db.scalar(stmt)

    def get_by_serial_number(self, serial_number: str) -> AssetUnit | None:
        stmt = (
            select(AssetUnit)
            .options(joinedload(AssetUnit.product))
            .where(AssetUnit.serial_number == serial_number)
        )
        return self.db.scalar(stmt)

    def list_units(
        self,
        *,
        item_code: str | None = None,
        serial_number: str | None = None,
        status: str | None = None,
        current_collection_ref: str | None = None,
        is_active: bool | None = None,
        search: str | None = None,
        offset: int = 0,
        limit: int = 25,
    ) -> tuple[list[AssetUnit], int]:
        stmt = select(AssetUnit).join(Product, AssetUnit.item_code == Product.item_code)

        if item_code is not None:
            stmt = stmt.where(AssetUnit.item_code == item_code)
        if serial_number is not None:
            stmt = stmt.where(AssetUnit.serial_number == serial_number)
        if status is not None:
            stmt = stmt.where(AssetUnit.status == status)
        if current_collection_ref is not None:
            stmt = stmt.where(AssetUnit.current_collection_ref == current_collection_ref)
        if is_active is not None:
            stmt = stmt.where(AssetUnit.is_active.is_(is_active))
        if search:
            pattern = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    AssetUnit.serial_number.ilike(pattern),
                    AssetUnit.item_code.ilike(pattern),
                    AssetUnit.unit_label.ilike(pattern),
                    AssetUnit.current_collection_ref.ilike(pattern),
                    Product.description.ilike(pattern),
                )
            )

        total = self.count_query(stmt)
        rows = list(
            self.db.scalars(
                stmt.options(joinedload(AssetUnit.product))
                .order_by(AssetUnit.id.asc())
                .offset(offset)
                .limit(limit)
            ).all()
        )
        return rows, total

    def get_summary(self) -> dict[str, object]:
        """Return operational summary metrics scoped to active asset units, plus archived count."""
        active_count = int(
            self.db.scalar(
                select(func.count()).select_from(AssetUnit).where(AssetUnit.is_active.is_(True))
            )
            or 0
        )
        inactive_count = int(
            self.db.scalar(
                select(func.count()).select_from(AssetUnit).where(AssetUnit.is_active.is_(False))
            )
            or 0
        )
        unique_item_codes = int(
            self.db.scalar(
                select(func.count(func.distinct(AssetUnit.item_code))).where(
                    AssetUnit.is_active.is_(True)
                )
            )
            or 0
        )
        with_collection_ref_count = int(
            self.db.scalar(
                select(func.count())
                .select_from(AssetUnit)
                .where(
                    AssetUnit.is_active.is_(True),
                    AssetUnit.current_collection_ref.is_not(None),
                )
            )
            or 0
        )
        status_rows = self.db.execute(
            select(AssetUnit.status, func.count())
            .where(AssetUnit.is_active.is_(True))
            .group_by(AssetUnit.status)
            .order_by(AssetUnit.status.asc())
        ).all()
        return {
            "total": active_count,
            "active_count": active_count,
            "inactive_count": inactive_count,
            "unique_item_codes": unique_item_codes,
            "with_collection_ref_count": with_collection_ref_count,
            "by_status": {str(k): int(v) for k, v in status_rows},
        }
