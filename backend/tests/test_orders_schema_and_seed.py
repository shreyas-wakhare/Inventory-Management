"""PostgreSQL schema, constraint, trigger, and historical DO seed tests for 0005_create_do_and_co."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.accessory_stock.models import AccessoryStock
from app.modules.asset_units.models import AssetUnit
from app.modules.orders.models import (
    CollectionOrder,
    CollectionOrderItem,
    DeliveryOrder,
    DeliveryOrderItem,
)
from app.shared.enums import (
    CollectionSourceType,
    DeliveryDestinationType,
    OrderLineType,
)


def test_do_and_co_tables_indexes_and_triggers_exist(db_session: Session) -> None:
    """Verify all 4 new tables, key indexes, and updated_at triggers exist in PostgreSQL."""
    inspector = inspect(db_session.get_bind())
    table_names = set(inspector.get_table_names())
    expected_tables = {
        "delivery_orders",
        "delivery_order_items",
        "collection_orders",
        "collection_order_items",
    }
    assert expected_tables.issubset(table_names)

    # Verify required indexes on all 4 tables
    do_indexes = {idx["name"] for idx in inspector.get_indexes("delivery_orders")}
    assert {
        "ix_delivery_orders_destination_type",
        "ix_delivery_orders_project_code",
        "ix_delivery_orders_supplier_name",
        "ix_delivery_orders_delivery_date",
        "ix_delivery_orders_destination_type_created_at",
    }.issubset(do_indexes)

    doi_indexes = {idx["name"] for idx in inspector.get_indexes("delivery_order_items")}
    assert {
        "ix_delivery_order_items_delivery_order_id",
        "ix_delivery_order_items_item_code",
        "ix_delivery_order_items_asset_unit_id",
        "ix_delivery_order_items_accessory_stock_id",
        "ix_delivery_order_items_is_returned",
        "ix_delivery_order_items_delivery_order_id_item_code",
    }.issubset(doi_indexes)

    co_indexes = {idx["name"] for idx in inspector.get_indexes("collection_orders")}
    assert {
        "ix_collection_orders_source_type",
        "ix_collection_orders_project_code",
        "ix_collection_orders_supplier_name",
        "ix_collection_orders_collection_date",
        "ix_collection_orders_source_type_created_at",
    }.issubset(co_indexes)

    coi_indexes = {idx["name"] for idx in inspector.get_indexes("collection_order_items")}
    assert {
        "ix_collection_order_items_collection_order_id",
        "ix_collection_order_items_item_code",
        "ix_collection_order_items_asset_unit_id",
        "ix_collection_order_items_accessory_stock_id",
        "ix_collection_order_items_delivery_order_item_id",
        "ix_collection_order_items_collection_order_id_item_code",
    }.issubset(coi_indexes)

    # Verify BEFORE UPDATE triggers exist on delivery_orders and collection_orders
    triggers = {
        (row[0], row[1])
        for row in db_session.execute(
            text(
                """
                SELECT event_object_table, trigger_name
                FROM information_schema.triggers
                WHERE event_object_table IN ('delivery_orders', 'collection_orders')
                """
            )
        ).fetchall()
    }
    assert ("delivery_orders", "trg_delivery_orders_set_updated_at") in triggers
    assert ("collection_orders", "trg_collection_orders_set_updated_at") in triggers


def test_historical_delivery_orders_seeded_without_inventory_mutation(
    db_session: Session,
) -> None:
    """Verify DO-070..DO-074 (5 headers, 11 lines) are seeded cleanly and baseline inventory is intact."""
    dos = (
        db_session.execute(
            select(DeliveryOrder)
            .where(
                DeliveryOrder.do_number.in_(
                    ["DO-070", "DO-071", "DO-072", "DO-073", "DO-074"]
                )
            )
            .order_by(DeliveryOrder.do_number.asc())
        )
        .scalars()
        .all()
    )
    assert [d.do_number for d in dos] == ["DO-070", "DO-071", "DO-072", "DO-073", "DO-074"]
    assert all(d.destination_type == DeliveryDestinationType.TO_PROJECT for d in dos)
    assert all(d.supplier_name is None for d in dos)

    by_do = {d.do_number: d for d in dos}

    # DO-070 -> Ps020D, 1 ASSET line (X-630BFM-01H)
    assert by_do["DO-070"].project_code == "Ps020D"
    assert by_do["DO-070"].delivery_date == date(2026, 10, 20)
    assert len(by_do["DO-070"].items) == 1
    do70_item = by_do["DO-070"].items[0]
    assert do70_item.line_type == OrderLineType.ASSET
    assert do70_item.item_code == "X-630BFM"
    assert do70_item.asset_unit is not None
    assert do70_item.asset_unit.serial_number == "X-630BFM-01H"
    assert do70_item.accessory_stock_id is None
    assert do70_item.qty == Decimal("1.000")
    assert do70_item.returned_qty == Decimal("0.000")
    assert do70_item.is_returned is False

    # DO-071, DO-072, DO-073 -> Ps019R, 9 ACCESSORY lines totaling 68.000
    ps019r_items = (
        list(by_do["DO-071"].items)
        + list(by_do["DO-072"].items)
        + list(by_do["DO-073"].items)
    )
    assert all(by_do[ref].project_code == "Ps019R" for ref in ("DO-071", "DO-072", "DO-073"))
    assert len(ps019r_items) == 9
    assert all(item.line_type == OrderLineType.ACCESSORY for item in ps019r_items)
    assert all(item.asset_unit_id is None and item.accessory_stock_id is not None for item in ps019r_items)
    assert sum((item.qty for item in ps019r_items), Decimal("0.000")) == Decimal("68.000")

    # DO-074 -> Ps686D, 1 ACCESSORY line (S-08GSK3MM-#150, qty=2.000)
    assert by_do["DO-074"].project_code == "Ps686D"
    assert len(by_do["DO-074"].items) == 1
    do74_item = by_do["DO-074"].items[0]
    assert do74_item.line_type == OrderLineType.ACCESSORY
    assert do74_item.item_code == "S-08GSK3MM-#150"
    assert do74_item.qty == Decimal("2.000")

    # Verify baseline inventory tables remain completely untouched
    inv_row = db_session.execute(
        text(
            """
            SELECT
                (SELECT COUNT(*) FROM products) AS products,
                (SELECT COUNT(*) FROM asset_units) AS asset_units,
                (SELECT COUNT(*) FROM accessory_stock) AS accessory_stock,
                (SELECT COALESCE(SUM(total_qty), 0) FROM accessory_stock) AS total_qty,
                (SELECT COALESCE(SUM(out_pass_qty), 0) FROM accessory_stock) AS out_pass_qty,
                (SELECT COALESCE(SUM(remaining_qty), 0) FROM accessory_stock) AS remaining_qty
            """
        )
    ).mappings().one()
    assert inv_row["products"] == 100
    assert inv_row["asset_units"] == 56
    assert inv_row["accessory_stock"] == 88
    assert Decimal(str(inv_row["total_qty"])) == Decimal("1627.000")
    assert Decimal(str(inv_row["out_pass_qty"])) == Decimal("68.000")
    assert Decimal(str(inv_row["remaining_qty"])) == Decimal("1559.000")


def test_delivery_and_collection_order_constraints_precision_and_triggers(
    db_session: Session,
) -> None:
    """Validate CHECK/UNIQUE/FK invariants, exact NUMERIC(12, 3) precision, and updated_at triggers."""
    sample_unit = db_session.execute(
        select(AssetUnit).where(AssetUnit.is_active.is_(True)).limit(1)
    ).scalar_one()
    sample_stock = db_session.execute(
        select(AccessoryStock).where(AccessoryStock.is_active.is_(True)).limit(1)
    ).scalar_one()

    # 1. Valid DO (TO_SUPPLIER) + mixed items with fractional NUMERIC(12, 3) precision
    past_ts = datetime.now(UTC) - timedelta(hours=2)
    do_row = DeliveryOrder(
        do_number="DO-TEST-0001",
        destination_type=DeliveryDestinationType.TO_SUPPLIER,
        supplier_name="Al Futtaim Pumps LLC",
        delivery_date=date(2026, 11, 30),
        remarks="Schema constraint verification",
        created_by="pytest",
        created_at=past_ts,
        updated_at=past_ts,
    )
    db_session.add(do_row)
    db_session.flush()

    do_asset_item = DeliveryOrderItem(
        delivery_order_id=do_row.id,
        item_code=sample_unit.item_code,
        line_type=OrderLineType.ASSET,
        asset_unit_id=sample_unit.id,
        accessory_stock_id=None,
        qty=Decimal("1.000"),
        returned_qty=Decimal("0.000"),
        is_returned=False,
    )
    do_acc_item = DeliveryOrderItem(
        delivery_order_id=do_row.id,
        item_code=sample_stock.item_code,
        line_type=OrderLineType.ACCESSORY,
        asset_unit_id=None,
        accessory_stock_id=sample_stock.id,
        qty=Decimal("3.125"),
        returned_qty=Decimal("1.375"),
        is_returned=False,
    )
    db_session.add_all([do_asset_item, do_acc_item])
    db_session.flush()
    db_session.refresh(do_acc_item)
    assert do_acc_item.qty == Decimal("3.125")
    assert do_acc_item.returned_qty == Decimal("1.375")

    # Trigger check on delivery_orders: UPDATE must advance updated_at beyond past_ts
    db_session.execute(
        text("UPDATE delivery_orders SET remarks = 'Updated DO remarks' WHERE id = :id"),
        {"id": do_row.id},
    )
    db_session.flush()
    db_session.refresh(do_row)
    assert do_row.updated_at > past_ts

    # 2. Valid CO (FROM_PROJECT) linking back to do_acc_item via delivery_order_item_id
    co_row = CollectionOrder(
        co_number="CO-TEST-0001",
        source_type=CollectionSourceType.FROM_PROJECT,
        project_code="Ps020D",
        project_name="Dubai Municipality",
        collection_date=date(2026, 11, 30),
        remarks="Partial return test",
        created_by="pytest",
        created_at=past_ts,
        updated_at=past_ts,
    )
    db_session.add(co_row)
    db_session.flush()

    co_acc_item = CollectionOrderItem(
        collection_order_id=co_row.id,
        item_code=sample_stock.item_code,
        line_type=OrderLineType.ACCESSORY,
        asset_unit_id=None,
        accessory_stock_id=sample_stock.id,
        delivery_order_item_id=do_acc_item.id,
        qty=Decimal("1.375"),
    )
    db_session.add(co_acc_item)
    db_session.flush()
    db_session.refresh(co_acc_item)
    assert co_acc_item.qty == Decimal("1.375")
    assert co_acc_item.delivery_order_item_id == do_acc_item.id

    # Trigger check on collection_orders: UPDATE must advance updated_at beyond past_ts
    db_session.execute(
        text("UPDATE collection_orders SET remarks = 'Updated CO remarks' WHERE id = :id"),
        {"id": co_row.id},
    )
    db_session.flush()
    db_session.refresh(co_row)
    assert co_row.updated_at > past_ts

    # 3. ON DELETE RESTRICT protects delivery_order_items referenced by collection_order_items
    with pytest.raises(IntegrityError):
        with db_session.begin_nested():
            db_session.execute(
                text("DELETE FROM delivery_order_items WHERE id = :id"),
                {"id": do_acc_item.id},
            )

    # 4. CHECK & UNIQUE constraint negative tests (each isolated in its own savepoint)
    invalid_cases = [
        # Duplicate do_number
        DeliveryOrder(
            do_number="DO-TEST-0001",
            destination_type=DeliveryDestinationType.TO_SUPPLIER,
            supplier_name="Dup Supplier",
        ),
        # Blank do_number
        DeliveryOrder(
            do_number="   ",
            destination_type=DeliveryDestinationType.TO_SUPPLIER,
            supplier_name="Blank DO",
        ),
        # Invalid destination_type
        DeliveryOrder(
            do_number="DO-BAD-DEST",
            destination_type="TO_WAREHOUSE",
            project_code="Ps020D",
        ),
        # TO_PROJECT missing project_code
        DeliveryOrder(
            do_number="DO-NO-PROJ",
            destination_type=DeliveryDestinationType.TO_PROJECT,
            project_code="   ",
        ),
        # TO_SUPPLIER missing supplier_name
        DeliveryOrder(
            do_number="DO-NO-SUPP",
            destination_type=DeliveryDestinationType.TO_SUPPLIER,
            supplier_name=None,
        ),
        # DO item: ASSET with qty != 1
        DeliveryOrderItem(
            delivery_order_id=do_row.id,
            item_code=sample_unit.item_code,
            line_type=OrderLineType.ASSET,
            asset_unit_id=sample_unit.id,
            qty=Decimal("2.000"),
        ),
        # DO item: returned_qty > qty
        DeliveryOrderItem(
            delivery_order_id=do_row.id,
            item_code=sample_stock.item_code,
            line_type=OrderLineType.ACCESSORY,
            accessory_stock_id=sample_stock.id,
            qty=Decimal("2.000"),
            returned_qty=Decimal("2.001"),
        ),
        # DO item: ACCESSORY with asset_unit_id set
        DeliveryOrderItem(
            delivery_order_id=do_row.id,
            item_code=sample_stock.item_code,
            line_type=OrderLineType.ACCESSORY,
            asset_unit_id=sample_unit.id,
            accessory_stock_id=sample_stock.id,
            qty=Decimal("1.000"),
        ),
        # Duplicate co_number
        CollectionOrder(
            co_number="CO-TEST-0001",
            source_type=CollectionSourceType.FROM_SUPPLIER,
            supplier_name="Dup CO",
        ),
        # FROM_PROJECT missing project_code
        CollectionOrder(
            co_number="CO-NO-PROJ",
            source_type=CollectionSourceType.FROM_PROJECT,
            project_code=None,
        ),
        # FROM_SUPPLIER missing supplier_name
        CollectionOrder(
            co_number="CO-NO-SUPP",
            source_type=CollectionSourceType.FROM_SUPPLIER,
            supplier_name="   ",
        ),
        # CO item: qty <= 0
        CollectionOrderItem(
            collection_order_id=co_row.id,
            item_code=sample_stock.item_code,
            line_type=OrderLineType.ACCESSORY,
            accessory_stock_id=sample_stock.id,
            qty=Decimal("0.000"),
        ),
        # CO item: ASSET missing asset_unit_id
        CollectionOrderItem(
            collection_order_id=co_row.id,
            item_code=sample_unit.item_code,
            line_type=OrderLineType.ASSET,
            asset_unit_id=None,
            qty=Decimal("1.000"),
        ),
    ]

    for invalid_obj in invalid_cases:
        with pytest.raises(IntegrityError):
            with db_session.begin_nested():
                db_session.add(invalid_obj)
                db_session.flush()
