"""Business logic layer for atomic Delivery Orders (/api/v1/do) and Collection Orders (/api/v1/co)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.exceptions import (
    ConflictError,
    DuplicateBusinessKeyError,
    NotFoundError,
    ValidationDomainError,
)
from app.modules.accessory_stock.models import AccessoryStock
from app.modules.asset_units.models import AssetUnit
from app.modules.orders.models import (
    CollectionOrder,
    CollectionOrderItem,
    DeliveryOrder,
    DeliveryOrderItem,
)
from app.modules.orders.repository import (
    QUANTIZE_3DP,
    OrderHeaderMetrics,
    OrdersRepository,
)
from app.modules.orders.schemas import (
    CollectionOrderCreate,
    CollectionOrderDetailResponse,
    CollectionOrderItemResponse,
    CollectionOrderResponse,
    CollectionOrderSummaryResponse,
    DeliveryOrderCreate,
    DeliveryOrderDetailResponse,
    DeliveryOrderItemResponse,
    DeliveryOrderResponse,
    DeliveryOrderSummaryResponse,
)
from app.shared.enums import (
    AccessoryStockStatus,
    AssetUnitStatus,
    CollectionSourceType,
    DeliveryDestinationType,
    OrderLineType,
    ProductType,
)


class OrdersService:
    """Transactional service orchestrating outbound Delivery Orders and inbound Collection Orders."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = OrdersRepository(db)

    # ------------------------------------------------------------------
    # Delivery Orders (DO) Read Endpoints
    # ------------------------------------------------------------------

    def list_delivery_orders(
        self,
        *,
        search: str | None = None,
        destination_type: DeliveryDestinationType | None = None,
        project_code: str | None = None,
        supplier_name: str | None = None,
        offset: int = 0,
        limit: int = 25,
    ) -> tuple[list[DeliveryOrderResponse], int]:
        rows, total = self.repo.list_delivery_orders(
            search=search,
            destination_type=(
                destination_type.value if destination_type is not None else None
            ),
            project_code=project_code,
            supplier_name=supplier_name,
            offset=offset,
            limit=limit,
        )
        return [self._to_do_response(order, metrics) for order, metrics in rows], total

    def get_delivery_orders_summary(self) -> DeliveryOrderSummaryResponse:
        return DeliveryOrderSummaryResponse.model_validate(
            self.repo.get_delivery_orders_summary()
        )

    def get_delivery_order_by_id(self, do_id: int) -> DeliveryOrderDetailResponse:
        order = self.repo.get_delivery_order_detail(do_id)
        if order is None:
            raise NotFoundError(f"Delivery Order with id={do_id} was not found.")
        return self._to_do_detail_response(order)

    # ------------------------------------------------------------------
    # Delivery Orders (DO) Atomic Creation
    # ------------------------------------------------------------------

    def create_delivery_order(
        self, payload: DeliveryOrderCreate
    ) -> DeliveryOrderDetailResponse:
        """Atomically dispatch a mixed cart of Assets and Accessories via a Delivery Order."""
        try:
            if payload.do_number is not None:
                if self.repo.get_do_by_number(payload.do_number) is not None:
                    raise DuplicateBusinessKeyError(
                        f"Delivery Order with do_number='{payload.do_number}' already exists.",
                        details={"do_number": payload.do_number},
                    )
                do_number = payload.do_number
            else:
                do_number = self.repo.generate_next_do_number()

            project_name = payload.project_name
            if (
                payload.destination_type == DeliveryDestinationType.TO_PROJECT
                and not project_name
                and payload.project_code
            ):
                project_name = self.repo.get_project_name_by_code(payload.project_code)

            destination_ref = (
                payload.project_code
                if payload.destination_type == DeliveryDestinationType.TO_PROJECT
                else payload.supplier_name
            )
            assert destination_ref is not None

            delivery_order = DeliveryOrder(
                do_number=do_number,
                destination_type=payload.destination_type.value,
                project_code=(
                    payload.project_code
                    if payload.destination_type == DeliveryDestinationType.TO_PROJECT
                    else None
                ),
                project_name=(
                    project_name
                    if payload.destination_type == DeliveryDestinationType.TO_PROJECT
                    else None
                ),
                supplier_name=(
                    payload.supplier_name
                    if payload.destination_type == DeliveryDestinationType.TO_SUPPLIER
                    else None
                ),
                delivery_date=payload.delivery_date or date.today(),
                remarks=payload.remarks,
                created_by=payload.created_by,
            )
            self.db.add(delivery_order)
            self.db.flush()

            for idx, line in enumerate(payload.items):
                if line.line_type == OrderLineType.ASSET:
                    assert line.asset_unit_id is not None
                    unit = self.repo.get_asset_unit_for_update(line.asset_unit_id)
                    if unit is None:
                        raise NotFoundError(
                            f"Asset unit with id={line.asset_unit_id} was not found.",
                            details={"line_index": idx, "asset_unit_id": line.asset_unit_id},
                        )
                    if not unit.is_active:
                        raise ConflictError(
                            f"Asset unit '{unit.serial_number}' (id={unit.id}) is inactive "
                            "and cannot be delivered.",
                            error_code="UNIT_INACTIVE",
                            details={"line_index": idx, "serial_number": unit.serial_number},
                        )
                    if unit.item_code != line.item_code:
                        raise ValidationDomainError(
                            f"Asset unit '{unit.serial_number}' belongs to item_code "
                            f"'{unit.item_code}', not '{line.item_code}'.",
                            details={
                                "line_index": idx,
                                "expected_item_code": unit.item_code,
                                "supplied_item_code": line.item_code,
                            },
                        )
                    if unit.status != AssetUnitStatus.AVAILABLE.value:
                        raise ConflictError(
                            f"Asset unit '{unit.serial_number}' is currently '{unit.status}' "
                            "and not AVAILABLE for delivery.",
                            error_code="UNIT_NOT_AVAILABLE",
                            details={
                                "line_index": idx,
                                "asset_unit_id": unit.id,
                                "serial_number": unit.serial_number,
                                "current_status": unit.status,
                            },
                        )

                    unit.status = AssetUnitStatus.DELIVERED.value
                    unit.current_collection_ref = destination_ref[:30]

                    self.db.add(
                        DeliveryOrderItem(
                            delivery_order_id=delivery_order.id,
                            item_code=unit.item_code,
                            line_type=OrderLineType.ASSET.value,
                            asset_unit_id=unit.id,
                            accessory_stock_id=None,
                            qty=Decimal("1.000"),
                            returned_qty=Decimal("0.000"),
                            is_returned=False,
                        )
                    )
                else:
                    assert line.accessory_stock_id is not None and line.qty is not None
                    stock = self.repo.get_accessory_stock_for_update(
                        line.accessory_stock_id
                    )
                    if stock is None:
                        raise NotFoundError(
                            f"Accessory stock row with id={line.accessory_stock_id} was not found.",
                            details={
                                "line_index": idx,
                                "accessory_stock_id": line.accessory_stock_id,
                            },
                        )
                    if not stock.is_active:
                        raise ConflictError(
                            f"Accessory stock row id={stock.id} ({stock.item_code}) is inactive "
                            "and cannot be delivered.",
                            error_code="STOCK_INACTIVE",
                            details={
                                "line_index": idx,
                                "accessory_stock_id": stock.id,
                                "item_code": stock.item_code,
                            },
                        )
                    if stock.item_code != line.item_code:
                        raise ValidationDomainError(
                            f"Accessory stock row id={stock.id} belongs to item_code "
                            f"'{stock.item_code}', not '{line.item_code}'.",
                            details={
                                "line_index": idx,
                                "expected_item_code": stock.item_code,
                                "supplied_item_code": line.item_code,
                            },
                        )

                    qty = Decimal(line.qty).quantize(QUANTIZE_3DP)
                    total_qty = Decimal(stock.total_qty).quantize(QUANTIZE_3DP)
                    out_pass_qty = Decimal(stock.out_pass_qty).quantize(QUANTIZE_3DP)
                    remaining_qty = Decimal(stock.remaining_qty).quantize(QUANTIZE_3DP)
                    available_qty = (total_qty - out_pass_qty).quantize(QUANTIZE_3DP)

                    if qty > remaining_qty or qty > available_qty:
                        raise ConflictError(
                            f"Insufficient stock for '{stock.item_code}' (stock id={stock.id}): "
                            f"requested {qty}, available {min(remaining_qty, available_qty)}.",
                            error_code="INSUFFICIENT_STOCK",
                            details={
                                "line_index": idx,
                                "accessory_stock_id": stock.id,
                                "item_code": stock.item_code,
                                "requested_qty": str(qty),
                                "remaining_qty": str(remaining_qty),
                                "available_qty": str(available_qty),
                            },
                        )

                    new_out_pass = (out_pass_qty + qty).quantize(QUANTIZE_3DP)
                    new_remaining = (total_qty - new_out_pass).quantize(QUANTIZE_3DP)
                    stock.out_pass_qty = new_out_pass
                    stock.remaining_qty = new_remaining
                    if (
                        new_remaining == Decimal("0.000")
                        and stock.status == AccessoryStockStatus.OPEN.value
                    ):
                        stock.status = AccessoryStockStatus.CLOSED.value

                    self.db.add(
                        DeliveryOrderItem(
                            delivery_order_id=delivery_order.id,
                            item_code=stock.item_code,
                            line_type=OrderLineType.ACCESSORY.value,
                            asset_unit_id=None,
                            accessory_stock_id=stock.id,
                            qty=qty,
                            returned_qty=Decimal("0.000"),
                            is_returned=False,
                        )
                    )

            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        created = self.repo.get_delivery_order_detail(delivery_order.id)
        assert created is not None
        return self._to_do_detail_response(created)

    # ------------------------------------------------------------------
    # Collection Orders (CO) Read Endpoints
    # ------------------------------------------------------------------

    def list_collection_orders(
        self,
        *,
        search: str | None = None,
        source_type: CollectionSourceType | None = None,
        project_code: str | None = None,
        supplier_name: str | None = None,
        offset: int = 0,
        limit: int = 25,
    ) -> tuple[list[CollectionOrderResponse], int]:
        rows, total = self.repo.list_collection_orders(
            search=search,
            source_type=source_type.value if source_type is not None else None,
            project_code=project_code,
            supplier_name=supplier_name,
            offset=offset,
            limit=limit,
        )
        return [self._to_co_response(order, metrics) for order, metrics in rows], total

    def get_collection_orders_summary(self) -> CollectionOrderSummaryResponse:
        return CollectionOrderSummaryResponse.model_validate(
            self.repo.get_collection_orders_summary()
        )

    def get_collection_order_by_id(self, co_id: int) -> CollectionOrderDetailResponse:
        order = self.repo.get_collection_order_detail(co_id)
        if order is None:
            raise NotFoundError(f"Collection Order with id={co_id} was not found.")
        return self._to_co_detail_response(order)

    # ------------------------------------------------------------------
    # Collection Orders (CO) Atomic Creation
    # ------------------------------------------------------------------

    def create_collection_order(
        self, payload: CollectionOrderCreate
    ) -> CollectionOrderDetailResponse:
        """Atomically record an inbound Collection Order (`FROM_PROJECT` or `FROM_SUPPLIER`)."""
        try:
            if payload.co_number is not None:
                if self.repo.get_co_by_number(payload.co_number) is not None:
                    raise DuplicateBusinessKeyError(
                        f"Collection Order with co_number='{payload.co_number}' already exists.",
                        details={"co_number": payload.co_number},
                    )
                co_number = payload.co_number
            else:
                co_number = self.repo.generate_next_co_number()

            project_name = payload.project_name
            if (
                payload.source_type == CollectionSourceType.FROM_PROJECT
                and not project_name
                and payload.project_code
            ):
                project_name = self.repo.get_project_name_by_code(payload.project_code)

            collection_order = CollectionOrder(
                co_number=co_number,
                source_type=payload.source_type.value,
                project_code=(
                    payload.project_code
                    if payload.source_type == CollectionSourceType.FROM_PROJECT
                    else None
                ),
                project_name=(
                    project_name
                    if payload.source_type == CollectionSourceType.FROM_PROJECT
                    else None
                ),
                supplier_name=(
                    payload.supplier_name
                    if payload.source_type == CollectionSourceType.FROM_SUPPLIER
                    else None
                ),
                collection_date=payload.collection_date or date.today(),
                remarks=payload.remarks,
                created_by=payload.created_by,
            )
            self.db.add(collection_order)
            self.db.flush()

            if payload.source_type == CollectionSourceType.FROM_PROJECT:
                self._process_co_from_project_items(
                    collection_order=collection_order,
                    payload=payload,
                )
            else:
                self._process_co_from_supplier_items(
                    collection_order=collection_order,
                    payload=payload,
                )

            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        created = self.repo.get_collection_order_detail(collection_order.id)
        assert created is not None
        return self._to_co_detail_response(created)

    def _process_co_from_project_items(
        self,
        *,
        collection_order: CollectionOrder,
        payload: CollectionOrderCreate,
    ) -> None:
        assert payload.project_code is not None
        for idx, line in enumerate(payload.items):
            if line.line_type == OrderLineType.ASSET:
                assert line.asset_unit_id is not None
                unit = self.repo.get_asset_unit_for_update(line.asset_unit_id)
                if unit is None:
                    raise NotFoundError(
                        f"Asset unit with id={line.asset_unit_id} was not found.",
                        details={"line_index": idx, "asset_unit_id": line.asset_unit_id},
                    )
                if not unit.is_active:
                    raise ConflictError(
                        f"Asset unit '{unit.serial_number}' (id={unit.id}) is inactive "
                        "and cannot be returned.",
                        error_code="UNIT_INACTIVE",
                        details={"line_index": idx, "serial_number": unit.serial_number},
                    )
                if unit.item_code != line.item_code:
                    raise ValidationDomainError(
                        f"Asset unit '{unit.serial_number}' belongs to item_code "
                        f"'{unit.item_code}', not '{line.item_code}'.",
                        details={
                            "line_index": idx,
                            "expected_item_code": unit.item_code,
                            "supplied_item_code": line.item_code,
                        },
                    )
                if unit.status != AssetUnitStatus.DELIVERED.value:
                    raise ConflictError(
                        f"Asset unit '{unit.serial_number}' is currently '{unit.status}' "
                        "and not DELIVERED, so it cannot be returned from project.",
                        error_code="UNIT_NOT_DELIVERED",
                        details={
                            "line_index": idx,
                            "asset_unit_id": unit.id,
                            "serial_number": unit.serial_number,
                            "current_status": unit.status,
                        },
                    )

                linked_do_item_id: int | None = None
                if line.delivery_order_item_id is not None:
                    do_item = self.repo.get_delivery_order_item_for_update(
                        line.delivery_order_item_id
                    )
                    if do_item is None:
                        raise NotFoundError(
                            f"Delivery Order item with id={line.delivery_order_item_id} was not found.",
                            details={
                                "line_index": idx,
                                "delivery_order_item_id": line.delivery_order_item_id,
                            },
                        )
                    if (
                        do_item.line_type != OrderLineType.ASSET.value
                        or do_item.asset_unit_id != unit.id
                        or do_item.item_code != unit.item_code
                    ):
                        raise ValidationDomainError(
                            f"Delivery Order item id={do_item.id} does not match "
                            f"ASSET unit id={unit.id} ({unit.item_code}).",
                            details={
                                "line_index": idx,
                                "delivery_order_item_id": do_item.id,
                                "asset_unit_id": unit.id,
                            },
                        )
                    if do_item.is_returned:
                        raise ConflictError(
                            f"Delivery Order item id={do_item.id} is already marked returned.",
                            error_code="ALREADY_RETURNED",
                            details={
                                "line_index": idx,
                                "delivery_order_item_id": do_item.id,
                            },
                        )
                    do_item.returned_qty = Decimal("1.000")
                    do_item.is_returned = True
                    linked_do_item_id = do_item.id
                else:
                    matched_do_item = (
                        self.repo.get_latest_unreturned_do_asset_item_for_update(
                            asset_unit_id=unit.id,
                            project_code=payload.project_code,
                        )
                    )
                    if matched_do_item is not None:
                        matched_do_item.returned_qty = Decimal("1.000")
                        matched_do_item.is_returned = True
                        linked_do_item_id = matched_do_item.id

                unit.status = AssetUnitStatus.AVAILABLE.value
                unit.current_collection_ref = None

                self.db.add(
                    CollectionOrderItem(
                        collection_order_id=collection_order.id,
                        item_code=unit.item_code,
                        line_type=OrderLineType.ASSET.value,
                        asset_unit_id=unit.id,
                        accessory_stock_id=None,
                        delivery_order_item_id=linked_do_item_id,
                        qty=Decimal("1.000"),
                    )
                )
            else:
                assert line.accessory_stock_id is not None and line.qty is not None
                stock = self.repo.get_accessory_stock_for_update(line.accessory_stock_id)
                if stock is None:
                    raise NotFoundError(
                        f"Accessory stock row with id={line.accessory_stock_id} was not found.",
                        details={
                            "line_index": idx,
                            "accessory_stock_id": line.accessory_stock_id,
                        },
                    )
                if not stock.is_active:
                    raise ConflictError(
                        f"Accessory stock row id={stock.id} ({stock.item_code}) is inactive "
                        "and cannot accept returns.",
                        error_code="STOCK_INACTIVE",
                        details={
                            "line_index": idx,
                            "accessory_stock_id": stock.id,
                            "item_code": stock.item_code,
                        },
                    )
                if stock.item_code != line.item_code:
                    raise ValidationDomainError(
                        f"Accessory stock row id={stock.id} belongs to item_code "
                        f"'{stock.item_code}', not '{line.item_code}'.",
                        details={
                            "line_index": idx,
                            "expected_item_code": stock.item_code,
                            "supplied_item_code": line.item_code,
                        },
                    )

                qty = Decimal(line.qty).quantize(QUANTIZE_3DP)
                total_qty = Decimal(stock.total_qty).quantize(QUANTIZE_3DP)
                out_pass_qty = Decimal(stock.out_pass_qty).quantize(QUANTIZE_3DP)

                if qty > out_pass_qty:
                    raise ConflictError(
                        f"Return quantity {qty} exceeds current out_pass_qty ({out_pass_qty}) "
                        f"for '{stock.item_code}' (stock id={stock.id}).",
                        error_code="INVALID_RETURN_QTY",
                        details={
                            "line_index": idx,
                            "accessory_stock_id": stock.id,
                            "item_code": stock.item_code,
                            "requested_return_qty": str(qty),
                            "out_pass_qty": str(out_pass_qty),
                        },
                    )

                linked_do_item_id = None
                if line.delivery_order_item_id is not None:
                    do_item = self.repo.get_delivery_order_item_for_update(
                        line.delivery_order_item_id
                    )
                    if do_item is None:
                        raise NotFoundError(
                            f"Delivery Order item with id={line.delivery_order_item_id} was not found.",
                            details={
                                "line_index": idx,
                                "delivery_order_item_id": line.delivery_order_item_id,
                            },
                        )
                    if (
                        do_item.line_type != OrderLineType.ACCESSORY.value
                        or do_item.item_code != line.item_code
                        or do_item.accessory_stock_id != stock.id
                    ):
                        raise ValidationDomainError(
                            f"Delivery Order item id={do_item.id} does not match "
                            f"ACCESSORY stock id={stock.id} ({stock.item_code}).",
                            details={
                                "line_index": idx,
                                "delivery_order_item_id": do_item.id,
                                "accessory_stock_id": stock.id,
                            },
                        )
                    do_qty = Decimal(do_item.qty).quantize(QUANTIZE_3DP)
                    do_returned = Decimal(do_item.returned_qty).quantize(QUANTIZE_3DP)
                    new_do_returned = (do_returned + qty).quantize(QUANTIZE_3DP)
                    if do_item.is_returned or new_do_returned > do_qty:
                        raise ConflictError(
                            f"Return quantity {qty} exceeds remaining returnable quantity "
                            f"({(do_qty - do_returned).quantize(QUANTIZE_3DP)}) on Delivery Order item id={do_item.id}.",
                            error_code="RETURN_EXCEEDS_DELIVERED_QTY",
                            details={
                                "line_index": idx,
                                "delivery_order_item_id": do_item.id,
                                "delivered_qty": str(do_qty),
                                "already_returned_qty": str(do_returned),
                                "requested_return_qty": str(qty),
                            },
                        )
                    do_item.returned_qty = new_do_returned
                    do_item.is_returned = new_do_returned == do_qty
                    linked_do_item_id = do_item.id

                new_out_pass = (out_pass_qty - qty).quantize(QUANTIZE_3DP)
                new_remaining = (total_qty - new_out_pass).quantize(QUANTIZE_3DP)
                stock.out_pass_qty = new_out_pass
                stock.remaining_qty = new_remaining
                if (
                    new_remaining > Decimal("0.000")
                    and stock.status == AccessoryStockStatus.CLOSED.value
                ):
                    stock.status = AccessoryStockStatus.OPEN.value

                self.db.add(
                    CollectionOrderItem(
                        collection_order_id=collection_order.id,
                        item_code=stock.item_code,
                        line_type=OrderLineType.ACCESSORY.value,
                        asset_unit_id=None,
                        accessory_stock_id=stock.id,
                        delivery_order_item_id=linked_do_item_id,
                        qty=qty,
                    )
                )

    def _process_co_from_supplier_items(
        self,
        *,
        collection_order: CollectionOrder,
        payload: CollectionOrderCreate,
    ) -> None:
        for idx, line in enumerate(payload.items):
            product = self.repo.get_product_by_code(line.item_code)
            if product is None:
                raise NotFoundError(
                    f"Product with item_code='{line.item_code}' was not found.",
                    details={"line_index": idx, "item_code": line.item_code},
                )
            if not product.is_active:
                raise ConflictError(
                    f"Product '{product.item_code}' is inactive and cannot receive supplier stock.",
                    error_code="PRODUCT_INACTIVE",
                    details={"line_index": idx, "item_code": product.item_code},
                )

            if line.line_type == OrderLineType.ASSET:
                if (
                    product.product_type != ProductType.ASSET.value
                    or not product.is_serialized
                ):
                    raise ValidationDomainError(
                        f"Product '{product.item_code}' is '{product.product_type}', "
                        "not a serialized Asset product.",
                        details={
                            "line_index": idx,
                            "item_code": product.item_code,
                            "product_type": product.product_type,
                        },
                    )
                assert line.serial_number is not None
                if self.repo.get_asset_unit_by_serial(line.serial_number) is not None:
                    raise DuplicateBusinessKeyError(
                        f"Asset unit with serial_number='{line.serial_number}' already exists.",
                        details={
                            "line_index": idx,
                            "serial_number": line.serial_number,
                        },
                    )

                new_unit = AssetUnit(
                    item_code=product.item_code,
                    serial_number=line.serial_number,
                    unit_label=line.unit_label,
                    status=AssetUnitStatus.AVAILABLE.value,
                    current_collection_ref=None,
                    is_active=True,
                )
                self.db.add(new_unit)
                self.db.flush()

                self.db.add(
                    CollectionOrderItem(
                        collection_order_id=collection_order.id,
                        item_code=product.item_code,
                        line_type=OrderLineType.ASSET.value,
                        asset_unit_id=new_unit.id,
                        accessory_stock_id=None,
                        delivery_order_item_id=None,
                        qty=Decimal("1.000"),
                    )
                )
            else:
                if (
                    product.product_type != ProductType.ACCESSORIES.value
                    or product.is_serialized
                ):
                    raise ValidationDomainError(
                        f"Product '{product.item_code}' is '{product.product_type}', "
                        "not an Accessories product.",
                        details={
                            "line_index": idx,
                            "item_code": product.item_code,
                            "product_type": product.product_type,
                        },
                    )

                assert line.qty is not None
                qty = Decimal(line.qty).quantize(QUANTIZE_3DP)

                if line.accessory_stock_id is not None:
                    stock = self.repo.get_accessory_stock_for_update(
                        line.accessory_stock_id
                    )
                    if stock is None:
                        raise NotFoundError(
                            f"Accessory stock row with id={line.accessory_stock_id} was not found.",
                            details={
                                "line_index": idx,
                                "accessory_stock_id": line.accessory_stock_id,
                            },
                        )
                    if not stock.is_active:
                        raise ConflictError(
                            f"Accessory stock row id={stock.id} ({stock.item_code}) is inactive.",
                            error_code="STOCK_INACTIVE",
                            details={
                                "line_index": idx,
                                "accessory_stock_id": stock.id,
                                "item_code": stock.item_code,
                            },
                        )
                    if stock.item_code != product.item_code:
                        raise ValidationDomainError(
                            f"Accessory stock row id={stock.id} belongs to item_code "
                            f"'{stock.item_code}', not '{product.item_code}'.",
                            details={
                                "line_index": idx,
                                "expected_item_code": stock.item_code,
                                "supplied_item_code": product.item_code,
                            },
                        )
                else:
                    target_ref = (line.collection_ref or collection_order.co_number)[:30]
                    stock = self.repo.get_active_accessory_stock_by_code_and_ref_for_update(
                        item_code=product.item_code,
                        collection_ref=target_ref,
                    )
                    if stock is None:
                        stock = AccessoryStock(
                            item_code=product.item_code,
                            collection_ref=target_ref,
                            total_qty=Decimal("0.000"),
                            out_pass_qty=Decimal("0.000"),
                            remaining_qty=Decimal("0.000"),
                            status=AccessoryStockStatus.OPEN.value,
                            is_active=True,
                        )
                        self.db.add(stock)
                        self.db.flush()

                new_total = (Decimal(stock.total_qty) + qty).quantize(QUANTIZE_3DP)
                out_pass_qty = Decimal(stock.out_pass_qty).quantize(QUANTIZE_3DP)
                new_remaining = (new_total - out_pass_qty).quantize(QUANTIZE_3DP)
                stock.total_qty = new_total
                stock.remaining_qty = new_remaining
                if (
                    new_remaining > Decimal("0.000")
                    and stock.status == AccessoryStockStatus.CLOSED.value
                ):
                    stock.status = AccessoryStockStatus.OPEN.value

                self.db.add(
                    CollectionOrderItem(
                        collection_order_id=collection_order.id,
                        item_code=product.item_code,
                        line_type=OrderLineType.ACCESSORY.value,
                        asset_unit_id=None,
                        accessory_stock_id=stock.id,
                        delivery_order_item_id=None,
                        qty=qty,
                    )
                )

    # ------------------------------------------------------------------
    # Response Serialization Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _to_do_response(
        order: DeliveryOrder, metrics: OrderHeaderMetrics
    ) -> DeliveryOrderResponse:
        return DeliveryOrderResponse(
            id=order.id,
            do_number=order.do_number,
            destination_type=DeliveryDestinationType(order.destination_type),
            project_code=order.project_code,
            project_name=order.project_name,
            supplier_name=order.supplier_name,
            delivery_date=order.delivery_date,
            remarks=order.remarks,
            created_by=order.created_by,
            created_at=order.created_at,
            updated_at=order.updated_at,
            items_count=metrics.items_count,
            asset_lines_count=metrics.asset_lines_count,
            accessory_lines_count=metrics.accessory_lines_count,
            total_qty=metrics.total_qty,
        )

    def _to_do_detail_response(
        self, order: DeliveryOrder
    ) -> DeliveryOrderDetailResponse:
        sorted_items = sorted(order.items, key=lambda x: x.id)
        item_responses: list[DeliveryOrderItemResponse] = []
        asset_cnt = 0
        acc_cnt = 0
        total_qty = Decimal("0.000")

        for item in sorted_items:
            q = Decimal(item.qty).quantize(QUANTIZE_3DP)
            ret = Decimal(item.returned_qty).quantize(QUANTIZE_3DP)
            total_qty = (total_qty + q).quantize(QUANTIZE_3DP)
            if item.line_type == OrderLineType.ASSET.value:
                asset_cnt += 1
            else:
                acc_cnt += 1

            item_responses.append(
                DeliveryOrderItemResponse(
                    id=item.id,
                    delivery_order_id=item.delivery_order_id,
                    item_code=item.item_code,
                    product_description=(
                        item.product.description if item.product else None
                    ),
                    product_uom=item.product.uom if item.product else None,
                    line_type=OrderLineType(item.line_type),
                    asset_unit_id=item.asset_unit_id,
                    serial_number=(
                        item.asset_unit.serial_number if item.asset_unit else None
                    ),
                    unit_label=item.asset_unit.unit_label if item.asset_unit else None,
                    accessory_stock_id=item.accessory_stock_id,
                    collection_ref=(
                        item.accessory_stock.collection_ref
                        if item.accessory_stock
                        else None
                    ),
                    qty=q,
                    returned_qty=ret,
                    remaining_returnable_qty=(q - ret).quantize(QUANTIZE_3DP),
                    is_returned=item.is_returned,
                    created_at=item.created_at,
                )
            )

        metrics = OrderHeaderMetrics(
            items_count=len(item_responses),
            asset_lines_count=asset_cnt,
            accessory_lines_count=acc_cnt,
            total_qty=total_qty,
        )
        header = self._to_do_response(order, metrics)
        return DeliveryOrderDetailResponse(**header.model_dump(), items=item_responses)

    @staticmethod
    def _to_co_response(
        order: CollectionOrder, metrics: OrderHeaderMetrics
    ) -> CollectionOrderResponse:
        return CollectionOrderResponse(
            id=order.id,
            co_number=order.co_number,
            source_type=CollectionSourceType(order.source_type),
            project_code=order.project_code,
            project_name=order.project_name,
            supplier_name=order.supplier_name,
            collection_date=order.collection_date,
            remarks=order.remarks,
            created_by=order.created_by,
            created_at=order.created_at,
            updated_at=order.updated_at,
            items_count=metrics.items_count,
            asset_lines_count=metrics.asset_lines_count,
            accessory_lines_count=metrics.accessory_lines_count,
            total_qty=metrics.total_qty,
        )

    def _to_co_detail_response(
        self, order: CollectionOrder
    ) -> CollectionOrderDetailResponse:
        sorted_items = sorted(order.items, key=lambda x: x.id)
        item_responses: list[CollectionOrderItemResponse] = []
        asset_cnt = 0
        acc_cnt = 0
        total_qty = Decimal("0.000")

        for item in sorted_items:
            q = Decimal(item.qty).quantize(QUANTIZE_3DP)
            total_qty = (total_qty + q).quantize(QUANTIZE_3DP)
            if item.line_type == OrderLineType.ASSET.value:
                asset_cnt += 1
            else:
                acc_cnt += 1

            item_responses.append(
                CollectionOrderItemResponse(
                    id=item.id,
                    collection_order_id=item.collection_order_id,
                    item_code=item.item_code,
                    product_description=(
                        item.product.description if item.product else None
                    ),
                    product_uom=item.product.uom if item.product else None,
                    line_type=OrderLineType(item.line_type),
                    asset_unit_id=item.asset_unit_id,
                    serial_number=(
                        item.asset_unit.serial_number if item.asset_unit else None
                    ),
                    unit_label=item.asset_unit.unit_label if item.asset_unit else None,
                    accessory_stock_id=item.accessory_stock_id,
                    collection_ref=(
                        item.accessory_stock.collection_ref
                        if item.accessory_stock
                        else None
                    ),
                    delivery_order_item_id=item.delivery_order_item_id,
                    qty=q,
                    created_at=item.created_at,
                )
            )

        metrics = OrderHeaderMetrics(
            items_count=len(item_responses),
            asset_lines_count=asset_cnt,
            accessory_lines_count=acc_cnt,
            total_qty=total_qty,
        )
        header = self._to_co_response(order, metrics)
        return CollectionOrderDetailResponse(**header.model_dump(), items=item_responses)
