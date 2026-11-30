"""End-to-end integration tests for Delivery Orders (/api/v1/do) and Collection Orders (/api/v1/co)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient

from tests.conftest import assert_error


def _dec(value: Any) -> Decimal:
    return Decimal(str(value)).quantize(Decimal("0.001"))


def _setup_isolated_orders_inventory(client: TestClient, tag: str) -> dict[str, Any]:
    """Create isolated Asset + Accessories test products/units/stock for order tests."""
    ast_code = f"ORD-{tag}-AST"
    acc1_code = f"ORD-{tag}-AC1"
    acc2_code = f"ORD-{tag}-AC2"

    r_ast = client.post(
        "/api/v1/products",
        json={
            "item_code": ast_code,
            "description": f"Order Test Pump {tag}",
            "product_type": "Asset",
            "uom": "Unit",
            "category": "Pump",
            "initial_units": [
                {"serial_number": f"ORD-{tag}-U1", "unit_label": "Unit 1", "status": "AVAILABLE"},
                {"serial_number": f"ORD-{tag}-U2", "unit_label": "Unit 2", "status": "AVAILABLE"},
                {"serial_number": f"ORD-{tag}-U3", "unit_label": "Unit 3", "status": "AVAILABLE"},
            ],
        },
    )
    assert r_ast.status_code == 201, r_ast.text
    units = client.get("/api/v1/asset-units", params={"item_code": ast_code}).json()["items"]
    units_by_sn = {u["serial_number"]: u for u in units}

    r_ac1 = client.post(
        "/api/v1/products",
        json={
            "item_code": acc1_code,
            "description": f"Order Test Hose {tag}",
            "product_type": "Accessories",
            "uom": "Mtr",
            "initial_stock": {
                "collection_ref": f"CO-ORD-{tag}-1",
                "total_qty": "12.500",
                "out_pass_qty": "0.000",
                "status": "OPEN",
            },
        },
    )
    assert r_ac1.status_code == 201, r_ac1.text
    s1 = client.get("/api/v1/accessory-stock", params={"item_code": acc1_code}).json()["items"][0]

    r_ac2 = client.post(
        "/api/v1/products",
        json={
            "item_code": acc2_code,
            "description": f"Order Test Clamp {tag}",
            "product_type": "Accessories",
            "uom": "Pcs",
            "initial_stock": {
                "collection_ref": f"CO-ORD-{tag}-2",
                "total_qty": "4.250",
                "out_pass_qty": "0.000",
                "status": "OPEN",
            },
        },
    )
    assert r_ac2.status_code == 201, r_ac2.text
    s2 = client.get("/api/v1/accessory-stock", params={"item_code": acc2_code}).json()["items"][0]

    return {
        "ast_code": ast_code,
        "acc1_code": acc1_code,
        "acc2_code": acc2_code,
        "u1": units_by_sn[f"ORD-{tag}-U1"],
        "u2": units_by_sn[f"ORD-{tag}-U2"],
        "u3": units_by_sn[f"ORD-{tag}-U3"],
        "s1": s1,
        "s2": s2,
    }


def test_historical_delivery_orders_list_summary_and_detail(client: TestClient) -> None:
    """Verify historical DO-070..DO-074 reads, filters, summary KPIs, and 404 handling."""
    r_summary = client.get("/api/v1/do/summary")
    assert r_summary.status_code == 200
    summary = r_summary.json()["data"]
    assert summary["total_dos"] == 5
    assert summary["to_project_count"] == 5
    assert summary["to_supplier_count"] == 0
    assert summary["total_line_items"] == 11
    assert summary["active_asset_lines"] == 1
    assert _dec(summary["total_delivered_accessory_qty"]) == Decimal("70.000")
    assert _dec(summary["returned_accessory_qty"]) == Decimal("0.000")

    r_list = client.get("/api/v1/do", params={"destination_type": "TO_PROJECT", "project_code": "Ps019R"})
    assert r_list.status_code == 200
    body = r_list.json()
    assert body["meta"]["total"] == 3
    assert sorted(d["do_number"] for d in body["items"]) == ["DO-071", "DO-072", "DO-073"]

    r_search = client.get("/api/v1/do", params={"search": "DO-070"})
    assert r_search.status_code == 200
    items = r_search.json()["items"]
    assert len(items) == 1
    do70_id = items[0]["id"]
    assert items[0]["asset_lines_count"] == 1
    assert items[0]["accessory_lines_count"] == 0

    r_detail = client.get(f"/api/v1/do/{do70_id}")
    assert r_detail.status_code == 200
    detail = r_detail.json()["data"]
    assert detail["do_number"] == "DO-070"
    assert len(detail["items"]) == 1
    assert detail["items"][0]["serial_number"] == "X-630BFM-01H"
    assert detail["items"][0]["is_returned"] is False

    assert_error(client.get("/api/v1/do/999999"), status_code=404, error_code="RESOURCE_NOT_FOUND")
    assert_error(client.get("/api/v1/co/999999"), status_code=404, error_code="RESOURCE_NOT_FOUND")


def test_delivery_orders_to_project_and_to_supplier_live_sync(client: TestClient) -> None:
    """Test DO creation for TO_PROJECT (auto-numbered) and TO_SUPPLIER with mixed carts."""
    inv = _setup_isolated_orders_inventory(client, "DO1")
    u1, u2, s1, s2 = inv["u1"], inv["u2"], inv["s1"], inv["s2"]

    # 1. TO_PROJECT with omitted do_number -> auto-generates DO-075 + auto-fills project_name
    r_do_proj = client.post(
        "/api/v1/do",
        json={
            "destination_type": "TO_PROJECT",
            "project_code": "Ps020D",
            "remarks": "Mixed DO dispatch to Ps020D",
            "created_by": "ops.tester",
            "items": [
                {"line_type": "ASSET", "item_code": inv["ast_code"], "asset_unit_id": u1["id"]},
                {
                    "line_type": "ACCESSORY",
                    "item_code": inv["acc1_code"],
                    "accessory_stock_id": s1["id"],
                    "qty": "3.125",
                },
                {
                    "line_type": "ACCESSORY",
                    "item_code": inv["acc2_code"],
                    "accessory_stock_id": s2["id"],
                    "qty": "4.250",
                },
            ],
        },
    )
    assert r_do_proj.status_code == 201, r_do_proj.text
    do_proj = r_do_proj.json()["data"]
    assert do_proj["do_number"] == "DO-075"
    assert do_proj["project_code"] == "Ps020D"
    assert do_proj["project_name"] == "Dubai Municipality"
    assert do_proj["asset_lines_count"] == 1
    assert do_proj["accessory_lines_count"] == 2
    assert _dec(do_proj["total_qty"]) == Decimal("8.375")

    # Verify live updates on asset_units, accessory_stock, and products
    u1_after = client.get(f"/api/v1/asset-units/{u1['id']}").json()["data"]
    assert u1_after["status"] == "DELIVERED"
    assert u1_after["current_collection_ref"] == "Ps020D"

    s1_after = client.get(f"/api/v1/accessory-stock/{s1['id']}").json()["data"]
    assert _dec(s1_after["out_pass_qty"]) == Decimal("3.125")
    assert _dec(s1_after["remaining_qty"]) == Decimal("9.375")
    assert s1_after["status"] == "OPEN"

    s2_after = client.get(f"/api/v1/accessory-stock/{s2['id']}").json()["data"]
    assert _dec(s2_after["out_pass_qty"]) == Decimal("4.250")
    assert _dec(s2_after["remaining_qty"]) == Decimal("0.000")
    assert s2_after["status"] == "CLOSED"

    prod_ast = client.get(f"/api/v1/products/by-code/{inv['ast_code']}").json()["data"]
    assert prod_ast["available_units_count"] == 2
    assert prod_ast["delivered_units_count"] == 1

    prod_ac1 = client.get(f"/api/v1/products/by-code/{inv['acc1_code']}").json()["data"]
    assert _dec(prod_ac1["stock_out_pass_qty"]) == Decimal("3.125")
    assert _dec(prod_ac1["stock_remaining_qty"]) == Decimal("9.375")

    # 2. TO_SUPPLIER with explicit do_number
    r_do_sup = client.post(
        "/api/v1/do",
        json={
            "do_number": "DO-SUP-001",
            "destination_type": "TO_SUPPLIER",
            "supplier_name": "Emirates Pump Service LLC",
            "remarks": "Calibration & hose return to supplier",
            "items": [
                {"line_type": "ASSET", "item_code": inv["ast_code"], "asset_unit_id": u2["id"]},
                {
                    "line_type": "ACCESSORY",
                    "item_code": inv["acc1_code"],
                    "accessory_stock_id": s1["id"],
                    "qty": "1.375",
                },
            ],
        },
    )
    assert r_do_sup.status_code == 201, r_do_sup.text
    do_sup = r_do_sup.json()["data"]
    assert do_sup["do_number"] == "DO-SUP-001"
    assert do_sup["destination_type"] == "TO_SUPPLIER"
    assert do_sup["supplier_name"] == "Emirates Pump Service LLC"

    u2_after = client.get(f"/api/v1/asset-units/{u2['id']}").json()["data"]
    assert u2_after["status"] == "DELIVERED"
    assert u2_after["current_collection_ref"] == "Emirates Pump Service LLC"

    # Duplicate do_number -> 409 DUPLICATE_BUSINESS_KEY
    assert_error(
        client.post(
            "/api/v1/do",
            json={
                "do_number": "DO-SUP-001",
                "destination_type": "TO_SUPPLIER",
                "supplier_name": "Duplicate Supplier",
                "items": [
                    {"line_type": "ASSET", "item_code": inv["ast_code"], "asset_unit_id": inv["u3"]["id"]}
                ],
            },
        ),
        status_code=409,
        error_code="DUPLICATE_BUSINESS_KEY",
    )

    # Verify DO summary reflects both new DOs
    summary = client.get("/api/v1/do/summary").json()["data"]
    assert summary["total_dos"] == 7
    assert summary["to_project_count"] == 6
    assert summary["to_supplier_count"] == 1
    assert summary["active_asset_lines"] == 3


def test_collection_orders_from_project_and_from_supplier_flows(client: TestClient) -> None:
    """Test CO FROM_PROJECT (returns + CLOSED->OPEN reopen + DO tracking) & FROM_SUPPLIER (new stock/unit)."""
    inv = _setup_isolated_orders_inventory(client, "CO1")
    u1, s1, s2 = inv["u1"], inv["s1"], inv["s2"]

    # Dispatch mixed cart to Ps020D first (s2 becomes CLOSED at 0.000)
    r_do = client.post(
        "/api/v1/do",
        json={
            "destination_type": "TO_PROJECT",
            "project_code": "Ps020D",
            "items": [
                {"line_type": "ASSET", "item_code": inv["ast_code"], "asset_unit_id": u1["id"]},
                {
                    "line_type": "ACCESSORY",
                    "item_code": inv["acc1_code"],
                    "accessory_stock_id": s1["id"],
                    "qty": "3.125",
                },
                {
                    "line_type": "ACCESSORY",
                    "item_code": inv["acc2_code"],
                    "accessory_stock_id": s2["id"],
                    "qty": "4.250",
                },
            ],
        },
    )
    assert r_do.status_code == 201, r_do.text
    do_data = r_do.json()["data"]
    do_items_by_code = {item["item_code"]: item for item in do_data["items"]}
    do_item_s1 = do_items_by_code[inv["acc1_code"]]
    do_item_s2 = do_items_by_code[inv["acc2_code"]]

    # 1. CO FROM_PROJECT: return u1 (auto-links to DO asset line), partial return s1 (1.375), partial return s2 (2.250 -> reopens CLOSED->OPEN)
    r_co_proj = client.post(
        "/api/v1/co",
        json={
            "source_type": "FROM_PROJECT",
            "project_code": "Ps020D",
            "remarks": "Project return batch",
            "created_by": "ops.tester",
            "items": [
                {"line_type": "ASSET", "item_code": inv["ast_code"], "asset_unit_id": u1["id"]},
                {
                    "line_type": "ACCESSORY",
                    "item_code": inv["acc1_code"],
                    "accessory_stock_id": s1["id"],
                    "delivery_order_item_id": do_item_s1["id"],
                    "qty": "1.375",
                },
                {
                    "line_type": "ACCESSORY",
                    "item_code": inv["acc2_code"],
                    "accessory_stock_id": s2["id"],
                    "delivery_order_item_id": do_item_s2["id"],
                    "qty": "2.250",
                },
            ],
        },
    )
    assert r_co_proj.status_code == 201, r_co_proj.text
    co_proj = r_co_proj.json()["data"]
    assert co_proj["co_number"] == "CO-001"
    assert co_proj["source_type"] == "FROM_PROJECT"
    assert co_proj["project_name"] == "Dubai Municipality"
    assert co_proj["asset_lines_count"] == 1
    assert co_proj["accessory_lines_count"] == 2
    assert _dec(co_proj["total_qty"]) == Decimal("4.625")

    # Asset restored to AVAILABLE & current_collection_ref cleared
    u1_after = client.get(f"/api/v1/asset-units/{u1['id']}").json()["data"]
    assert u1_after["status"] == "AVAILABLE"
    assert u1_after["current_collection_ref"] is None

    # Stock balances restored & s2 reopened CLOSED -> OPEN
    s1_after = client.get(f"/api/v1/accessory-stock/{s1['id']}").json()["data"]
    assert _dec(s1_after["out_pass_qty"]) == Decimal("1.750")
    assert _dec(s1_after["remaining_qty"]) == Decimal("10.750")
    assert s1_after["status"] == "OPEN"

    s2_after = client.get(f"/api/v1/accessory-stock/{s2['id']}").json()["data"]
    assert _dec(s2_after["out_pass_qty"]) == Decimal("2.000")
    assert _dec(s2_after["remaining_qty"]) == Decimal("2.250")
    assert s2_after["status"] == "OPEN"

    # Originating DO detail reflects returned quantities & is_returned
    do_refreshed = client.get(f"/api/v1/do/{do_data['id']}").json()["data"]
    ref_by_code = {i["item_code"]: i for i in do_refreshed["items"]}
    assert ref_by_code[inv["ast_code"]]["is_returned"] is True
    assert _dec(ref_by_code[inv["ast_code"]]["returned_qty"]) == Decimal("1.000")
    assert ref_by_code[inv["acc1_code"]]["is_returned"] is False
    assert _dec(ref_by_code[inv["acc1_code"]]["returned_qty"]) == Decimal("1.375")
    assert _dec(ref_by_code[inv["acc1_code"]]["remaining_returnable_qty"]) == Decimal("1.750")
    assert _dec(ref_by_code[inv["acc2_code"]]["returned_qty"]) == Decimal("2.250")

    # 2. CO FROM_SUPPLIER: receive 1 brand-new serialized asset unit + replenish existing s1 (+5.625) + create new stock row for acc2 (+10.000)
    pre_units_total = client.get("/api/v1/asset-units/summary").json()["data"]["total"]
    r_co_sup = client.post(
        "/api/v1/co",
        json={
            "source_type": "FROM_SUPPLIER",
            "supplier_name": "Gulf Dewatering Supply",
            "remarks": "New pump & hose shipment",
            "items": [
                {
                    "line_type": "ASSET",
                    "item_code": inv["ast_code"],
                    "serial_number": "ORD-CO1-NEW-U4",
                    "unit_label": "Unit 4 (Supplier)",
                    "notes": "Factory tested",
                },
                {
                    "line_type": "ACCESSORY",
                    "item_code": inv["acc1_code"],
                    "accessory_stock_id": s1["id"],
                    "qty": "5.625",
                },
                {
                    "line_type": "ACCESSORY",
                    "item_code": inv["acc2_code"],
                    "qty": "10.000",
                    "notes": "Fresh batch",
                },
            ],
        },
    )
    assert r_co_sup.status_code == 201, r_co_sup.text
    co_sup = r_co_sup.json()["data"]
    assert co_sup["co_number"] == "CO-002"
    assert co_sup["source_type"] == "FROM_SUPPLIER"
    assert co_sup["supplier_name"] == "Gulf Dewatering Supply"

    # Asset count & product live counts increased by +1
    post_units_total = client.get("/api/v1/asset-units/summary").json()["data"]["total"]
    assert post_units_total == pre_units_total + 1

    prod_ast = client.get(f"/api/v1/products/by-code/{inv['ast_code']}").json()["data"]
    assert prod_ast["active_units_count"] == 4
    assert prod_ast["available_units_count"] == 4

    # s1 total_qty: 12.500 + 5.625 = 18.125, out_pass = 1.750, remaining = 16.375
    s1_sup = client.get(f"/api/v1/accessory-stock/{s1['id']}").json()["data"]
    assert _dec(s1_sup["total_qty"]) == Decimal("18.125")
    assert _dec(s1_sup["remaining_qty"]) == Decimal("16.375")

    # acc2 now has 2 stock rows totaling 4.250 + 10.000 = 14.250 (remaining 2.250 + 10.000 = 12.250)
    prod_ac2 = client.get(f"/api/v1/products/by-code/{inv['acc2_code']}").json()["data"]
    assert prod_ac2["stock_rows_count"] == 2
    assert _dec(prod_ac2["stock_total_qty"]) == Decimal("14.250")
    assert _dec(prod_ac2["stock_remaining_qty"]) == Decimal("12.250")

    # Verify CO list, filter, detail, and summary
    co_sum = client.get("/api/v1/co/summary").json()["data"]
    assert co_sum["total_cos"] == 2
    assert co_sum["from_project_count"] == 1
    assert co_sum["from_supplier_count"] == 1
    assert co_sum["total_line_items"] == 6
    assert co_sum["collected_asset_lines"] == 2
    assert _dec(co_sum["total_collected_accessory_qty"]) == Decimal("19.250")

    r_co_filter = client.get("/api/v1/co", params={"source_type": "FROM_SUPPLIER", "supplier_name": "Gulf"})
    assert r_co_filter.status_code == 200
    assert r_co_filter.json()["meta"]["total"] == 1
    assert r_co_filter.json()["items"][0]["co_number"] == "CO-002"

    r_co_detail = client.get(f"/api/v1/co/{co_sup['id']}")
    assert r_co_detail.status_code == 200
    assert len(r_co_detail.json()["data"]["items"]) == 3


def test_do_and_co_atomic_rollbacks_on_edge_cases(client: TestClient) -> None:
    """Ensure failing item 2 in multi-item DO/CO carts rolls back 100% of item 1 mutations."""
    inv = _setup_isolated_orders_inventory(client, "RB1")
    u1, u2, u3, s1, s2 = inv["u1"], inv["u2"], inv["u3"], inv["s1"], inv["s2"]

    # First deliver u1 + 3.000 of s1 cleanly so we have a delivered baseline
    r_seed_do = client.post(
        "/api/v1/do",
        json={
            "destination_type": "TO_PROJECT",
            "project_code": "Ps020D",
            "items": [
                {"line_type": "ASSET", "item_code": inv["ast_code"], "asset_unit_id": u1["id"]},
                {
                    "line_type": "ACCESSORY",
                    "item_code": inv["acc1_code"],
                    "accessory_stock_id": s1["id"],
                    "qty": "3.000",
                },
            ],
        },
    )
    assert r_seed_do.status_code == 201
    seed_do_items = {i["item_code"]: i for i in r_seed_do.json()["data"]["items"]}
    do_item_s1_id = seed_do_items[inv["acc1_code"]]["id"]

    do_count_before = client.get("/api/v1/do/summary").json()["data"]["total_dos"]
    co_count_before = client.get("/api/v1/co/summary").json()["data"]["total_cos"]

    # 1. DO rollback: valid AVAILABLE u2 + insufficient stock s1 (qty 99.000 > 9.500) -> 409 INSUFFICIENT_STOCK
    assert_error(
        client.post(
            "/api/v1/do",
            json={
                "destination_type": "TO_PROJECT",
                "project_code": "Ps020D",
                "items": [
                    {"line_type": "ASSET", "item_code": inv["ast_code"], "asset_unit_id": u2["id"]},
                    {
                        "line_type": "ACCESSORY",
                        "item_code": inv["acc1_code"],
                        "accessory_stock_id": s1["id"],
                        "qty": "99.000",
                    },
                ],
            },
        ),
        status_code=409,
        error_code="INSUFFICIENT_STOCK",
    )
    assert client.get(f"/api/v1/asset-units/{u2['id']}").json()["data"]["status"] == "AVAILABLE"
    assert client.get("/api/v1/do/summary").json()["data"]["total_dos"] == do_count_before

    # 2. DO rollback: valid accessory s2 (1.000) + already DELIVERED u1 -> 409 UNIT_NOT_AVAILABLE
    assert_error(
        client.post(
            "/api/v1/do",
            json={
                "destination_type": "TO_SUPPLIER",
                "supplier_name": "Test Supplier",
                "items": [
                    {
                        "line_type": "ACCESSORY",
                        "item_code": inv["acc2_code"],
                        "accessory_stock_id": s2["id"],
                        "qty": "1.000",
                    },
                    {"line_type": "ASSET", "item_code": inv["ast_code"], "asset_unit_id": u1["id"]},
                ],
            },
        ),
        status_code=409,
        error_code="UNIT_NOT_AVAILABLE",
    )
    assert _dec(client.get(f"/api/v1/accessory-stock/{s2['id']}").json()["data"]["out_pass_qty"]) == Decimal("0.000")
    assert client.get("/api/v1/do/summary").json()["data"]["total_dos"] == do_count_before

    # 3. DO validation: duplicate target inside cart -> 422 VALIDATION_ERROR
    assert_error(
        client.post(
            "/api/v1/do",
            json={
                "destination_type": "TO_PROJECT",
                "project_code": "Ps020D",
                "items": [
                    {"line_type": "ASSET", "item_code": inv["ast_code"], "asset_unit_id": u2["id"]},
                    {"line_type": "ASSET", "item_code": inv["ast_code"], "asset_unit_id": u2["id"]},
                ],
            },
        ),
        status_code=422,
        error_code="VALIDATION_ERROR",
    )

    # 4. CO FROM_PROJECT rollback: valid return u1 + over-return qty > out_pass_qty (5.000 > 3.000) -> 409 INVALID_RETURN_QTY
    assert_error(
        client.post(
            "/api/v1/co",
            json={
                "source_type": "FROM_PROJECT",
                "project_code": "Ps020D",
                "items": [
                    {"line_type": "ASSET", "item_code": inv["ast_code"], "asset_unit_id": u1["id"]},
                    {
                        "line_type": "ACCESSORY",
                        "item_code": inv["acc1_code"],
                        "accessory_stock_id": s1["id"],
                        "delivery_order_item_id": do_item_s1_id,
                        "qty": "5.000",
                    },
                ],
            },
        ),
        status_code=409,
        error_code="INVALID_RETURN_QTY",
    )
    assert client.get(f"/api/v1/asset-units/{u1['id']}").json()["data"]["status"] == "DELIVERED"
    assert client.get("/api/v1/co/summary").json()["data"]["total_cos"] == co_count_before

    # 5. CO FROM_PROJECT rollback: valid return u1 + returning an already AVAILABLE unit u3 -> 409 UNIT_NOT_DELIVERED
    assert_error(
        client.post(
            "/api/v1/co",
            json={
                "source_type": "FROM_PROJECT",
                "project_code": "Ps020D",
                "items": [
                    {"line_type": "ASSET", "item_code": inv["ast_code"], "asset_unit_id": u1["id"]},
                    {"line_type": "ASSET", "item_code": inv["ast_code"], "asset_unit_id": u3["id"]},
                ],
            },
        ),
        status_code=409,
        error_code="UNIT_NOT_DELIVERED",
    )
    assert client.get(f"/api/v1/asset-units/{u1['id']}").json()["data"]["status"] == "DELIVERED"
    assert client.get("/api/v1/co/summary").json()["data"]["total_cos"] == co_count_before

    # 6. CO FROM_PROJECT rollback: out_pass_qty sufficient via 2nd DO, but exceeds DO line 1 qty -> 409 RETURN_EXCEEDS_DELIVERED_QTY
    r_second_do = client.post(
        "/api/v1/do",
        json={
            "destination_type": "TO_PROJECT",
            "project_code": "Ps020D",
            "items": [
                {
                    "line_type": "ACCESSORY",
                    "item_code": inv["acc1_code"],
                    "accessory_stock_id": s1["id"],
                    "qty": "4.000",
                }
            ],
        },
    )
    assert r_second_do.status_code == 201
    assert_error(
        client.post(
            "/api/v1/co",
            json={
                "source_type": "FROM_PROJECT",
                "project_code": "Ps020D",
                "items": [
                    {"line_type": "ASSET", "item_code": inv["ast_code"], "asset_unit_id": u1["id"]},
                    {
                        "line_type": "ACCESSORY",
                        "item_code": inv["acc1_code"],
                        "accessory_stock_id": s1["id"],
                        "delivery_order_item_id": do_item_s1_id,
                        "qty": "3.500",
                    },
                ],
            },
        ),
        status_code=409,
        error_code="RETURN_EXCEEDS_DELIVERED_QTY",
    )
    assert client.get(f"/api/v1/asset-units/{u1['id']}").json()["data"]["status"] == "DELIVERED"
    assert client.get("/api/v1/co/summary").json()["data"]["total_cos"] == co_count_before

    # 7. CO FROM_SUPPLIER rollback: valid stock receipt s2 (+5.000) + duplicate serial_number -> 409 DUPLICATE_BUSINESS_KEY
    assert_error(
        client.post(
            "/api/v1/co",
            json={
                "source_type": "FROM_SUPPLIER",
                "supplier_name": "Rollback Supplier",
                "items": [
                    {
                        "line_type": "ACCESSORY",
                        "item_code": inv["acc2_code"],
                        "accessory_stock_id": s2["id"],
                        "qty": "5.000",
                    },
                    {
                        "line_type": "ASSET",
                        "item_code": inv["ast_code"],
                        "serial_number": u1["serial_number"],
                    },
                ],
            },
        ),
        status_code=409,
        error_code="DUPLICATE_BUSINESS_KEY",
    )
    assert _dec(client.get(f"/api/v1/accessory-stock/{s2['id']}").json()["data"]["total_qty"]) == Decimal("4.250")
    assert client.get("/api/v1/co/summary").json()["data"]["total_cos"] == co_count_before
