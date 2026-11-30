"""SQLAlchemy 2.0 repository for the `products` master catalog table."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import Select, case, func, or_, select

from app.modules.accessory_stock.models import AccessoryStock
from app.modules.asset_units.models import AssetUnit
from app.modules.products.models import Product
from app.shared.enums import AssetUnitStatus
from app.shared.repository import BaseRepository

QUANTIZE_3DP = Decimal("0.001")


@dataclass(frozen=True)
class ProductLiveQuantities:
    """Live aggregated inventory counts/quantities derived from active child rows."""

    active_units_count: int = 0
    available_units_count: int = 0
    delivered_units_count: int = 0
    stock_total_qty: Decimal = Decimal("0.000")
    stock_out_pass_qty: Decimal = Decimal("0.000")
    stock_remaining_qty: Decimal = Decimal("0.000")
    stock_rows_count: int = 0


def _build_live_quantities_subqueries() -> tuple[Any, Any]:
    """Build grouped subqueries over active asset_units and active accessory_stock."""
    units_subq = (
        select(
            AssetUnit.item_code.label("item_code"),
            func.count(AssetUnit.id).label("active_units_count"),
            func.count(
                case((AssetUnit.status == AssetUnitStatus.AVAILABLE.value, 1))
            ).label("available_units_count"),
            func.count(
                case((AssetUnit.status == AssetUnitStatus.DELIVERED.value, 1))
            ).label("delivered_units_count"),
        )
        .where(AssetUnit.is_active.is_(True))
        .group_by(AssetUnit.item_code)
        .subquery("active_units_agg")
    )

    stock_subq = (
        select(
            AccessoryStock.item_code.label("item_code"),
            func.count(AccessoryStock.id).label("stock_rows_count"),
            func.coalesce(func.sum(AccessoryStock.total_qty), Decimal("0.000")).label(
                "stock_total_qty"
            ),
            func.coalesce(func.sum(AccessoryStock.out_pass_qty), Decimal("0.000")).label(
                "stock_out_pass_qty"
            ),
            func.coalesce(func.sum(AccessoryStock.remaining_qty), Decimal("0.000")).label(
                "stock_remaining_qty"
            ),
        )
        .where(AccessoryStock.is_active.is_(True))
        .group_by(AccessoryStock.item_code)
        .subquery("active_stock_agg")
    )

    return units_subq, stock_subq


def _row_to_product_with_quantities(row: Any) -> tuple[Product, ProductLiveQuantities]:
    product: Product = row[0]
    quantities = ProductLiveQuantities(
        active_units_count=int(row[1] or 0),
        available_units_count=int(row[2] or 0),
        delivered_units_count=int(row[3] or 0),
        stock_rows_count=int(row[4] or 0),
        stock_total_qty=Decimal(row[5] if row[5] is not None else Decimal("0.000")).quantize(
            QUANTIZE_3DP
        ),
        stock_out_pass_qty=Decimal(row[6] if row[6] is not None else Decimal("0.000")).quantize(
            QUANTIZE_3DP
        ),
        stock_remaining_qty=Decimal(row[7] if row[7] is not None else Decimal("0.000")).quantize(
            QUANTIZE_3DP
        ),
    )
    return product, quantities


class ProductRepository(BaseRepository[Product]):
    model = Product

    def _select_with_quantities(self) -> Select[Any]:
        units_subq, stock_subq = _build_live_quantities_subqueries()
        return (
            select(
                Product,
                func.coalesce(units_subq.c.active_units_count, 0),
                func.coalesce(units_subq.c.available_units_count, 0),
                func.coalesce(units_subq.c.delivered_units_count, 0),
                func.coalesce(stock_subq.c.stock_rows_count, 0),
                func.coalesce(stock_subq.c.stock_total_qty, Decimal("0.000")),
                func.coalesce(stock_subq.c.stock_out_pass_qty, Decimal("0.000")),
                func.coalesce(stock_subq.c.stock_remaining_qty, Decimal("0.000")),
            )
            .outerjoin(units_subq, Product.item_code == units_subq.c.item_code)
            .outerjoin(stock_subq, Product.item_code == stock_subq.c.item_code)
        )

    def get_by_item_code(self, item_code: str) -> Product | None:
        stmt = select(Product).where(Product.item_code == item_code)
        return self.db.scalar(stmt)

    def get_by_id_with_quantities(
        self, product_id: int
    ) -> tuple[Product, ProductLiveQuantities] | None:
        stmt = self._select_with_quantities().where(Product.id == product_id)
        row = self.db.execute(stmt).one_or_none()
        return _row_to_product_with_quantities(row) if row is not None else None

    def get_by_item_code_with_quantities(
        self, item_code: str
    ) -> tuple[Product, ProductLiveQuantities] | None:
        stmt = self._select_with_quantities().where(Product.item_code == item_code)
        row = self.db.execute(stmt).one_or_none()
        return _row_to_product_with_quantities(row) if row is not None else None

    def get_live_quantities(self, item_code: str) -> ProductLiveQuantities:
        """Fetch live active asset_units and accessory_stock aggregations for a single item_code."""
        units_row = self.db.execute(
            select(
                func.count(AssetUnit.id),
                func.count(case((AssetUnit.status == AssetUnitStatus.AVAILABLE.value, 1))),
                func.count(case((AssetUnit.status == AssetUnitStatus.DELIVERED.value, 1))),
            ).where(AssetUnit.item_code == item_code, AssetUnit.is_active.is_(True))
        ).one()

        stock_row = self.db.execute(
            select(
                func.count(AccessoryStock.id),
                func.coalesce(func.sum(AccessoryStock.total_qty), Decimal("0.000")),
                func.coalesce(func.sum(AccessoryStock.out_pass_qty), Decimal("0.000")),
                func.coalesce(func.sum(AccessoryStock.remaining_qty), Decimal("0.000")),
            ).where(AccessoryStock.item_code == item_code, AccessoryStock.is_active.is_(True))
        ).one()

        return ProductLiveQuantities(
            active_units_count=int(units_row[0] or 0),
            available_units_count=int(units_row[1] or 0),
            delivered_units_count=int(units_row[2] or 0),
            stock_rows_count=int(stock_row[0] or 0),
            stock_total_qty=Decimal(stock_row[1]).quantize(QUANTIZE_3DP),
            stock_out_pass_qty=Decimal(stock_row[2]).quantize(QUANTIZE_3DP),
            stock_remaining_qty=Decimal(stock_row[3]).quantize(QUANTIZE_3DP),
        )

    def list_products_with_quantities(
        self,
        *,
        product_type: str | None = None,
        is_serialized: bool | None = None,
        category: str | None = None,
        sub_category: str | None = None,
        is_active: bool | None = None,
        search: str | None = None,
        offset: int = 0,
        limit: int = 25,
    ) -> tuple[list[tuple[Product, ProductLiveQuantities]], int]:
        """Paginated products query joined with grouped live quantities (zero N+1)."""
        count_base = select(Product.id)
        data_stmt = self._select_with_quantities()

        filters = []
        if product_type is not None:
            filters.append(Product.product_type == product_type)
        if is_serialized is not None:
            filters.append(Product.is_serialized.is_(is_serialized))
        if category is not None:
            filters.append(Product.category == category)
        if sub_category is not None:
            filters.append(Product.sub_category == sub_category)
        if is_active is not None:
            filters.append(Product.is_active.is_(is_active))
        if search:
            pattern = f"%{search.strip()}%"
            filters.append(
                or_(
                    Product.item_code.ilike(pattern),
                    Product.description.ilike(pattern),
                )
            )

        if filters:
            count_base = count_base.where(*filters)
            data_stmt = data_stmt.where(*filters)

        total = self.count_query(count_base)
        rows = self.db.execute(
            data_stmt.order_by(Product.id.asc()).offset(offset).limit(limit)
        ).all()
        return [_row_to_product_with_quantities(row) for row in rows], total

    def get_summary(self) -> dict[str, object]:
        """Return operational summary metrics scoped to active products, plus archived count."""
        active_count = int(
            self.db.scalar(
                select(func.count()).select_from(Product).where(Product.is_active.is_(True))
            )
            or 0
        )
        inactive_count = int(
            self.db.scalar(
                select(func.count()).select_from(Product).where(Product.is_active.is_(False))
            )
            or 0
        )
        serialized_count = int(
            self.db.scalar(
                select(func.count())
                .select_from(Product)
                .where(Product.is_active.is_(True), Product.is_serialized.is_(True))
            )
            or 0
        )
        type_rows = self.db.execute(
            select(Product.product_type, func.count())
            .where(Product.is_active.is_(True))
            .group_by(Product.product_type)
            .order_by(Product.product_type.asc())
        ).all()
        categories = list(
            self.db.scalars(
                select(Product.category)
                .where(Product.is_active.is_(True), Product.category.is_not(None))
                .distinct()
                .order_by(Product.category.asc())
            ).all()
        )
        return {
            "total": active_count,
            "active_count": active_count,
            "inactive_count": inactive_count,
            "serialized_count": serialized_count,
            "non_serialized_count": active_count - serialized_count,
            "by_product_type": {str(k): int(v) for k, v in type_rows},
            "categories": [str(c) for c in categories],
        }
