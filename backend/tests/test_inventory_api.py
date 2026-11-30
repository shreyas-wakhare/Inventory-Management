"""Integration tests verifying 3-table schema alignment, API endpoints, and atomic product creation."""

from __future__ import annotations

from decimal import Decimal

from fastapi.testclient import TestClient
from sqlalchemy import inspect

from database.base import Base
from database.session import engine
from tests.conftest import assert_error


def test_health_and_openapi_scope(client: TestClient) -> None:
    health = client.get("/health")
    assert health.status_code == 200
    body = health.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"

    openapi = client.get("/api/v1/openapi.json")
    assert openapi.status_code == 200
    paths = set(openapi.json()["paths"].keys())
    assert "/api/v1/products" in paths
    assert "/api/v1/asset-units" in paths
    assert "/api/v1/accessory-stock" in paths
    assert "/api/v1/do" in paths
    assert "/api/v1/do/summary" in paths
    assert "/api/v1/do/{do_id}" in paths
    assert "/api/v1/co" in paths
    assert "/api/v1/co/summary" in paths
    assert "/api/v1/co/{co_id}" in paths
    for stale_prefix in (
        "/api/v1/items",
        "/api/v1/equipment-units",
        "/api/v1/stock-balances",
        "/api/v1/delivery-orders",
        "/api/v1/collection-orders",
        "/api/v1/projects",
    ):
        assert not any(p.startswith(stale_prefix) for p in paths), (
            f"Stale route exposed: {stale_prefix}"
        )


def test_orm_metadata_matches_live_postgresql_schema() -> None:
    inspector = inspect(engine)
    db_tables = {t for t in inspector.get_table_names(schema="public") if t != "alembic_version"}
    orm_tables = set(Base.metadata.tables.keys())
    assert orm_tables == {
        "products",
        "asset_units",
        "accessory_stock",
        "delivery_orders",
        "delivery_order_items",
        "collection_orders",
        "collection_order_items",
    }
    assert db_tables == orm_tables

    for table_name in orm_tables:
        db_cols = {c["name"] for c in inspector.get_columns(table_name, schema="public")}
        orm_cols = {c.name for c in Base.metadata.tables[table_name].columns}
        assert orm_cols == db_cols, f"Column mismatch on {table_name}: {orm_cols ^ db_cols}"


