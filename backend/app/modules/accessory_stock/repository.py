"""SQLAlchemy 2.0 repository for the `accessory_stock` balances table."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import func, or_, select
from sqlalchemy.orm import joinedload

from app.modules.accessory_stock.models import AccessoryStock
from app.modules.products.models import Product
from app.shared.repository import BaseRepository

QUANTIZE_3DP = Decimal("0.001")


class AccessoryStockRepository(BaseRepository[AccessoryStock]):
    model = AccessoryStock

    def get_by_id_with_product(self, stock_id: int) -> AccessoryStock | None:
        stmt = (
            select(AccessoryStock)
            .options(joinedload(AccessoryStock.product))
            .where(AccessoryStock.id == stock_id)
        )
        return self.db.scalar(stmt)

    def list_by_item_code(
        self,
        item_code: str,
        *,
        is_active: bool | None = None,
    ) -> list[AccessoryStock]:
        """Return all collection-scoped stock rows for a given accessory item_code."""
        stmt = (
            select(AccessoryStock)
            .options(joinedload(AccessoryStock.product))
            .where(AccessoryStock.item_code == item_code)
        )
        if is_active is not None:
            stmt = stmt.where(AccessoryStock.is_active.is_(is_active))
        return list(self.db.scalars(stmt.order_by(AccessoryStock.id.asc())).all())

    def list_stock(
        self,
        *,
        item_code: str | None = None,
        collection_ref: str | None = None,
        status: str | None = None,
        is_active: bool | None = None,
        search: str | None = None,
        offset: int = 0,
        limit: int = 25,
    ) -> tuple[list[AccessoryStock], int]:
        stmt = select(AccessoryStock).join(Product, AccessoryStock.item_code == Product.item_code)

        if item_code is not None:
            stmt = stmt.where(AccessoryStock.item_code == item_code)
        if collection_ref is not None:
            stmt = stmt.where(AccessoryStock.collection_ref == collection_ref)
        if status is not None:
            stmt = stmt.where(AccessoryStock.status == status)
        if is_active is not None:
            stmt = stmt.where(AccessoryStock.is_active.is_(is_active))
        if search:
            pattern = f"%{search.strip()}%"
            stmt = stmt.where(
                or_(
                    AccessoryStock.item_code.ilike(pattern),
                    AccessoryStock.collection_ref.ilike(pattern),
                    Product.description.ilike(pattern),
                )
            )

        total = self.count_query(stmt)
        rows = list(
            self.db.scalars(
                stmt.options(joinedload(AccessoryStock.product))
                .order_by(AccessoryStock.id.asc())
                .offset(offset)
                .limit(limit)
            ).all()
        )
        return rows, total

    def get_summary(self) -> dict[str, object]:
        """Return operational summary metrics scoped to active stock rows, plus archived count."""
        agg = self.db.execute(
            select(
                func.count(AccessoryStock.id),
                func.count(func.distinct(AccessoryStock.item_code)),
                func.coalesce(func.sum(AccessoryStock.total_qty), Decimal("0.000")),
                func.coalesce(func.sum(AccessoryStock.out_pass_qty), Decimal("0.000")),
                func.coalesce(func.sum(AccessoryStock.remaining_qty), Decimal("0.000")),
            ).where(AccessoryStock.is_active.is_(True))
        ).one()

        inactive_row_count = int(
            self.db.scalar(
                select(func.count())
                .select_from(AccessoryStock)
                .where(AccessoryStock.is_active.is_(False))
            )
            or 0
        )
        status_rows = self.db.execute(
            select(AccessoryStock.status, func.count())
            .where(AccessoryStock.is_active.is_(True))
            .group_by(AccessoryStock.status)
            .order_by(AccessoryStock.status.asc())
        ).all()

        active_row_count = int(agg[0] or 0)
        return {
            "row_count": active_row_count,
            "active_row_count": active_row_count,
            "inactive_row_count": inactive_row_count,
            "unique_item_codes": int(agg[1] or 0),
            "total_qty": Decimal(agg[2]).quantize(QUANTIZE_3DP),
            "out_pass_qty": Decimal(agg[3]).quantize(QUANTIZE_3DP),
            "remaining_qty": Decimal(agg[4]).quantize(QUANTIZE_3DP),
            "by_status": {str(k): int(v) for k, v in status_rows},
        }
