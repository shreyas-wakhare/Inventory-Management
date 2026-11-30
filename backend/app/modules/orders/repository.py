"""SQLAlchemy 2.0 repositories for Delivery Orders (DO) and Collection Orders (CO)."""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import re
from typing import Any

from sqlalchemy import Select, and_, case, func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.modules.accessory_stock.models import AccessoryStock
from app.modules.asset_units.models import AssetUnit
from app.modules.orders.models import (
    CollectionOrder,
    CollectionOrderItem,
    DeliveryOrder,
    DeliveryOrderItem,
)
from app.modules.products.models import Product
from app.shared.enums import (
    CollectionSourceType,
    DeliveryDestinationType,
    OrderLineType,
)

QUANTIZE_3DP = Decimal("0.001")
_DO_NUM_RE = re.compile(r"^DO-(\d+)$", re.IGNORECASE)
_CO_NUM_RE = re.compile(r"^CO-(\d+)$", re.IGNORECASE)


@dataclass(frozen=True)
class OrderHeaderMetrics:
    """Grouped line-item metrics attached to a DO or CO header row."""

    items_count: int = 0
    asset_lines_count: int = 0
    accessory_lines_count: int = 0
    total_qty: Decimal = Decimal("0.000")


class OrdersRepository:
    """Data-access layer for Delivery Orders, Collection Orders, and locked inventory targets."""

    def __init__(self, db: Session) -> None:
        self.db = db

    # ------------------------------------------------------------------
    # Shared Catalog & Row-Locking Helpers
    # ------------------------------------------------------------------

    def get_product_by_code(self, item_code: str) -> Product | None:
        return self.db.scalar(select(Product).where(Product.item_code == item_code))

    def get_project_name_by_code(self, project_code: str) -> str | None:
        return self.db.scalar(
            select(DeliveryOrder.project_name)
            .where(
                DeliveryOrder.project_code == project_code,
                DeliveryOrder.project_name.is_not(None),
            )
            .order_by(DeliveryOrder.created_at.desc(), DeliveryOrder.id.desc())
            .limit(1)
        )

    def get_asset_unit_for_update(self, asset_unit_id: int) -> AssetUnit | None:
        return self.db.scalar(
            select(AssetUnit)
            .where(AssetUnit.id == asset_unit_id)
            .with_for_update()
        )

    def get_asset_unit_by_serial(self, serial_number: str) -> AssetUnit | None:
        return self.db.scalar(
            select(AssetUnit).where(AssetUnit.serial_number == serial_number)
        )

    def get_accessory_stock_for_update(
        self, accessory_stock_id: int
    ) -> AccessoryStock | None:
        return self.db.scalar(
            select(AccessoryStock)
            .where(AccessoryStock.id == accessory_stock_id)
            .with_for_update()
        )

    def get_active_accessory_stock_by_code_and_ref_for_update(
        self,
        *,
        item_code: str,
        collection_ref: str | None,
    ) -> AccessoryStock | None:
        stmt = (
            select(AccessoryStock)
            .where(
                AccessoryStock.item_code == item_code,
                AccessoryStock.is_active.is_(True),
                AccessoryStock.collection_ref.is_not_distinct_from(collection_ref),
            )
            .order_by(AccessoryStock.id.asc())
            .limit(1)
            .with_for_update()
        )
        return self.db.scalar(stmt)

    def get_delivery_order_item_for_update(
        self, delivery_order_item_id: int
    ) -> DeliveryOrderItem | None:
        return self.db.scalar(
            select(DeliveryOrderItem)
            .where(DeliveryOrderItem.id == delivery_order_item_id)
            .with_for_update()
        )

    def get_latest_unreturned_do_asset_item_for_update(
        self,
        *,
        asset_unit_id: int,
        project_code: str,
    ) -> DeliveryOrderItem | None:
        stmt = (
            select(DeliveryOrderItem)
            .join(DeliveryOrder, DeliveryOrderItem.delivery_order_id == DeliveryOrder.id)
            .where(
                DeliveryOrderItem.line_type == OrderLineType.ASSET.value,
                DeliveryOrderItem.asset_unit_id == asset_unit_id,
                DeliveryOrderItem.is_returned.is_(False),
                DeliveryOrder.project_code == project_code,
            )
            .order_by(DeliveryOrderItem.created_at.desc(), DeliveryOrderItem.id.desc())
            .limit(1)
            .with_for_update(of=DeliveryOrderItem)
        )
        return self.db.scalar(stmt)

    # ------------------------------------------------------------------
    # Delivery Orders (DO) Queries
    # ------------------------------------------------------------------

    def get_do_by_number(self, do_number: str) -> DeliveryOrder | None:
        return self.db.scalar(
            select(DeliveryOrder).where(DeliveryOrder.do_number == do_number)
        )

    def generate_next_do_number(self) -> str:
        existing_refs = self.db.scalars(select(DeliveryOrder.do_number)).all()
        max_num = 0
        for ref in existing_refs:
            m = _DO_NUM_RE.match(ref)
            if m:
                max_num = max(max_num, int(m.group(1)))
        return f"DO-{max_num + 1:03d}"

    def _build_do_metrics_subquery(self) -> Any:
        return (
            select(
                DeliveryOrderItem.delivery_order_id.label("delivery_order_id"),
                func.count(DeliveryOrderItem.id).label("items_count"),
                func.count(
                    case(
                        (DeliveryOrderItem.line_type == OrderLineType.ASSET.value, 1),
                    )
                ).label("asset_lines_count"),
                func.count(
                    case(
                        (DeliveryOrderItem.line_type == OrderLineType.ACCESSORY.value, 1),
                    )
                ).label("accessory_lines_count"),
                func.coalesce(
                    func.sum(DeliveryOrderItem.qty),
                    Decimal("0.000"),
                ).label("total_qty"),
            )
            .group_by(DeliveryOrderItem.delivery_order_id)
            .subquery("do_item_metrics")
        )

    def _select_do_with_metrics(self) -> Select[Any]:
        metrics_subq = self._build_do_metrics_subquery()
        return (
            select(
                DeliveryOrder,
                func.coalesce(metrics_subq.c.items_count, 0),
                func.coalesce(metrics_subq.c.asset_lines_count, 0),
                func.coalesce(metrics_subq.c.accessory_lines_count, 0),
                func.coalesce(metrics_subq.c.total_qty, Decimal("0.000")),
            )
            .outerjoin(
                metrics_subq,
                DeliveryOrder.id == metrics_subq.c.delivery_order_id,
            )
        )

    @staticmethod
    def _row_to_header_with_metrics(row: Any) -> tuple[Any, OrderHeaderMetrics]:
        order = row[0]
        metrics = OrderHeaderMetrics(
            items_count=int(row[1] or 0),
            asset_lines_count=int(row[2] or 0),
            accessory_lines_count=int(row[3] or 0),
            total_qty=Decimal(
                row[4] if row[4] is not None else Decimal("0.000")
            ).quantize(QUANTIZE_3DP),
        )
        return order, metrics

    def list_delivery_orders(
        self,
        *,
        search: str | None = None,
        destination_type: str | None = None,
        project_code: str | None = None,
        supplier_name: str | None = None,
        offset: int = 0,
        limit: int = 25,
    ) -> tuple[list[tuple[DeliveryOrder, OrderHeaderMetrics]], int]:
        count_base = select(DeliveryOrder.id)
        data_stmt = self._select_do_with_metrics()

        filters = []
        if destination_type is not None:
            filters.append(DeliveryOrder.destination_type == destination_type)
        if project_code:
            filters.append(DeliveryOrder.project_code == project_code.strip())
        if supplier_name:
            filters.append(DeliveryOrder.supplier_name.ilike(f"%{supplier_name.strip()}%"))
        if search:
            pattern = f"%{search.strip()}%"
            filters.append(
                or_(
                    DeliveryOrder.do_number.ilike(pattern),
                    DeliveryOrder.project_code.ilike(pattern),
                    DeliveryOrder.project_name.ilike(pattern),
                    DeliveryOrder.supplier_name.ilike(pattern),
                    DeliveryOrder.remarks.ilike(pattern),
                )
            )

        if filters:
            count_base = count_base.where(*filters)
            data_stmt = data_stmt.where(*filters)

        total = int(
            self.db.scalar(select(func.count()).select_from(count_base.subquery())) or 0
        )
        rows = self.db.execute(
            data_stmt.order_by(
                DeliveryOrder.delivery_date.desc().nullslast(),
                DeliveryOrder.created_at.desc(),
                DeliveryOrder.id.desc(),
            )
            .offset(offset)
            .limit(limit)
        ).all()

        return [self._row_to_header_with_metrics(r) for r in rows], total

    def get_delivery_order_detail(self, do_id: int) -> DeliveryOrder | None:
        stmt = (
            select(DeliveryOrder)
            .options(
                selectinload(DeliveryOrder.items).joinedload(DeliveryOrderItem.product),
                selectinload(DeliveryOrder.items).joinedload(DeliveryOrderItem.asset_unit),
                selectinload(DeliveryOrder.items).joinedload(
                    DeliveryOrderItem.accessory_stock
                ),
            )
            .where(DeliveryOrder.id == do_id)
        )
        return self.db.scalar(stmt)

    def get_delivery_orders_summary(self) -> dict[str, Any]:
        header_row = self.db.execute(
            select(
                func.count(DeliveryOrder.id),
                func.count(
                    case(
                        (
                            DeliveryOrder.destination_type
                            == DeliveryDestinationType.TO_PROJECT.value,
                            1,
                        )
                    )
                ),
                func.count(
                    case(
                        (
                            DeliveryOrder.destination_type
                            == DeliveryDestinationType.TO_SUPPLIER.value,
                            1,
                        )
                    )
                ),
            )
        ).one()

        item_row = self.db.execute(
            select(
                func.count(DeliveryOrderItem.id),
                func.count(
                    case(
                        (
                            and_(
                                DeliveryOrderItem.line_type == OrderLineType.ASSET.value,
                                DeliveryOrderItem.is_returned.is_(False),
                            ),
                            1,
                        )
                    )
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                DeliveryOrderItem.line_type
                                == OrderLineType.ACCESSORY.value,
                                DeliveryOrderItem.qty,
                            ),
                            else_=Decimal("0.000"),
                        )
                    ),
                    Decimal("0.000"),
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                DeliveryOrderItem.line_type
                                == OrderLineType.ACCESSORY.value,
                                DeliveryOrderItem.returned_qty,
                            ),
                            else_=Decimal("0.000"),
                        )
                    ),
                    Decimal("0.000"),
                ),
            )
        ).one()

        return {
            "total_dos": int(header_row[0] or 0),
            "to_project_count": int(header_row[1] or 0),
            "to_supplier_count": int(header_row[2] or 0),
            "total_line_items": int(item_row[0] or 0),
            "active_asset_lines": int(item_row[1] or 0),
            "total_delivered_accessory_qty": Decimal(
                item_row[2] if item_row[2] is not None else Decimal("0.000")
            ).quantize(QUANTIZE_3DP),
            "returned_accessory_qty": Decimal(
                item_row[3] if item_row[3] is not None else Decimal("0.000")
            ).quantize(QUANTIZE_3DP),
        }

    # ------------------------------------------------------------------
    # Collection Orders (CO) Queries
    # ------------------------------------------------------------------

    def get_co_by_number(self, co_number: str) -> CollectionOrder | None:
        return self.db.scalar(
            select(CollectionOrder).where(CollectionOrder.co_number == co_number)
        )

    def generate_next_co_number(self) -> str:
        existing_refs = self.db.scalars(select(CollectionOrder.co_number)).all()
        max_num = 0
        for ref in existing_refs:
            m = _CO_NUM_RE.match(ref)
            if m:
                max_num = max(max_num, int(m.group(1)))
        return f"CO-{max_num + 1:03d}"

    def _build_co_metrics_subquery(self) -> Any:
        return (
            select(
                CollectionOrderItem.collection_order_id.label("collection_order_id"),
                func.count(CollectionOrderItem.id).label("items_count"),
                func.count(
                    case(
                        (CollectionOrderItem.line_type == OrderLineType.ASSET.value, 1),
                    )
                ).label("asset_lines_count"),
                func.count(
                    case(
                        (
                            CollectionOrderItem.line_type
                            == OrderLineType.ACCESSORY.value,
                            1,
                        ),
                    )
                ).label("accessory_lines_count"),
                func.coalesce(
                    func.sum(CollectionOrderItem.qty),
                    Decimal("0.000"),
                ).label("total_qty"),
            )
            .group_by(CollectionOrderItem.collection_order_id)
            .subquery("co_item_metrics")
        )

    def _select_co_with_metrics(self) -> Select[Any]:
        metrics_subq = self._build_co_metrics_subquery()
        return (
            select(
                CollectionOrder,
                func.coalesce(metrics_subq.c.items_count, 0),
                func.coalesce(metrics_subq.c.asset_lines_count, 0),
                func.coalesce(metrics_subq.c.accessory_lines_count, 0),
                func.coalesce(metrics_subq.c.total_qty, Decimal("0.000")),
            )
            .outerjoin(
                metrics_subq,
                CollectionOrder.id == metrics_subq.c.collection_order_id,
            )
        )

    def list_collection_orders(
        self,
        *,
        search: str | None = None,
        source_type: str | None = None,
        project_code: str | None = None,
        supplier_name: str | None = None,
        offset: int = 0,
        limit: int = 25,
    ) -> tuple[list[tuple[CollectionOrder, OrderHeaderMetrics]], int]:
        count_base = select(CollectionOrder.id)
        data_stmt = self._select_co_with_metrics()

        filters = []
        if source_type is not None:
            filters.append(CollectionOrder.source_type == source_type)
        if project_code:
            filters.append(CollectionOrder.project_code == project_code.strip())
        if supplier_name:
            filters.append(
                CollectionOrder.supplier_name.ilike(f"%{supplier_name.strip()}%")
            )
        if search:
            pattern = f"%{search.strip()}%"
            filters.append(
                or_(
                    CollectionOrder.co_number.ilike(pattern),
                    CollectionOrder.project_code.ilike(pattern),
                    CollectionOrder.project_name.ilike(pattern),
                    CollectionOrder.supplier_name.ilike(pattern),
                    CollectionOrder.remarks.ilike(pattern),
                )
            )

        if filters:
            count_base = count_base.where(*filters)
            data_stmt = data_stmt.where(*filters)

        total = int(
            self.db.scalar(select(func.count()).select_from(count_base.subquery())) or 0
        )
        rows = self.db.execute(
            data_stmt.order_by(
                CollectionOrder.collection_date.desc().nullslast(),
                CollectionOrder.created_at.desc(),
                CollectionOrder.id.desc(),
            )
            .offset(offset)
            .limit(limit)
        ).all()

        return [self._row_to_header_with_metrics(r) for r in rows], total

    def get_collection_order_detail(self, co_id: int) -> CollectionOrder | None:
        stmt = (
            select(CollectionOrder)
            .options(
                selectinload(CollectionOrder.items).joinedload(
                    CollectionOrderItem.product
                ),
                selectinload(CollectionOrder.items).joinedload(
                    CollectionOrderItem.asset_unit
                ),
                selectinload(CollectionOrder.items).joinedload(
                    CollectionOrderItem.accessory_stock
                ),
            )
            .where(CollectionOrder.id == co_id)
        )
        return self.db.scalar(stmt)

    def get_collection_orders_summary(self) -> dict[str, Any]:
        header_row = self.db.execute(
            select(
                func.count(CollectionOrder.id),
                func.count(
                    case(
                        (
                            CollectionOrder.source_type
                            == CollectionSourceType.FROM_PROJECT.value,
                            1,
                        )
                    )
                ),
                func.count(
                    case(
                        (
                            CollectionOrder.source_type
                            == CollectionSourceType.FROM_SUPPLIER.value,
                            1,
                        )
                    )
                ),
            )
        ).one()

        item_row = self.db.execute(
            select(
                func.count(CollectionOrderItem.id),
                func.count(
                    case(
                        (CollectionOrderItem.line_type == OrderLineType.ASSET.value, 1),
                    )
                ),
                func.coalesce(
                    func.sum(
                        case(
                            (
                                CollectionOrderItem.line_type
                                == OrderLineType.ACCESSORY.value,
                                CollectionOrderItem.qty,
                            ),
                            else_=Decimal("0.000"),
                        )
                    ),
                    Decimal("0.000"),
                ),
            )
        ).one()

        return {
            "total_cos": int(header_row[0] or 0),
            "from_project_count": int(header_row[1] or 0),
            "from_supplier_count": int(header_row[2] or 0),
            "total_line_items": int(item_row[0] or 0),
            "collected_asset_lines": int(item_row[1] or 0),
            "total_collected_accessory_qty": Decimal(
                item_row[2] if item_row[2] is not None else Decimal("0.000")
            ).quantize(QUANTIZE_3DP),
        }