def test_products_seeded_reads_filters_and_crud(client: TestClient) -> None:
    all_resp = client.get("/api/v1/products", params={"page": 1, "page_size": 100})
    assert all_resp.status_code == 200
    all_data = all_resp.json()
    assert all_data["meta"]["total"] >= 93
    assert all_data["items"][0]["id"] == 1

    assets_resp = client.get(
        "/api/v1/products",
        params={"product_type": "Asset", "is_serialized": True, "page_size": 100},
    )
    assert assets_resp.status_code == 200
    assert assets_resp.json()["meta"]["total"] >= 14

    acc_resp = client.get(
        "/api/v1/products",
        params={"product_type": "Accessories", "is_serialized": False, "page_size": 100},
    )
    assert acc_resp.status_code == 200
    assert acc_resp.json()["meta"]["total"] >= 79

    summary = client.get("/api/v1/products/summary")
    assert summary.status_code == 200
    sdata = summary.json()["data"]
    assert sdata["total"] == sdata["serialized_count"] + sdata["non_serialized_count"]
    assert sdata["by_product_type"]["Asset"] >= 14
    assert sdata["by_product_type"]["Accessories"] >= 79

    by_code = client.get("/api/v1/products/by-code/S64HCT")
    assert by_code.status_code == 200
    detail = by_code.json()["data"]
    assert detail["description"] == "PP64C14 Pioneer Pump"
    assert detail["asset_unit_count"] == 4
    assert detail["accessory_stock_row_count"] == 0

    # Create, duplicate rejection, update, soft-delete (rolled back by fixture)
    created = client.post(
        "/api/v1/products",
        json={
            "item_code": "  TEST-SKU-001  ",
            "description": "  Test Submersible Pump  ",
            "product_type": "Asset",
            "is_serialized": True,
            "uom": " Unit ",
            "category": "Pump",
        },
    )
    assert created.status_code == 201
    created_item = created.json()["data"]
    assert created_item["item_code"] == "TEST-SKU-001"
    assert created_item["description"] == "Test Submersible Pump"
    assert created_item["uom"] == "Unit"
    assert created_item["asset_unit_count"] == 0
    assert created_item["accessory_stock_row_count"] == 0
    product_id = created_item["id"]

    dup = client.post(
        "/api/v1/products",
        json={
            "item_code": "TEST-SKU-001",
            "description": "Duplicate",
            "product_type": "Asset",
            "is_serialized": True,
            "uom": "Unit",
        },
    )
    assert_error(dup, status_code=409, error_code="DUPLICATE_BUSINESS_KEY")

    bad_type = client.post(
        "/api/v1/products",
        json={
            "item_code": "TEST-SKU-BAD",
            "description": "Invalid Type",
            "product_type": "ASSET",
            "uom": "Unit",
        },
    )
    assert_error(bad_type, status_code=422, error_code="VALIDATION_ERROR")

    updated = client.patch(
        f"/api/v1/products/{product_id}",
        json={"description": "Updated Pump Description", "sub_category": "Submersible"},
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["description"] == "Updated Pump Description"
    assert updated.json()["data"]["sub_category"] == "Submersible"

    deleted = client.delete(f"/api/v1/products/{product_id}")
    assert deleted.status_code == 200
    assert deleted.json()["data"]["is_active"] is False


def test_create_accessory_auto_initializes_accessory_stock(client: TestClient) -> None:
    # 1. Default initialization (0.000 / 0.000 / 0.000 / OPEN)
    res_default = client.post(
        "/api/v1/products",
        json={
            "item_code": "AUTO-ACC-001",
            "description": "Auto Initialized Hose Clamp",
            "product_type": "Accessories",
            "uom": "Pcs",
            "category": "Consumable",
        },
    )
    assert res_default.status_code == 201
    p_default = res_default.json()["data"]
    assert p_default["is_serialized"] is False
    assert p_default["accessory_stock_row_count"] == 1
    assert p_default["asset_unit_count"] == 0

    # Immediately searchable and visible in /api/v1/accessory-stock
    stock_list = client.get("/api/v1/accessory-stock", params={"search": "AUTO-ACC-001"})
    assert stock_list.status_code == 200
    rows = stock_list.json()["items"]
    assert len(rows) == 1
    assert rows[0]["item_code"] == "AUTO-ACC-001"
    assert Decimal(rows[0]["total_qty"]) == Decimal("0.000")
    assert Decimal(rows[0]["out_pass_qty"]) == Decimal("0.000")
    assert Decimal(rows[0]["remaining_qty"]) == Decimal("0.000")
    assert rows[0]["status"] == "OPEN"
    assert rows[0]["collection_ref"] is None

    # 2. Custom initial_stock quantities + collection_ref
    res_custom = client.post(
        "/api/v1/products",
        json={
            "item_code": "AUTO-ACC-002",
            "description": "3-Inch Camlock Coupling",
            "product_type": "Accessories",
            "uom": "Pcs",
            "initial_stock": {
                "collection_ref": "CO-101",
                "total_qty": "25.500",
                "out_pass_qty": "5.250",
                "status": "OPEN",
            },
        },
    )
    assert res_custom.status_code == 201
    assert res_custom.json()["data"]["accessory_stock_row_count"] == 1

    by_item = client.get("/api/v1/accessory-stock/by-item/AUTO-ACC-002")
    assert by_item.status_code == 200
    idata = by_item.json()["data"]
    assert idata["row_count"] == 1
    assert Decimal(idata["total_qty"]) == Decimal("25.500")
    assert Decimal(idata["out_pass_qty"]) == Decimal("5.250")
    assert Decimal(idata["remaining_qty"]) == Decimal("20.250")
    assert idata["rows"][0]["collection_ref"] == "CO-101"

    # 3. Explicitly opt out via initialize_stock=False
    res_skip = client.post(
        "/api/v1/products",
        json={
            "item_code": "AUTO-ACC-SKIP",
            "description": "Catalog Only Accessory",
            "product_type": "Accessories",
            "uom": "Pcs",
            "initialize_stock": False,
        },
    )
    assert res_skip.status_code == 201
    assert res_skip.json()["data"]["accessory_stock_row_count"] == 0

    # 4. Reject invalid balance equation in initial_stock (no product created)
    bad_stock = client.post(
        "/api/v1/products",
        json={
            "item_code": "AUTO-ACC-BAD",
            "description": "Invalid Balance",
            "product_type": "Accessories",
            "uom": "Pcs",
            "initial_stock": {"total_qty": "5.000", "out_pass_qty": "8.000"},
        },
    )
    assert_error(bad_stock, status_code=422, error_code="VALIDATION_ERROR")
    assert client.get("/api/v1/products/by-code/AUTO-ACC-BAD").status_code == 404


def test_create_asset_with_initial_units_is_atomic(client: TestClient) -> None:
    # 1. Create Asset product with 2 serialized physical units in a single request
    created = client.post(
        "/api/v1/products",
        json={
            "item_code": "NEW-PUMP-8IN",
            "description": '8" High-Head Dewatering Pump',
            "product_type": "Asset",
            "uom": "Unit",
            "category": "Pump",
            "sub_category": "High-Head",
            "initial_units": [
                {
                    "serial_number": "NP8-001",
                    "unit_label": '8" High-Head Pump #1',
                    "status": "AVAILABLE",
                    "current_collection_ref": "CO-200",
                },
                {
                    "serial_number": "NP8-002",
                    "unit_label": '8" High-Head Pump #2',
                    "status": "MAINTENANCE",
                },
            ],
        },
    )
    assert created.status_code == 201
    pdata = created.json()["data"]
    assert pdata["is_serialized"] is True
    assert pdata["asset_unit_count"] == 2
    assert pdata["accessory_stock_row_count"] == 0

    units_resp = client.get("/api/v1/asset-units", params={"item_code": "NEW-PUMP-8IN"})
    assert units_resp.status_code == 200
    assert units_resp.json()["meta"]["total"] == 2
    serials = {u["serial_number"]: u for u in units_resp.json()["items"]}
    assert serials["NP8-001"]["status"] == "AVAILABLE"
    assert serials["NP8-001"]["current_collection_ref"] == "CO-200"
    assert serials["NP8-002"]["status"] == "MAINTENANCE"

    # 2. Atomicity check: colliding serial_number rolls back product creation too!
    colliding = client.post(
        "/api/v1/products",
        json={
            "item_code": "ROLLBACK-ASSET",
            "description": "Should Roll Back Completely",
            "product_type": "Asset",
            "uom": "Unit",
            "initial_units": [
                {"serial_number": "ROLLBACK-OK-1"},
                {"serial_number": "NP8-001"},  # Already exists!
            ],
        },
    )
    assert_error(colliding, status_code=409, error_code="DUPLICATE_BUSINESS_KEY")
    assert client.get("/api/v1/products/by-code/ROLLBACK-ASSET").status_code == 404
    assert client.get("/api/v1/asset-units/by-serial/ROLLBACK-OK-1").status_code == 404

    # 3. Cross-type validation: initial_units rejected for Accessories; initial_stock rejected for Asset
    bad_units_on_acc = client.post(
        "/api/v1/products",
        json={
            "item_code": "BAD-ACC-UNITS",
            "description": "Cannot have units",
            "product_type": "Accessories",
            "uom": "Pcs",
            "initial_units": [{"serial_number": "BAD-SN-1"}],
        },
    )
    assert_error(bad_units_on_acc, status_code=422, error_code="VALIDATION_ERROR")

    bad_stock_on_asset = client.post(
        "/api/v1/products",
        json={
            "item_code": "BAD-ASSET-STOCK",
            "description": "Cannot have accessory stock",
            "product_type": "Asset",
            "uom": "Unit",
            "initial_stock": {"total_qty": "5.000", "out_pass_qty": "0.000"},
        },
    )
    assert_error(bad_stock_on_asset, status_code=422, error_code="VALIDATION_ERROR")


def test_asset_units_seeded_reads_filters_and_crud(client: TestClient) -> None:
    all_resp = client.get("/api/v1/asset-units", params={"page": 1, "page_size": 100})
    assert all_resp.status_code == 200
    all_data = all_resp.json()
    assert all_data["meta"]["total"] >= 55
    assert all_data["items"][0]["id"] == 1

    delivered = client.get("/api/v1/asset-units", params={"status": "DELIVERED"})
    assert delivered.status_code == 200
    d_items = delivered.json()["items"]
    assert any(
        u["serial_number"] == "X-630BFM-01H"
        and u["current_collection_ref"] in {"CO-002", "Ps020D"}
        for u in d_items
    )

    by_code = client.get("/api/v1/asset-units", params={"item_code": "S64HCT"})
    assert by_code.status_code == 200
    assert by_code.json()["meta"]["total"] == 4

    by_serial = client.get("/api/v1/asset-units/by-serial/S500-FT01SS316")
    assert by_serial.status_code == 200
    u_data = by_serial.json()["data"]
    assert u_data["status"] == "AVAILABLE"
    assert u_data["current_collection_ref"] == "CO-001"
    assert u_data["product_description"] == "Filter Unit 500 SS 316"

    summary = client.get("/api/v1/asset-units/summary")
    assert summary.status_code == 200
    sdata = summary.json()["data"]
    assert sdata["total"] >= 55
    assert sdata["unique_item_codes"] >= 14
    assert sdata["with_collection_ref_count"] >= 3

    created = client.post(
        "/api/v1/asset-units",
        json={
            "item_code": "S64HCT",
            "serial_number": "S64HCT-99P",
            "unit_label": "PP64C14 Pioneer Pump-99",
            "status": "MAINTENANCE",
        },
    )
    assert created.status_code == 201
    unit_id = created.json()["data"]["id"]
    assert created.json()["data"]["status"] == "MAINTENANCE"

    bad_parent = client.post(
        "/api/v1/asset-units",
        json={"item_code": "X-2400LED-FL", "serial_number": "LED-999"},
    )
    assert_error(bad_parent, status_code=422, error_code="DOMAIN_VALIDATION_ERROR")

    dup_serial = client.post(
        "/api/v1/asset-units",
        json={"item_code": "S64HCT", "serial_number": "S64HCT-99P"},
    )
    assert_error(dup_serial, status_code=409, error_code="DUPLICATE_BUSINESS_KEY")

    patched = client.patch(
        f"/api/v1/asset-units/{unit_id}",
        json={"status": "RETURNED", "current_collection_ref": "CO-099"},
    )
    assert patched.status_code == 200
    assert patched.json()["data"]["status"] == "RETURNED"
    assert patched.json()["data"]["current_collection_ref"] == "CO-099"

    deleted = client.delete(f"/api/v1/asset-units/{unit_id}")
    assert deleted.status_code == 200
    assert deleted.json()["data"]["is_active"] is False


def test_accessory_stock_non_unique_item_code_decimals_and_crud(client: TestClient) -> None:
    all_resp = client.get("/api/v1/accessory-stock", params={"page": 1, "page_size": 100})
    assert all_resp.status_code == 200
    all_data = all_resp.json()
    assert all_data["meta"]["total"] >= 81
    assert all_data["items"][0]["id"] == 1

    summary = client.get("/api/v1/accessory-stock/summary")
    assert summary.status_code == 200
    sdata = summary.json()["data"]
    assert sdata["row_count"] >= 81
    assert sdata["unique_item_codes"] >= 79
    assert Decimal(sdata["remaining_qty"]) == (
        Decimal(sdata["total_qty"]) - Decimal(sdata["out_pass_qty"])
    )

    gasket = client.get("/api/v1/accessory-stock/by-item/S-08GSK3MM-%23150")
    assert gasket.status_code == 200
    gdata = gasket.json()["data"]
    assert gdata["row_count"] == 2
    assert Decimal(gdata["total_qty"]) == Decimal("25.000")
    assert Decimal(gdata["out_pass_qty"]) == Decimal("2.000")
    assert Decimal(gdata["remaining_qty"]) == Decimal("23.000")
    assert {r["collection_ref"] for r in gdata["rows"]} == {"CO-001", "CO-007"}

    led = client.get("/api/v1/accessory-stock/by-item/X-2400LED-FL")
    assert led.status_code == 200
    ldata = led.json()["data"]
    assert ldata["row_count"] == 2
    assert Decimal(ldata["total_qty"]) == Decimal("4.000")
    assert Decimal(ldata["out_pass_qty"]) == Decimal("4.000")
    assert Decimal(ldata["remaining_qty"]) == Decimal("0.000")

    created = client.post(
        "/api/v1/accessory-stock",
        json={
            "item_code": "X-2400LED-FL",
            "collection_ref": "CO-099",
            "total_qty": "12.500",
            "out_pass_qty": "2.250",
            "status": "OPEN",
        },
    )
    assert created.status_code == 201
    cdata = created.json()["data"]
    stock_id = cdata["id"]
    assert Decimal(cdata["remaining_qty"]) == Decimal("10.250")

    bad_parent = client.post(
        "/api/v1/accessory-stock",
        json={"item_code": "S64HCT", "total_qty": "5.000", "out_pass_qty": "0.000"},
    )
    assert_error(bad_parent, status_code=422, error_code="DOMAIN_VALIDATION_ERROR")

    bad_balance = client.post(
        "/api/v1/accessory-stock",
        json={
            "item_code": "X-2400LED-FL",
            "total_qty": "10.000",
            "out_pass_qty": "3.000",
            "remaining_qty": "5.000",
        },
    )
    assert_error(bad_balance, status_code=422, error_code="VALIDATION_ERROR")

    patched = client.patch(
        f"/api/v1/accessory-stock/{stock_id}",
        json={"out_pass_qty": "12.500", "status": "CLOSED"},
    )
    assert patched.status_code == 200
    pdata = patched.json()["data"]
    assert Decimal(pdata["remaining_qty"]) == Decimal("0.000")
    assert pdata["status"] == "CLOSED"

    deleted = client.delete(f"/api/v1/accessory-stock/{stock_id}")
    assert deleted.status_code == 200
    assert deleted.json()["data"]["is_active"] is False


def test_product_type_transition_asset_to_accessories_and_round_trip(client: TestClient) -> None:
    # 1. Create an Asset product with 1 AVAILABLE unit
    created = client.post(
        "/api/v1/products",
        json={
            "item_code": "TRANS-ASSET-01",
            "description": "Transition Test Asset",
            "product_type": "Asset",
            "uom": "Unit",
            "initial_units": [{"serial_number": "TRANS-SN-01", "status": "AVAILABLE"}],
        },
    )
    assert created.status_code == 201
    product_id = created.json()["data"]["id"]

    # 2. Without confirm_type_change, active asset_units trigger 409 confirmation guard (atomic: nothing mutated)
    unconfirmed = client.patch(
        f"/api/v1/products/{product_id}",
        json={"product_type": "Accessories"},
    )
    err = assert_error(unconfirmed, status_code=409, error_code="RESOURCE_CONFLICT")
    assert err["details"]["reason"] == "TYPE_CHANGE_CONFIRMATION_REQUIRED"
    assert err["details"]["active_asset_unit_count"] == 1
    # Verify unit is still active and no stock row was created
    assert client.get("/api/v1/asset-units/by-serial/TRANS-SN-01").json()["data"]["is_active"] is True
    assert client.get("/api/v1/accessory-stock", params={"item_code": "TRANS-ASSET-01"}).json()["meta"]["total"] == 0

    # 3. With confirm_type_change=True, atomically soft-deactivates asset_units and creates 0.000 OPEN accessory_stock
    confirmed = client.patch(
        f"/api/v1/products/{product_id}",
        json={"product_type": "Accessories", "confirm_type_change": True},
    )
    assert confirmed.status_code == 200
    cdata = confirmed.json()["data"]
    assert cdata["product_type"] == "Accessories"
    assert cdata["is_serialized"] is False
    assert cdata["asset_unit_count"] == 0
    assert cdata["accessory_stock_row_count"] == 1
    ts = cdata["transition_summary"]
    assert ts["previous_product_type"] == "Asset"
    assert ts["new_product_type"] == "Accessories"
    assert ts["initialized_accessory_stock"] is True
    assert ts["deactivated_asset_units_count"] == 1

    # Verify asset unit soft-archived (not hard-deleted) and hidden from is_active=true filter
    unit = client.get("/api/v1/asset-units/by-serial/TRANS-SN-01").json()["data"]
    assert unit["is_active"] is False
    active_units = client.get(
        "/api/v1/asset-units",
        params={"item_code": "TRANS-ASSET-01", "is_active": True},
    ).json()
    assert active_units["meta"]["total"] == 0

    # Verify accessory_stock row is immediately active and visible
    stock_rows = client.get(
        "/api/v1/accessory-stock",
        params={"item_code": "TRANS-ASSET-01", "is_active": True},
    ).json()["items"]
    assert len(stock_rows) == 1
    assert Decimal(stock_rows[0]["total_qty"]) == Decimal("0.000")
    assert Decimal(stock_rows[0]["remaining_qty"]) == Decimal("0.000")
    assert stock_rows[0]["status"] == "OPEN"

    # 4. Convert back Accessories -> Asset (0.000 stock row soft-archived cleanly)
    to_asset = client.patch(
        f"/api/v1/products/{product_id}",
        json={"product_type": "Asset"},
    )
    assert to_asset.status_code == 200
    adata = to_asset.json()["data"]
    assert adata["product_type"] == "Asset"
    assert adata["is_serialized"] is True
    assert adata["accessory_stock_row_count"] == 0
    assert adata["transition_summary"]["deactivated_accessory_stock_count"] == 1

    # 5. Convert Asset -> Accessories again: reactivates prior stock row instead of duplicating!
    back_to_acc = client.patch(
        f"/api/v1/products/{product_id}",
        json={"product_type": "Accessories"},
    )
    assert back_to_acc.status_code == 200
    bdata = back_to_acc.json()["data"]
    assert bdata["transition_summary"]["initialized_accessory_stock"] is False
    assert bdata["transition_summary"]["reactivated_accessory_stock_count"] == 1
    all_stock_rows = client.get(
        "/api/v1/accessory-stock",
        params={"item_code": "TRANS-ASSET-01"},
    ).json()
    assert all_stock_rows["meta"]["total"] == 1


def test_product_type_transition_blocks_delivered_units_and_out_passed_stock(
    client: TestClient,
) -> None:
    # 1. Asset with DELIVERED unit cannot convert to Accessories even with confirm_type_change=True
    x630 = client.get("/api/v1/products/by-code/X-630BFM").json()["data"]
    blocked_asset = client.patch(
        f"/api/v1/products/{x630['id']}",
        json={"product_type": "Accessories", "confirm_type_change": True},
    )
    err1 = assert_error(blocked_asset, status_code=409, error_code="RESOURCE_CONFLICT")
    assert err1["details"]["reason"] == "ACTIVE_DELIVERED_UNITS_EXIST"
    assert "X-630BFM-01H" in err1["details"]["delivered_serial_numbers"]

    # 2. Accessory with out_pass_qty > 0 cannot convert to Asset even with confirm_type_change=True
    gasket = client.get("/api/v1/products/by-code/S-08GSK3MM-%23150").json()["data"]
    blocked_acc = client.patch(
        f"/api/v1/products/{gasket['id']}",
        json={"product_type": "Asset", "confirm_type_change": True},
    )
    err2 = assert_error(blocked_acc, status_code=409, error_code="RESOURCE_CONFLICT")
    assert err2["details"]["reason"] == "ACTIVE_OUT_PASS_STOCK_EXISTS"

    # 3. Accessory with non-zero remaining stock (out_pass_qty = 0) requires confirm_type_change=True
    non_zero_acc = client.post(
        "/api/v1/products",
        json={
            "item_code": "TRANS-ACC-NZ",
            "description": "Non-Zero Accessory",
            "product_type": "Accessories",
            "uom": "Pcs",
            "initial_stock": {"total_qty": "10.000", "out_pass_qty": "0.000", "status": "OPEN"},
        },
    ).json()["data"]

    needs_confirm = client.patch(
        f"/api/v1/products/{non_zero_acc['id']}",
        json={"product_type": "Asset"},
    )
    err3 = assert_error(needs_confirm, status_code=409, error_code="RESOURCE_CONFLICT")
    assert err3["details"]["reason"] == "TYPE_CHANGE_CONFIRMATION_REQUIRED"

    confirmed_to_asset = client.patch(
        f"/api/v1/products/{non_zero_acc['id']}",
        json={"product_type": "Asset", "confirm_type_change": True},
    )
    assert confirmed_to_asset.status_code == 200
    assert confirmed_to_asset.json()["data"]["product_type"] == "Asset"
    assert confirmed_to_asset.json()["data"]["is_serialized"] is True
    assert confirmed_to_asset.json()["data"]["accessory_stock_row_count"] == 0
    assert (
        confirmed_to_asset.json()["data"]["transition_summary"]["deactivated_accessory_stock_count"]
        == 1
    )


def test_summaries_exclude_soft_deactivated_rows_and_reflect_transitions(
    client: TestClient,
) -> None:
    prod_before = client.get("/api/v1/products/summary").json()["data"]
    units_before = client.get("/api/v1/asset-units/summary").json()["data"]
    stock_before = client.get("/api/v1/accessory-stock/summary").json()["data"]

    # 1. Create an Asset product with 1 unit -> active counts increase by +1
    asset = client.post(
        "/api/v1/products",
        json={
            "item_code": "KPI-ASSET-01",
            "description": "KPI Test Asset",
            "product_type": "Asset",
            "uom": "Unit",
            "initial_units": [{"serial_number": "KPI-SN-01", "status": "AVAILABLE"}],
        },
    ).json()["data"]

    prod_after_asset = client.get("/api/v1/products/summary").json()["data"]
    units_after_asset = client.get("/api/v1/asset-units/summary").json()["data"]
    assert prod_after_asset["total"] == prod_before["total"] + 1
    assert prod_after_asset["by_product_type"]["Asset"] == prod_before["by_product_type"]["Asset"] + 1
    assert units_after_asset["total"] == units_before["total"] + 1
    assert units_after_asset["unique_item_codes"] == units_before["unique_item_codes"] + 1
    assert units_after_asset["by_status"]["AVAILABLE"] == units_before["by_status"]["AVAILABLE"] + 1

    # 2. Convert Asset -> Accessories (soft-archives KPI-SN-01, initializes 0.000 OPEN stock row)
    converted = client.patch(
        f"/api/v1/products/{asset['id']}",
        json={"product_type": "Accessories", "confirm_type_change": True},
    )
    assert converted.status_code == 200

    prod_after_conv = client.get("/api/v1/products/summary").json()["data"]
    units_after_conv = client.get("/api/v1/asset-units/summary").json()["data"]
    stock_after_conv = client.get("/api/v1/accessory-stock/summary").json()["data"]

    # Active Asset unit KPIs return cleanly to baseline, while inactive_count increments by +1
    assert units_after_conv["total"] == units_before["total"]
    assert units_after_conv["unique_item_codes"] == units_before["unique_item_codes"]
    assert units_after_conv["by_status"]["AVAILABLE"] == units_before["by_status"]["AVAILABLE"]
    assert units_after_conv["inactive_count"] == units_before["inactive_count"] + 1

    # Products KPI moves from Asset -> Accessories
    assert prod_after_conv["by_product_type"]["Asset"] == prod_before["by_product_type"]["Asset"]
    assert (
        prod_after_conv["by_product_type"]["Accessories"]
        == prod_before["by_product_type"]["Accessories"] + 1
    )

    # Accessory stock active row count & SKU count increment by +1
    assert stock_after_conv["row_count"] == stock_before["row_count"] + 1
    assert stock_after_conv["unique_item_codes"] == stock_before["unique_item_codes"] + 1

    # 3. Create an Accessory with non-zero qty and then soft-deactivate its stock row & product
    acc_prod = client.post(
        "/api/v1/products",
        json={
            "item_code": "KPI-ACC-01",
            "description": "KPI Test Accessory",
            "product_type": "Accessories",
            "uom": "Pcs",
            "initial_stock": {
                "total_qty": "15.500",
                "out_pass_qty": "2.500",
                "status": "OPEN",
            },
        },
    ).json()["data"]

    stock_with_acc = client.get("/api/v1/accessory-stock/summary").json()["data"]
    assert Decimal(stock_with_acc["total_qty"]) == Decimal(stock_after_conv["total_qty"]) + Decimal("15.500")
    assert Decimal(stock_with_acc["out_pass_qty"]) == Decimal(stock_after_conv["out_pass_qty"]) + Decimal("2.500")
    assert Decimal(stock_with_acc["remaining_qty"]) == Decimal(stock_after_conv["remaining_qty"]) + Decimal("13.000")

    # Soft-deactivate the stock row -> active totals and qty sums drop immediately
    acc_stock_id = client.get(
        "/api/v1/accessory-stock",
        params={"item_code": "KPI-ACC-01"},
    ).json()["items"][0]["id"]
    assert client.delete(f"/api/v1/accessory-stock/{acc_stock_id}").status_code == 200

    stock_after_del = client.get("/api/v1/accessory-stock/summary").json()["data"]
    assert stock_after_del["row_count"] == stock_after_conv["row_count"]
    assert stock_after_del["inactive_row_count"] == stock_after_conv["inactive_row_count"] + 1
    assert Decimal(stock_after_del["total_qty"]) == Decimal(stock_after_conv["total_qty"])
    assert Decimal(stock_after_del["remaining_qty"]) == Decimal(stock_after_conv["remaining_qty"])

    # Soft-deactivate the product -> active product total & Accessories count drop immediately
    assert client.delete(f"/api/v1/products/{acc_prod['id']}").status_code == 200
    prod_after_del = client.get("/api/v1/products/summary").json()["data"]
    assert prod_after_del["total"] == prod_after_conv["total"]
    assert prod_after_del["inactive_count"] == prod_after_conv["inactive_count"] + 1
    assert (
        prod_after_del["by_product_type"]["Accessories"]
        == prod_after_conv["by_product_type"]["Accessories"]
    )


def test_products_live_derived_quantities_for_assets_and_accessories(client: TestClient) -> None:
    # 1. Baseline seeded Asset (`S64HCT`: 4 AVAILABLE units) & (`X-630BFM`: 1 DELIVERED unit)
    s64 = client.get("/api/v1/products/by-code/S64HCT").json()["data"]
    assert s64["active_units_count"] == 4
    assert s64["available_units_count"] == 4
    assert s64["delivered_units_count"] == 0
    assert Decimal(s64["stock_total_qty"]) == Decimal("0.000")

    x630 = client.get("/api/v1/products/by-code/X-630BFM").json()["data"]
    assert x630["active_units_count"] == 1
    assert x630["available_units_count"] == 0
    assert x630["delivered_units_count"] == 1

    # 2. Baseline multi-collection_ref Accessory (`S-08GSK3MM-#150`: CO-001 25/2/23 + CO-007 0/0/0)
    gasket_list = client.get(
        "/api/v1/products",
        params={"search": "S-08GSK3MM-#150", "page_size": 25},
    ).json()["items"]
    gasket = next(p for p in gasket_list if p["item_code"] == "S-08GSK3MM-#150")
    assert gasket["stock_rows_count"] == 2
    assert Decimal(gasket["stock_total_qty"]) == Decimal("25.000")
    assert Decimal(gasket["stock_out_pass_qty"]) == Decimal("2.000")
    assert Decimal(gasket["stock_remaining_qty"]) == Decimal("23.000")
    assert gasket["active_units_count"] == 0

    # 3. Asset with mixed unit statuses + soft-deleted unit excluded from live counts
    created_asset = client.post(
        "/api/v1/products",
        json={
            "item_code": "LIVE-QTY-ASSET",
            "description": "Live Qty Asset Test",
            "product_type": "Asset",
            "uom": "Unit",
            "initial_units": [
                {"serial_number": "LQ-SN-1", "status": "AVAILABLE"},
                {"serial_number": "LQ-SN-2", "status": "DELIVERED"},
                {"serial_number": "LQ-SN-3", "status": "MAINTENANCE"},
            ],
        },
    ).json()["data"]
    assert created_asset["active_units_count"] == 3
    assert created_asset["available_units_count"] == 1
    assert created_asset["delivered_units_count"] == 1

    # Soft-deactivate LQ-SN-2 (DELIVERED) -> live counts drop immediately on list & detail
    sn2_id = client.get("/api/v1/asset-units/by-serial/LQ-SN-2").json()["data"]["id"]
    assert client.delete(f"/api/v1/asset-units/{sn2_id}").status_code == 200

    refreshed_asset = client.get(f"/api/v1/products/{created_asset['id']}").json()["data"]
    assert refreshed_asset["active_units_count"] == 2
    assert refreshed_asset["available_units_count"] == 1
    assert refreshed_asset["delivered_units_count"] == 0

    # 4. Accessory with multiple collection_ref rows + soft-deleted stock row excluded
    created_acc = client.post(
        "/api/v1/products",
        json={
            "item_code": "LIVE-QTY-ACC",
            "description": "Live Qty Accessory Test",
            "product_type": "Accessories",
            "uom": "Mtr",
            "initial_stock": {
                "collection_ref": "CO-301",
                "total_qty": "10.250",
                "out_pass_qty": "1.125",
                "status": "OPEN",
            },
        },
    ).json()["data"]
    assert created_acc["stock_rows_count"] == 1
    assert Decimal(created_acc["stock_total_qty"]) == Decimal("10.250")
    assert Decimal(created_acc["stock_out_pass_qty"]) == Decimal("1.125")
    assert Decimal(created_acc["stock_remaining_qty"]) == Decimal("9.125")

    second_row = client.post(
        "/api/v1/accessory-stock",
        json={
            "item_code": "LIVE-QTY-ACC",
            "collection_ref": "CO-302",
            "total_qty": "4.750",
            "out_pass_qty": "0.875",
            "status": "OPEN",
        },
    ).json()["data"]

    combined = client.get("/api/v1/products/by-code/LIVE-QTY-ACC").json()["data"]
    assert combined["stock_rows_count"] == 2
    assert Decimal(combined["stock_total_qty"]) == Decimal("15.000")
    assert Decimal(combined["stock_out_pass_qty"]) == Decimal("2.000")
    assert Decimal(combined["stock_remaining_qty"]) == Decimal("13.000")

    # Soft-deactivate CO-302 -> combined live quantities return to CO-301 only
    assert client.delete(f"/api/v1/accessory-stock/{second_row['id']}").status_code == 200
    after_del = client.get("/api/v1/products", params={"search": "LIVE-QTY-ACC"}).json()["items"][0]
    assert after_del["stock_rows_count"] == 1
    assert Decimal(after_del["stock_total_qty"]) == Decimal("10.250")
    assert Decimal(after_del["stock_out_pass_qty"]) == Decimal("1.125")
    assert Decimal(after_del["stock_remaining_qty"]) == Decimal("9.125")

    # 5. Live update after Asset -> Accessories type transition
    converted = client.patch(
        f"/api/v1/products/{created_asset['id']}",
        json={"product_type": "Accessories", "confirm_type_change": True},
    ).json()["data"]
    assert converted["active_units_count"] == 0
    assert converted["available_units_count"] == 0
    assert converted["delivered_units_count"] == 0
    assert converted["stock_rows_count"] == 1
    assert Decimal(converted["stock_remaining_qty"]) == Decimal("0.000")
