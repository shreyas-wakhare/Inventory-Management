"""Repeatable Phase 3 API QA & Edge-Case Verification script for /api/v1/do & /api/v1/co.

Covers:
  1. Full PRE_RUN_BASELINE snapshot across PostgreSQL tables, balances, sequences, anchors,
     and all 5 live /summary endpoints + historical DO-070..DO-074 anchor check.
  2. End-to-end DO (`TO_PROJECT` & `TO_SUPPLIER`) mixed-cart dispatches with fractional
     Decimal(12, 3) precision, exact OPEN -> CLOSED exhaustion, and cross-endpoint sync.
  3. End-to-end CO (`FROM_PROJECT` & `FROM_SUPPLIER`) inbound collections:
     - FROM_PROJECT: asset DELIVERED -> AVAILABLE return, partial & full accessory returns,
       CLOSED -> OPEN reopen, and delivery_order_items return tracking.
     - FROM_SUPPLIER: brand-new serialized asset unit receipt + existing & new-lot accessory
       stock replenishment updating live /products quantities.
  4. 16 failing edge cases & multi-item cart atomic rollbacks (E1..E12 with sub-cases),
     capturing full telemetry BEFORE and AFTER every failure and asserting BEFORE == AFTER.
  5. Caller-owned `finally`-protected hard cleanup deleting ONLY temporary E2E records,
     restoring PostgreSQL sequences, and asserting PRE_RUN_BASELINE == AFTER_CLEANUP (0 diffs).

Usage (run from `backend/`):
  # In-process against FastAPI ASGI app (no external uvicorn server needed)
  python scripts/test_do_and_co_api.py --in-process

  # Against a live uvicorn server (default http://127.0.0.1:8000)
  python scripts/test_do_and_co_api.py --base-url http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
import sys
from typing import Any
from urllib.parse import quote
import uuid

import httpx
from sqlalchemy import text

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

QUANTIZE_3DP = Decimal("0.001")

TRACKED_TABLES: tuple[str, ...] = (
    "products",
    "asset_units",
    "accessory_stock",
    "delivery_orders",
    "delivery_order_items",
    "collection_orders",
    "collection_order_items",
)


def _dec(value: Any) -> Decimal:
    return Decimal(str(value)).quantize(QUANTIZE_3DP)


@dataclass(frozen=True)
class OrdersTelemetryTargets:
    """Entities monitored by capture_orders_telemetry() before and after every edge case."""

    do_ids: tuple[int, ...] = ()
    co_ids: tuple[int, ...] = ()
    item_codes: tuple[str, ...] = ()
    asset_unit_ids: tuple[int, ...] = ()
    accessory_stock_ids: tuple[int, ...] = ()


@dataclass
class EdgeCaseReport:
    name: str
    expected_status: int
    expected_error_code: str
    actual_status: int
    actual_error_code: str
    telemetry_equal: bool
    diffs: list[str] = field(default_factory=list)


@dataclass
class CreatedOrdersQaArtifacts:
    """Caller-owned cleanup registry updated immediately as each temporary resource is created."""

    run_tag: str = ""
    co_ids: list[int] = field(default_factory=list)
    do_ids: list[int] = field(default_factory=list)
    asset_unit_ids: list[int] = field(default_factory=list)
    accessory_stock_ids: list[int] = field(default_factory=list)
    product_ids: list[int] = field(default_factory=list)
    item_codes: list[str] = field(default_factory=list)


def diff_snapshots(
    before: dict[str, Any],
    after: dict[str, Any],
    prefix: str = "",
) -> list[str]:
    """Recursively compare two normalized snapshots and return human-readable diffs."""
    diffs: list[str] = []
    if type(before) is not type(after):
        return [f"{prefix}: type {type(before).__name__} != {type(after).__name__}"]
    if isinstance(before, dict):
        all_keys = sorted(set(before.keys()) | set(after.keys()), key=str)
        for key in all_keys:
            path = f"{prefix}.{key}" if prefix else str(key)
            if key not in before:
                diffs.append(f"{path}: added {after[key]!r}")
            elif key not in after:
                diffs.append(f"{path}: removed {before[key]!r}")
            else:
                diffs.extend(diff_snapshots(before[key], after[key], path))
    elif before != after:
        diffs.append(f"{prefix}: BEFORE={before!r} != AFTER={after!r}")
    return diffs


def capture_orders_telemetry(
    client: Any,
    targets: OrdersTelemetryTargets,
) -> dict[str, Any]:
    """Capture live telemetry across all 5 /summary endpoints and targeted DO/CO/inventory records."""
    summaries: dict[str, Any] = {}
    for key, path in (
        ("do_summary", "/api/v1/do/summary"),
        ("co_summary", "/api/v1/co/summary"),
        ("products_summary", "/api/v1/products/summary"),
        ("asset_units_summary", "/api/v1/asset-units/summary"),
        ("accessory_stock_summary", "/api/v1/accessory-stock/summary"),
    ):
        resp = client.get(path)
        assert resp.status_code == 200, f"GET {path} failed: {resp.status_code} {resp.text}"
        summaries[key] = resp.json()["data"]

    dos_map: dict[int, dict[str, Any]] = {}
    for do_id in targets.do_ids:
        r = client.get(f"/api/v1/do/{do_id}")
        assert r.status_code == 200, f"GET /api/v1/do/{do_id} failed: {r.status_code} {r.text}"
        d = r.json()["data"]
        dos_map[do_id] = {
            "do_number": d["do_number"],
            "items_count": d["items_count"],
            "total_qty": str(_dec(d["total_qty"])),
            "items": [
                {
                    "id": i["id"],
                    "qty": str(_dec(i["qty"])),
                    "returned_qty": str(_dec(i["returned_qty"])),
                    "is_returned": i["is_returned"],
                }
                for i in d["items"]
            ],
        }

    cos_map: dict[int, dict[str, Any]] = {}
    for co_id in targets.co_ids:
        r = client.get(f"/api/v1/co/{co_id}")
        assert r.status_code == 200, f"GET /api/v1/co/{co_id} failed: {r.status_code} {r.text}"
        d = r.json()["data"]
        cos_map[co_id] = {
            "co_number": d["co_number"],
            "items_count": d["items_count"],
            "total_qty": str(_dec(d["total_qty"])),
        }

    products_map: dict[str, dict[str, Any]] = {}
    for code in targets.item_codes:
        r = client.get(f"/api/v1/products/by-code/{quote(code, safe='')}")
        assert r.status_code == 200, f"GET /api/v1/products/by-code/{code} failed: {r.text}"
        d = r.json()["data"]
        products_map[code] = {
            "active_units_count": d["active_units_count"],
            "available_units_count": d["available_units_count"],
            "delivered_units_count": d["delivered_units_count"],
            "stock_rows_count": d["stock_rows_count"],
            "stock_total_qty": str(_dec(d["stock_total_qty"])),
            "stock_out_pass_qty": str(_dec(d["stock_out_pass_qty"])),
            "stock_remaining_qty": str(_dec(d["stock_remaining_qty"])),
        }

    units_map: dict[int, dict[str, Any]] = {}
    for uid in targets.asset_unit_ids:
        r = client.get(f"/api/v1/asset-units/{uid}")
        assert r.status_code == 200, f"GET /api/v1/asset-units/{uid} failed: {r.text}"
        d = r.json()["data"]
        units_map[uid] = {
            "serial_number": d["serial_number"],
            "status": d["status"],
            "current_collection_ref": d["current_collection_ref"],
            "is_active": d["is_active"],
        }

    stocks_map: dict[int, dict[str, Any]] = {}
    for sid in targets.accessory_stock_ids:
        r = client.get(f"/api/v1/accessory-stock/{sid}")
        assert r.status_code == 200, f"GET /api/v1/accessory-stock/{sid} failed: {r.text}"
        d = r.json()["data"]
        stocks_map[sid] = {
            "item_code": d["item_code"],
            "collection_ref": d["collection_ref"],
            "total_qty": str(_dec(d["total_qty"])),
            "out_pass_qty": str(_dec(d["out_pass_qty"])),
            "remaining_qty": str(_dec(d["remaining_qty"])),
            "status": d["status"],
            "is_active": d["is_active"],
        }

    return {
        **summaries,
        "delivery_orders": dos_map,
        "collection_orders": cos_map,
        "products": products_map,
        "asset_units": units_map,
        "accessory_stock": stocks_map,
    }


def assert_edge_case_with_telemetry(
    client: Any,
    *,
    name: str,
    targets: OrdersTelemetryTargets,
    expected_status: int,
    expected_error_code: str,
    action: Any,
) -> EdgeCaseReport:
    """Capture BEFORE telemetry, execute failing action, capture AFTER, assert BEFORE == AFTER."""
    before = capture_orders_telemetry(client, targets)
    response = action()
    after = capture_orders_telemetry(client, targets)

    body = response.json()
    actual_error_code = body.get("error", {}).get("error_code", "<missing>")
    diffs = diff_snapshots(before, after)

    report = EdgeCaseReport(
        name=name,
        expected_status=expected_status,
        expected_error_code=expected_error_code,
        actual_status=response.status_code,
        actual_error_code=actual_error_code,
        telemetry_equal=(len(diffs) == 0),
        diffs=diffs,
    )

    assert response.status_code == expected_status, (
        f"[{name}] Expected HTTP {expected_status}, got {response.status_code}: {response.text}"
    )
    assert actual_error_code == expected_error_code, (
        f"[{name}] Expected error_code={expected_error_code!r}, got {actual_error_code!r}: {body}"
    )
    assert not diffs, f"[{name}] Telemetry mutated on failed request!\n" + "\n".join(diffs)
    return report


def capture_full_db_and_api_baseline(client: Any) -> dict[str, Any]:
    """Capture complete PostgreSQL row counts, balances, sequences, anchors, and 5 summary APIs."""
    from database.session import engine

    api_summaries: dict[str, Any] = {}
    for key, endpoint in (
        ("do_summary", "/api/v1/do/summary"),
        ("co_summary", "/api/v1/co/summary"),
        ("products_summary", "/api/v1/products/summary"),
        ("asset_units_summary", "/api/v1/asset-units/summary"),
        ("accessory_stock_summary", "/api/v1/accessory-stock/summary"),
    ):
        resp = client.get(endpoint)
        assert resp.status_code == 200, f"Baseline GET {endpoint} failed: {resp.status_code} {resp.text}"
        api_summaries[key] = resp.json()["data"]

    with engine.connect() as conn:
        counts: dict[str, int] = {}
        sequences: dict[str, dict[str, Any]] = {}
        for tbl in TRACKED_TABLES:
            counts[tbl] = int(conn.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar_one())
            seq_row = conn.execute(
                text(f"SELECT last_value, is_called FROM {tbl}_id_seq")
            ).mappings().one()
            sequences[tbl] = {
                "last_value": int(seq_row["last_value"]),
                "is_called": bool(seq_row["is_called"]),
            }

        stock_totals = conn.execute(
            text(
                """
                SELECT
                    COALESCE(SUM(total_qty), 0) AS total_qty,
                    COALESCE(SUM(out_pass_qty), 0) AS out_pass_qty,
                    COALESCE(SUM(remaining_qty), 0) AS remaining_qty
                FROM accessory_stock
                """
            )
        ).mappings().one()

        unit_statuses = {
            row["status"]: int(row["cnt"])
            for row in conn.execute(
                text("SELECT status, COUNT(*) AS cnt FROM asset_units GROUP BY status ORDER BY status")
            ).mappings()
        }

        historical_dos = sorted(
            row["do_number"]
            for row in conn.execute(
                text(
                    "SELECT do_number FROM delivery_orders "
                    "WHERE do_number IN ('DO-070', 'DO-071', 'DO-072', 'DO-073', 'DO-074')"
                )
            ).mappings()
        )

        residual_e2e = {
            "delivery_orders": int(
                conn.execute(
                    text("SELECT COUNT(*) FROM delivery_orders WHERE do_number LIKE 'DO-E2E-%'")
                ).scalar_one()
            ),
            "collection_orders": int(
                conn.execute(
                    text("SELECT COUNT(*) FROM collection_orders WHERE co_number LIKE 'CO-E2E-%'")
                ).scalar_one()
            ),
            "products": int(
                conn.execute(
                    text("SELECT COUNT(*) FROM products WHERE item_code LIKE 'E2E-%'")
                ).scalar_one()
            ),
            "asset_units": int(
                conn.execute(
                    text("SELECT COUNT(*) FROM asset_units WHERE serial_number LIKE 'E2E-%'")
                ).scalar_one()
            ),
            "accessory_stock": int(
                conn.execute(
                    text("SELECT COUNT(*) FROM accessory_stock WHERE item_code LIKE 'E2E-%'")
                ).scalar_one()
            ),
        }

    return {
        "db_counts": counts,
        "db_sequences": sequences,
        "db_accessory_totals": {
            "total_qty": str(_dec(stock_totals["total_qty"])),
            "out_pass_qty": str(_dec(stock_totals["out_pass_qty"])),
            "remaining_qty": str(_dec(stock_totals["remaining_qty"])),
        },
        "db_unit_statuses": unit_statuses,
        "anchors": {
            "historical_dos": historical_dos,
        },
        "residual_e2e_rows": residual_e2e,
        "api_summaries": api_summaries,
    }


def cleanup_orders_qa_artifacts_hard(artifacts: CreatedOrdersQaArtifacts) -> None:
    """Delete ONLY temporary E2E DO/CO & test inventory records in FK-safe order and restore sequences."""
    from database.session import engine

    with engine.begin() as conn:
        if artifacts.co_ids:
            conn.execute(
                text(
                    "DELETE FROM collection_order_items WHERE collection_order_id = ANY(:cids)"
                ),
                {"cids": artifacts.co_ids},
            )
            conn.execute(
                text("DELETE FROM collection_orders WHERE id = ANY(:cids)"),
                {"cids": artifacts.co_ids},
            )
        if artifacts.do_ids:
            # Safety net in case a CO item referenced any test DO item
            conn.execute(
                text(
                    """
                    DELETE FROM collection_order_items
                    WHERE delivery_order_item_id IN (
                        SELECT id FROM delivery_order_items WHERE delivery_order_id = ANY(:dids)
                    )
                    """
                ),
                {"dids": artifacts.do_ids},
            )
            conn.execute(
                text(
                    "DELETE FROM delivery_order_items WHERE delivery_order_id = ANY(:dids)"
                ),
                {"dids": artifacts.do_ids},
            )
            conn.execute(
                text("DELETE FROM delivery_orders WHERE id = ANY(:dids)"),
                {"dids": artifacts.do_ids},
            )
        if artifacts.asset_unit_ids:
            conn.execute(
                text("DELETE FROM asset_units WHERE id = ANY(:uids)"),
                {"uids": artifacts.asset_unit_ids},
            )
        if artifacts.accessory_stock_ids:
            conn.execute(
                text("DELETE FROM accessory_stock WHERE id = ANY(:sids)"),
                {"sids": artifacts.accessory_stock_ids},
            )
        if artifacts.item_codes:
            # Safety net for any dynamically created supplier stock/unit rows on test item_codes
            conn.execute(
                text("DELETE FROM asset_units WHERE item_code = ANY(:codes)"),
                {"codes": artifacts.item_codes},
            )
            conn.execute(
                text("DELETE FROM accessory_stock WHERE item_code = ANY(:codes)"),
                {"codes": artifacts.item_codes},
            )
        if artifacts.product_ids:
            conn.execute(
                text("DELETE FROM products WHERE id = ANY(:pids)"),
                {"pids": artifacts.product_ids},
            )

        for tbl in TRACKED_TABLES:
            conn.execute(
                text(
                    f"""
                    SELECT setval(
                        pg_get_serial_sequence('{tbl}', 'id'),
                        COALESCE((SELECT MAX(id) FROM {tbl}), 1),
                        (SELECT COUNT(*) > 0 FROM {tbl})
                    )
                    """
                )
            )


def run_do_co_qa_suite(
    client: Any,
    *,
    verbose: bool = True,
    artifacts: CreatedOrdersQaArtifacts | None = None,
) -> tuple[list[str], list[EdgeCaseReport], CreatedOrdersQaArtifacts]:
    """Execute full Phase 3 DO & CO QA suite, returning logs, edge reports, and artifact registry."""
    run_tag = uuid.uuid4().hex[:6].upper()
    if artifacts is None:
        artifacts = CreatedOrdersQaArtifacts(run_tag=run_tag)
    else:
        artifacts.run_tag = run_tag

    scenario_logs: list[str] = []
    edge_reports: list[EdgeCaseReport] = []

    def log(msg: str) -> None:
        scenario_logs.append(msg)
        if verbose:
            print(msg)

    # ------------------------------------------------------------------
    # 1. Health & Historical DO-070..DO-074 Anchor Check
    # ------------------------------------------------------------------
    health = client.get("/health")
    assert health.status_code == 200 and health.json()["database"] == "connected"

    do_sum_0 = client.get("/api/v1/do/summary").json()["data"]
    assert do_sum_0["to_project_count"] >= 5
    assert do_sum_0["total_line_items"] >= 11

    do_list_0 = client.get("/api/v1/do", params={"destination_type": "TO_PROJECT", "limit": 50})
    assert do_list_0.status_code == 200
    hist_by_ref = {d["do_number"]: d for d in do_list_0.json()["items"]}
    assert {"DO-070", "DO-071", "DO-072", "DO-073", "DO-074"}.issubset(hist_by_ref.keys())
    do70_detail = client.get(f"/api/v1/do/{hist_by_ref['DO-070']['id']}").json()["data"]
    assert do70_detail["items"][0]["serial_number"] == "X-630BFM-01H"
    log(
        f"[PASS] 1. Historical DO Anchors: DO-070..DO-074 verified "
        f"(to_project_count={do_sum_0['to_project_count']}, total_line_items={do_sum_0['total_line_items']})"
    )

    # ------------------------------------------------------------------
    # Setup Isolated E2E Inventory (Products, Asset Units, Accessory Stock)
    # ------------------------------------------------------------------
    ast_code = f"E2E-{run_tag}-AST"
    acc1_code = f"E2E-{run_tag}-AC1"
    acc2_code = f"E2E-{run_tag}-AC2"
    acc3_code = f"E2E-{run_tag}-AC3"

    r_ast = client.post(
        "/api/v1/products",
        json={
            "item_code": ast_code,
            "description": f"E2E Dewatering Pump {run_tag}",
            "product_type": "Asset",
            "uom": "Unit",
            "category": "Pump",
            "initial_units": [
                {"serial_number": f"E2E-{run_tag}-U1", "unit_label": "Pump 1", "status": "AVAILABLE"},
                {"serial_number": f"E2E-{run_tag}-U2", "unit_label": "Pump 2", "status": "AVAILABLE"},
                {"serial_number": f"E2E-{run_tag}-U3", "unit_label": "Pump 3", "status": "AVAILABLE"},
                {"serial_number": f"E2E-{run_tag}-U4", "unit_label": "Pump 4 (Inactive)", "status": "AVAILABLE"},
            ],
        },
    )
    assert r_ast.status_code == 201, r_ast.text
    artifacts.product_ids.append(r_ast.json()["data"]["id"])
    artifacts.item_codes.append(ast_code)

    units_by_sn = {
        u["serial_number"]: u
        for u in client.get("/api/v1/asset-units", params={"item_code": ast_code}).json()["items"]
    }
    u1 = units_by_sn[f"E2E-{run_tag}-U1"]
    u2 = units_by_sn[f"E2E-{run_tag}-U2"]
    u3 = units_by_sn[f"E2E-{run_tag}-U3"]
    u4_inact = units_by_sn[f"E2E-{run_tag}-U4"]
    artifacts.asset_unit_ids.extend([u1["id"], u2["id"], u3["id"], u4_inact["id"]])
    assert client.delete(f"/api/v1/asset-units/{u4_inact['id']}").status_code == 200

    r_ac1 = client.post(
        "/api/v1/products",
        json={
            "item_code": acc1_code,
            "description": f"E2E Discharge Hose {run_tag}",
            "product_type": "Accessories",
            "uom": "Mtr",
            "initial_stock": {
                "collection_ref": f"CO-E2E-{run_tag}-1",
                "total_qty": "12.500",
                "out_pass_qty": "0.000",
                "status": "OPEN",
            },
        },
    )
    assert r_ac1.status_code == 201, r_ac1.text
    artifacts.product_ids.append(r_ac1.json()["data"]["id"])
    artifacts.item_codes.append(acc1_code)
    s1 = client.get("/api/v1/accessory-stock", params={"item_code": acc1_code}).json()["items"][0]
    artifacts.accessory_stock_ids.append(s1["id"])

    r_ac2 = client.post(
        "/api/v1/products",
        json={
            "item_code": acc2_code,
            "description": f"E2E Coupling Kit {run_tag}",
            "product_type": "Accessories",
            "uom": "Pcs",
            "initial_stock": {
                "collection_ref": f"CO-E2E-{run_tag}-2",
                "total_qty": "4.250",
                "out_pass_qty": "0.000",
                "status": "OPEN",
            },
        },
    )
    assert r_ac2.status_code == 201, r_ac2.text
    artifacts.product_ids.append(r_ac2.json()["data"]["id"])
    artifacts.item_codes.append(acc2_code)
    s2 = client.get("/api/v1/accessory-stock", params={"item_code": acc2_code}).json()["items"][0]
    artifacts.accessory_stock_ids.append(s2["id"])

    r_ac3 = client.post(
        "/api/v1/products",
        json={
            "item_code": acc3_code,
            "description": f"E2E Inactive Stock {run_tag}",
            "product_type": "Accessories",
            "uom": "Pcs",
            "initial_stock": {
                "collection_ref": f"CO-E2E-{run_tag}-3",
                "total_qty": "5.000",
                "out_pass_qty": "0.000",
                "status": "OPEN",
            },
        },
    )
    assert r_ac3.status_code == 201, r_ac3.text
    artifacts.product_ids.append(r_ac3.json()["data"]["id"])
    artifacts.item_codes.append(acc3_code)
    s3_inact = client.get("/api/v1/accessory-stock", params={"item_code": acc3_code}).json()["items"][0]
    artifacts.accessory_stock_ids.append(s3_inact["id"])
    assert client.delete(f"/api/v1/accessory-stock/{s3_inact['id']}").status_code == 200

    # ------------------------------------------------------------------
    # 2. End-to-End DO (`TO_PROJECT` & `TO_SUPPLIER`) + Cross-Endpoint Sync
    # ------------------------------------------------------------------
    do_proj_num = f"DO-E2E-{run_tag}-P1"
    r_do_proj = client.post(
        "/api/v1/do",
        json={
            "do_number": do_proj_num,
            "destination_type": "TO_PROJECT",
            "project_code": f"PsE2E{run_tag}",
            "project_name": f"E2E Project Site {run_tag}",
            "remarks": f"E2E mixed cart DO to project ({run_tag})",
            "created_by": "qa.runner",
            "items": [
                {"line_type": "ASSET", "item_code": ast_code, "asset_unit_id": u1["id"]},
                {
                    "line_type": "ACCESSORY",
                    "item_code": acc1_code,
                    "accessory_stock_id": s1["id"],
                    "qty": "3.125",
                },
                {
                    "line_type": "ACCESSORY",
                    "item_code": acc2_code,
                    "accessory_stock_id": s2["id"],
                    "qty": "4.250",
                },
            ],
        },
    )
    assert r_do_proj.status_code == 201, r_do_proj.text
    do_proj = r_do_proj.json()["data"]
    artifacts.do_ids.append(do_proj["id"])
    do_proj_items = {i["item_code"]: i for i in do_proj["items"]}
    do_item_u1 = do_proj_items[ast_code]
    do_item_s1 = do_proj_items[acc1_code]
    do_item_s2 = do_proj_items[acc2_code]

    # Verify cross-endpoint live sync after DO -> TO_PROJECT
    u1_now = client.get(f"/api/v1/asset-units/{u1['id']}").json()["data"]
    assert u1_now["status"] == "DELIVERED"
    assert u1_now["current_collection_ref"] == f"PsE2E{run_tag}"

    s1_now = client.get(f"/api/v1/accessory-stock/{s1['id']}").json()["data"]
    assert _dec(s1_now["out_pass_qty"]) == Decimal("3.125")
    assert _dec(s1_now["remaining_qty"]) == Decimal("9.375")
    assert s1_now["status"] == "OPEN"

    s2_now = client.get(f"/api/v1/accessory-stock/{s2['id']}").json()["data"]
    assert _dec(s2_now["out_pass_qty"]) == Decimal("4.250")
    assert _dec(s2_now["remaining_qty"]) == Decimal("0.000")
    assert s2_now["status"] == "CLOSED"

    prod_ast_now = client.get(f"/api/v1/products/by-code/{ast_code}").json()["data"]
    assert prod_ast_now["available_units_count"] == 2
    assert prod_ast_now["delivered_units_count"] == 1
    prod_ac1_now = client.get(f"/api/v1/products/by-code/{acc1_code}").json()["data"]
    assert _dec(prod_ac1_now["stock_out_pass_qty"]) == Decimal("3.125")
    assert _dec(prod_ac1_now["stock_remaining_qty"]) == Decimal("9.375")

    # DO -> TO_SUPPLIER
    do_sup_num = f"DO-E2E-{run_tag}-S1"
    r_do_sup = client.post(
        "/api/v1/do",
        json={
            "do_number": do_sup_num,
            "destination_type": "TO_SUPPLIER",
            "supplier_name": "E2E-SUPPLIER-ALPHA",
            "remarks": f"E2E supplier dispatch ({run_tag})",
            "items": [
                {"line_type": "ASSET", "item_code": ast_code, "asset_unit_id": u2["id"]},
                {
                    "line_type": "ACCESSORY",
                    "item_code": acc1_code,
                    "accessory_stock_id": s1["id"],
                    "qty": "2.000",
                },
            ],
        },
    )
    assert r_do_sup.status_code == 201, r_do_sup.text
    do_sup = r_do_sup.json()["data"]
    artifacts.do_ids.append(do_sup["id"])
    assert do_sup["destination_type"] == "TO_SUPPLIER"

    u2_now = client.get(f"/api/v1/asset-units/{u2['id']}").json()["data"]
    assert u2_now["status"] == "DELIVERED"
    assert u2_now["current_collection_ref"] == "E2E-SUPPLIER-ALPHA"

    s1_after_sup = client.get(f"/api/v1/accessory-stock/{s1['id']}").json()["data"]
    assert _dec(s1_after_sup["out_pass_qty"]) == Decimal("5.125")
    assert _dec(s1_after_sup["remaining_qty"]) == Decimal("7.375")

    log(
        f"[PASS] 2. DO End-to-End ({do_proj_num} TO_PROJECT & {do_sup_num} TO_SUPPLIER): "
        "assets->DELIVERED, AC1 12.500->7.375 OPEN, AC2 4.250->0.000 CLOSED"
    )

    # ------------------------------------------------------------------
    # 3. End-to-End CO (`FROM_PROJECT` & `FROM_SUPPLIER`) + Cross-Endpoint Sync
    # ------------------------------------------------------------------
    # CO -> FROM_PROJECT: return u1 (linked to do_item_u1), partial return s1 (1.125 of 3.125),
    # and full return s2 (4.250 -> reopens CLOSED -> OPEN)
    co_proj_num = f"CO-E2E-{run_tag}-P1"
    r_co_proj = client.post(
        "/api/v1/co",
        json={
            "co_number": co_proj_num,
            "source_type": "FROM_PROJECT",
            "project_code": f"PsE2E{run_tag}",
            "project_name": f"E2E Project Site {run_tag}",
            "remarks": f"E2E project return ({run_tag})",
            "items": [
                {
                    "line_type": "ASSET",
                    "item_code": ast_code,
                    "asset_unit_id": u1["id"],
                    "delivery_order_item_id": do_item_u1["id"],
                },
                {
                    "line_type": "ACCESSORY",
                    "item_code": acc1_code,
                    "accessory_stock_id": s1["id"],
                    "delivery_order_item_id": do_item_s1["id"],
                    "qty": "1.125",
                },
                {
                    "line_type": "ACCESSORY",
                    "item_code": acc2_code,
                    "accessory_stock_id": s2["id"],
                    "delivery_order_item_id": do_item_s2["id"],
                    "qty": "4.250",
                },
            ],
        },
    )
    assert r_co_proj.status_code == 201, r_co_proj.text
    co_proj = r_co_proj.json()["data"]
    artifacts.co_ids.append(co_proj["id"])

    # Verify asset returned to AVAILABLE + current_collection_ref cleared
    u1_ret = client.get(f"/api/v1/asset-units/{u1['id']}").json()["data"]
    assert u1_ret["status"] == "AVAILABLE"
    assert u1_ret["current_collection_ref"] is None

    # Verify stock balances & CLOSED -> OPEN reopen on s2
    s1_ret = client.get(f"/api/v1/accessory-stock/{s1['id']}").json()["data"]
    assert _dec(s1_ret["out_pass_qty"]) == Decimal("4.000")
    assert _dec(s1_ret["remaining_qty"]) == Decimal("8.500")

    s2_ret = client.get(f"/api/v1/accessory-stock/{s2['id']}").json()["data"]
    assert _dec(s2_ret["out_pass_qty"]) == Decimal("0.000")
    assert _dec(s2_ret["remaining_qty"]) == Decimal("4.250")
    assert s2_ret["status"] == "OPEN"

    # Verify delivery_order_items updated cleanly
    do_proj_refreshed = client.get(f"/api/v1/do/{do_proj['id']}").json()["data"]
    do_ref_by_code = {i["item_code"]: i for i in do_proj_refreshed["items"]}
    assert do_ref_by_code[ast_code]["is_returned"] is True
    assert _dec(do_ref_by_code[ast_code]["returned_qty"]) == Decimal("1.000")
    assert do_ref_by_code[acc1_code]["is_returned"] is False
    assert _dec(do_ref_by_code[acc1_code]["returned_qty"]) == Decimal("1.125")
    assert do_ref_by_code[acc2_code]["is_returned"] is True
    assert _dec(do_ref_by_code[acc2_code]["returned_qty"]) == Decimal("4.250")

    # CO -> FROM_SUPPLIER: create new serialized unit E2E-SN-001-<tag>, replenish s1 (+5.500),
    # and create brand-new lot on acc2 (+7.375)
    pre_units_total = client.get("/api/v1/asset-units/summary").json()["data"]["total"]
    new_sn = f"E2E-SN-001-{run_tag}"
    co_sup_num = f"CO-E2E-{run_tag}-S1"
    r_co_sup = client.post(
        "/api/v1/co",
        json={
            "co_number": co_sup_num,
            "source_type": "FROM_SUPPLIER",
            "supplier_name": "E2E-SUPPLIER-BETA",
            "remarks": f"E2E supplier receipt ({run_tag})",
            "items": [
                {
                    "line_type": "ASSET",
                    "item_code": ast_code,
                    "serial_number": new_sn,
                    "unit_label": "Supplier New Pump",
                },
                {
                    "line_type": "ACCESSORY",
                    "item_code": acc1_code,
                    "accessory_stock_id": s1["id"],
                    "qty": "5.500",
                },
                {
                    "line_type": "ACCESSORY",
                    "item_code": acc2_code,
                    "collection_ref": f"CO-E2E-{run_tag}-NEW",
                    "qty": "7.375",
                },
            ],
        },
    )
    assert r_co_sup.status_code == 201, r_co_sup.text
    co_sup = r_co_sup.json()["data"]
    artifacts.co_ids.append(co_sup["id"])

    # Register newly created unit & stock lot in cleanup registry immediately
    co_sup_by_code = {i["item_code"]: i for i in co_sup["items"]}
    new_unit_id = co_sup_by_code[ast_code]["asset_unit_id"]
    new_stock_id = co_sup_by_code[acc2_code]["accessory_stock_id"]
    assert new_unit_id is not None and new_stock_id is not None
    artifacts.asset_unit_ids.append(new_unit_id)
    artifacts.accessory_stock_ids.append(new_stock_id)

    post_units_total = client.get("/api/v1/asset-units/summary").json()["data"]["total"]
    assert post_units_total == pre_units_total + 1

    prod_ast_sup = client.get(f"/api/v1/products/by-code/{ast_code}").json()["data"]
    assert prod_ast_sup["active_units_count"] == 4
    assert prod_ast_sup["available_units_count"] == 3

    s1_sup = client.get(f"/api/v1/accessory-stock/{s1['id']}").json()["data"]
    assert _dec(s1_sup["total_qty"]) == Decimal("18.000")
    assert _dec(s1_sup["remaining_qty"]) == Decimal("14.000")

    prod_ac2_sup = client.get(f"/api/v1/products/by-code/{acc2_code}").json()["data"]
    assert prod_ac2_sup["stock_rows_count"] == 2
    assert _dec(prod_ac2_sup["stock_total_qty"]) == Decimal("11.625")
    assert _dec(prod_ac2_sup["stock_remaining_qty"]) == Decimal("11.625")

    log(
        f"[PASS] 3. CO End-to-End ({co_proj_num} FROM_PROJECT & {co_sup_num} FROM_SUPPLIER): "
        f"u1->AVAILABLE, AC2 reopened CLOSED->OPEN, new unit {new_sn} & stock lots verified"
    )

    # Re-deliver u1 via a fresh DO so we can explicitly test E8 (returning an already-returned DO asset line while unit is DELIVERED)
    do_redeliv_num = f"DO-E2E-{run_tag}-P2"
    r_do_redeliv = client.post(
        "/api/v1/do",
        json={
            "do_number": do_redeliv_num,
            "destination_type": "TO_PROJECT",
            "project_code": f"PsE2E{run_tag}",
            "items": [
                {"line_type": "ASSET", "item_code": ast_code, "asset_unit_id": u1["id"]},
            ],
        },
    )
    assert r_do_redeliv.status_code == 201, r_do_redeliv.text
    do_redeliv = r_do_redeliv.json()["data"]
    artifacts.do_ids.append(do_redeliv["id"])

    # ------------------------------------------------------------------
    # 4. Edge Cases & Atomic Rollbacks with Mandatory BEFORE == AFTER Diffs
    # ------------------------------------------------------------------
    targets = OrdersTelemetryTargets(
        do_ids=(do_proj["id"], do_sup["id"], do_redeliv["id"]),
        co_ids=(co_proj["id"], co_sup["id"]),
        item_codes=(ast_code, acc1_code, acc2_code, acc3_code),
        asset_unit_ids=(u1["id"], u2["id"], u3["id"], u4_inact["id"], new_unit_id),
        accessory_stock_ids=(s1["id"], s2["id"], s3_inact["id"], new_stock_id),
    )

    # E1: DO valid accessory + already DELIVERED unit u2 -> 409 UNIT_NOT_AVAILABLE
    edge_reports.append(
        assert_edge_case_with_telemetry(
            client,
            name="E1_do_valid_accessory_plus_already_delivered_unit",
            targets=targets,
            expected_status=409,
            expected_error_code="UNIT_NOT_AVAILABLE",
            action=lambda: client.post(
                "/api/v1/do",
                json={
                    "do_number": f"DO-E2E-{run_tag}-E1",
                    "destination_type": "TO_PROJECT",
                    "project_code": f"PsE2E{run_tag}",
                    "items": [
                        {
                            "line_type": "ACCESSORY",
                            "item_code": acc1_code,
                            "accessory_stock_id": s1["id"],
                            "qty": "1.000",
                        },
                        {"line_type": "ASSET", "item_code": ast_code, "asset_unit_id": u2["id"]},
                    ],
                },
            ),
        )
    )

    # E2: DO valid AVAILABLE unit u3 + accessory qty > remaining_qty -> 409 INSUFFICIENT_STOCK
    edge_reports.append(
        assert_edge_case_with_telemetry(
            client,
            name="E2_do_valid_asset_plus_insufficient_stock",
            targets=targets,
            expected_status=409,
            expected_error_code="INSUFFICIENT_STOCK",
            action=lambda: client.post(
                "/api/v1/do",
                json={
                    "do_number": f"DO-E2E-{run_tag}-E2",
                    "destination_type": "TO_PROJECT",
                    "project_code": f"PsE2E{run_tag}",
                    "items": [
                        {"line_type": "ASSET", "item_code": ast_code, "asset_unit_id": u3["id"]},
                        {
                            "line_type": "ACCESSORY",
                            "item_code": acc1_code,
                            "accessory_stock_id": s1["id"],
                            "qty": "999.000",
                        },
                    ],
                },
            ),
        )
    )

    # E3a: DO valid accessory + inactive asset unit u4_inact -> 409 UNIT_INACTIVE
    edge_reports.append(
        assert_edge_case_with_telemetry(
            client,
            name="E3a_do_valid_accessory_plus_inactive_asset_unit",
            targets=targets,
            expected_status=409,
            expected_error_code="UNIT_INACTIVE",
            action=lambda: client.post(
                "/api/v1/do",
                json={
                    "do_number": f"DO-E2E-{run_tag}-E3A",
                    "destination_type": "TO_PROJECT",
                    "project_code": f"PsE2E{run_tag}",
                    "items": [
                        {
                            "line_type": "ACCESSORY",
                            "item_code": acc1_code,
                            "accessory_stock_id": s1["id"],
                            "qty": "1.000",
                        },
                        {
                            "line_type": "ASSET",
                            "item_code": ast_code,
                            "asset_unit_id": u4_inact["id"],
                        },
                    ],
                },
            ),
        )
    )

    # E3b: DO valid asset u3 + inactive accessory stock s3_inact -> 409 STOCK_INACTIVE
    edge_reports.append(
        assert_edge_case_with_telemetry(
            client,
            name="E3b_do_valid_asset_plus_inactive_accessory_stock",
            targets=targets,
            expected_status=409,
            expected_error_code="STOCK_INACTIVE",
            action=lambda: client.post(
                "/api/v1/do",
                json={
                    "do_number": f"DO-E2E-{run_tag}-E3B",
                    "destination_type": "TO_PROJECT",
                    "project_code": f"PsE2E{run_tag}",
                    "items": [
                        {"line_type": "ASSET", "item_code": ast_code, "asset_unit_id": u3["id"]},
                        {
                            "line_type": "ACCESSORY",
                            "item_code": acc3_code,
                            "accessory_stock_id": s3_inact["id"],
                            "qty": "1.000",
                        },
                    ],
                },
            ),
        )
    )

    # E4: DO duplicate do_number -> 409 DUPLICATE_BUSINESS_KEY
    edge_reports.append(
        assert_edge_case_with_telemetry(
            client,
            name="E4_do_duplicate_do_number",
            targets=targets,
            expected_status=409,
            expected_error_code="DUPLICATE_BUSINESS_KEY",
            action=lambda: client.post(
                "/api/v1/do",
                json={
                    "do_number": do_proj_num,
                    "destination_type": "TO_PROJECT",
                    "project_code": f"PsE2E{run_tag}",
                    "items": [
                        {"line_type": "ASSET", "item_code": ast_code, "asset_unit_id": u3["id"]}
                    ],
                },
            ),
        )
    )

    # E5a: DO missing project_code for TO_PROJECT -> 422 VALIDATION_ERROR
    edge_reports.append(
        assert_edge_case_with_telemetry(
            client,
            name="E5a_do_missing_project_code_for_to_project",
            targets=targets,
            expected_status=422,
            expected_error_code="VALIDATION_ERROR",
            action=lambda: client.post(
                "/api/v1/do",
                json={
                    "destination_type": "TO_PROJECT",
                    "items": [
                        {"line_type": "ASSET", "item_code": ast_code, "asset_unit_id": u3["id"]}
                    ],
                },
            ),
        )
    )

    # E5b: DO missing supplier_name for TO_SUPPLIER -> 422 VALIDATION_ERROR
    edge_reports.append(
        assert_edge_case_with_telemetry(
            client,
            name="E5b_do_missing_supplier_name_for_to_supplier",
            targets=targets,
            expected_status=422,
            expected_error_code="VALIDATION_ERROR",
            action=lambda: client.post(
                "/api/v1/do",
                json={
                    "destination_type": "TO_SUPPLIER",
                    "items": [
                        {"line_type": "ASSET", "item_code": ast_code, "asset_unit_id": u3["id"]}
                    ],
                },
            ),
        )
    )

    # E6a: DO duplicate asset_unit_id in same cart -> 422 VALIDATION_ERROR
    edge_reports.append(
        assert_edge_case_with_telemetry(
            client,
            name="E6a_do_duplicate_asset_unit_in_cart",
            targets=targets,
            expected_status=422,
            expected_error_code="VALIDATION_ERROR",
            action=lambda: client.post(
                "/api/v1/do",
                json={
                    "destination_type": "TO_PROJECT",
                    "project_code": f"PsE2E{run_tag}",
                    "items": [
                        {"line_type": "ASSET", "item_code": ast_code, "asset_unit_id": u3["id"]},
                        {"line_type": "ASSET", "item_code": ast_code, "asset_unit_id": u3["id"]},
                    ],
                },
            ),
        )
    )

    # E6b: DO duplicate accessory_stock_id in same cart -> 422 VALIDATION_ERROR
    edge_reports.append(
        assert_edge_case_with_telemetry(
            client,
            name="E6b_do_duplicate_accessory_stock_in_cart",
            targets=targets,
            expected_status=422,
            expected_error_code="VALIDATION_ERROR",
            action=lambda: client.post(
                "/api/v1/do",
                json={
                    "destination_type": "TO_PROJECT",
                    "project_code": f"PsE2E{run_tag}",
                    "items": [
                        {
                            "line_type": "ACCESSORY",
                            "item_code": acc1_code,
                            "accessory_stock_id": s1["id"],
                            "qty": "1.000",
                        },
                        {
                            "line_type": "ACCESSORY",
                            "item_code": acc1_code,
                            "accessory_stock_id": s1["id"],
                            "qty": "1.000",
                        },
                    ],
                },
            ),
        )
    )

    # E7: CO FROM_PROJECT valid return u2 + already AVAILABLE asset unit u3 -> 409 UNIT_NOT_DELIVERED
    edge_reports.append(
        assert_edge_case_with_telemetry(
            client,
            name="E7_co_from_project_on_available_asset_unit",
            targets=targets,
            expected_status=409,
            expected_error_code="UNIT_NOT_DELIVERED",
            action=lambda: client.post(
                "/api/v1/co",
                json={
                    "co_number": f"CO-E2E-{run_tag}-E7",
                    "source_type": "FROM_PROJECT",
                    "project_code": f"PsE2E{run_tag}",
                    "items": [
                        {"line_type": "ASSET", "item_code": ast_code, "asset_unit_id": u2["id"]},
                        {"line_type": "ASSET", "item_code": ast_code, "asset_unit_id": u3["id"]},
                    ],
                },
            ),
        )
    )

    # E8: CO FROM_PROJECT valid accessory return + already-returned DO asset line (do_item_u1) -> 409 ALREADY_RETURNED
    edge_reports.append(
        assert_edge_case_with_telemetry(
            client,
            name="E8_co_from_project_already_returned_do_asset_line",
            targets=targets,
            expected_status=409,
            expected_error_code="ALREADY_RETURNED",
            action=lambda: client.post(
                "/api/v1/co",
                json={
                    "co_number": f"CO-E2E-{run_tag}-E8",
                    "source_type": "FROM_PROJECT",
                    "project_code": f"PsE2E{run_tag}",
                    "items": [
                        {
                            "line_type": "ACCESSORY",
                            "item_code": acc1_code,
                            "accessory_stock_id": s1["id"],
                            "qty": "1.000",
                        },
                        {
                            "line_type": "ASSET",
                            "item_code": ast_code,
                            "asset_unit_id": u1["id"],
                            "delivery_order_item_id": do_item_u1["id"],
                        },
                    ],
                },
            ),
        )
    )

    # E9a: CO FROM_PROJECT valid unit return u2 + accessory qty > out_pass_qty (5.000 > 4.000) -> 409 INVALID_RETURN_QTY
    edge_reports.append(
        assert_edge_case_with_telemetry(
            client,
            name="E9a_co_from_project_exceeds_stock_out_pass_qty",
            targets=targets,
            expected_status=409,
            expected_error_code="INVALID_RETURN_QTY",
            action=lambda: client.post(
                "/api/v1/co",
                json={
                    "co_number": f"CO-E2E-{run_tag}-E9A",
                    "source_type": "FROM_PROJECT",
                    "project_code": f"PsE2E{run_tag}",
                    "items": [
                        {"line_type": "ASSET", "item_code": ast_code, "asset_unit_id": u2["id"]},
                        {
                            "line_type": "ACCESSORY",
                            "item_code": acc1_code,
                            "accessory_stock_id": s1["id"],
                            "qty": "5.000",
                        },
                    ],
                },
            ),
        )
    )

    # E9b: CO FROM_PROJECT valid unit return u2 + accessory qty <= out_pass (2.500 <= 4.000)
    # but exceeding DO line remaining returnable (3.125 - 1.125 = 2.000) -> 409 RETURN_EXCEEDS_DELIVERED_QTY
    edge_reports.append(
        assert_edge_case_with_telemetry(
            client,
            name="E9b_co_from_project_exceeds_do_line_returnable",
            targets=targets,
            expected_status=409,
            expected_error_code="RETURN_EXCEEDS_DELIVERED_QTY",
            action=lambda: client.post(
                "/api/v1/co",
                json={
                    "co_number": f"CO-E2E-{run_tag}-E9B",
                    "source_type": "FROM_PROJECT",
                    "project_code": f"PsE2E{run_tag}",
                    "items": [
                        {"line_type": "ASSET", "item_code": ast_code, "asset_unit_id": u2["id"]},
                        {
                            "line_type": "ACCESSORY",
                            "item_code": acc1_code,
                            "accessory_stock_id": s1["id"],
                            "delivery_order_item_id": do_item_s1["id"],
                            "qty": "2.500",
                        },
                    ],
                },
            ),
        )
    )

    # E10: CO FROM_SUPPLIER valid stock receipt + duplicate serial_number -> 409 DUPLICATE_BUSINESS_KEY
    edge_reports.append(
        assert_edge_case_with_telemetry(
            client,
            name="E10_co_from_supplier_duplicate_serial_number",
            targets=targets,
            expected_status=409,
            expected_error_code="DUPLICATE_BUSINESS_KEY",
            action=lambda: client.post(
                "/api/v1/co",
                json={
                    "co_number": f"CO-E2E-{run_tag}-E10",
                    "source_type": "FROM_SUPPLIER",
                    "supplier_name": "E2E-SUPPLIER-BETA",
                    "items": [
                        {
                            "line_type": "ACCESSORY",
                            "item_code": acc1_code,
                            "accessory_stock_id": s1["id"],
                            "qty": "3.000",
                        },
                        {
                            "line_type": "ASSET",
                            "item_code": ast_code,
                            "serial_number": new_sn,
                        },
                    ],
                },
            ),
        )
    )

    # E11: CO mismatched item_code vs target accessory stock -> 422 DOMAIN_VALIDATION_ERROR
    edge_reports.append(
        assert_edge_case_with_telemetry(
            client,
            name="E11_co_mismatched_item_code_on_target_stock",
            targets=targets,
            expected_status=422,
            expected_error_code="DOMAIN_VALIDATION_ERROR",
            action=lambda: client.post(
                "/api/v1/co",
                json={
                    "co_number": f"CO-E2E-{run_tag}-E11",
                    "source_type": "FROM_PROJECT",
                    "project_code": f"PsE2E{run_tag}",
                    "items": [
                        {"line_type": "ASSET", "item_code": ast_code, "asset_unit_id": u2["id"]},
                        {
                            "line_type": "ACCESSORY",
                            "item_code": acc2_code,
                            "accessory_stock_id": s1["id"],
                            "qty": "1.000",
                        },
                    ],
                },
            ),
        )
    )

    # E12: CO duplicate co_number -> 409 DUPLICATE_BUSINESS_KEY
    edge_reports.append(
        assert_edge_case_with_telemetry(
            client,
            name="E12_co_duplicate_co_number",
            targets=targets,
            expected_status=409,
            expected_error_code="DUPLICATE_BUSINESS_KEY",
            action=lambda: client.post(
                "/api/v1/co",
                json={
                    "co_number": co_proj_num,
                    "source_type": "FROM_SUPPLIER",
                    "supplier_name": "E2E-SUPPLIER-DUP",
                    "items": [
                        {
                            "line_type": "ACCESSORY",
                            "item_code": acc1_code,
                            "accessory_stock_id": s1["id"],
                            "qty": "1.000",
                        }
                    ],
                },
            ),
        )
    )

    log(f"[PASS] 4. All {len(edge_reports)} DO/CO Edge Cases & Rollbacks Passed with BEFORE == AFTER")
    return scenario_logs, edge_reports, artifacts


def _print_edge_report_table(edge_reports: list[EdgeCaseReport]) -> None:
    print()
    print("=" * 98)
    print("BEFORE vs AFTER TELEMETRY VERIFICATION REPORT (DO & CO EDGE CASES)")
    print("=" * 98)
    print(f"{'Edge Case':<52} | {'HTTP':<5} | {'Error Code':<28} | {'BEFORE==AFTER'}")
    print("-" * 98)
    for rep in edge_reports:
        status_str = "PASS (0 diffs)" if rep.telemetry_equal else f"FAIL ({len(rep.diffs)} diffs)"
        print(
            f"{rep.name:<52} | {rep.actual_status:<5} | "
            f"{rep.actual_error_code:<28} | {status_str}"
        )
    print("=" * 98)


def _print_baseline_audit(
    pre_baseline: dict[str, Any],
    post_baseline: dict[str, Any],
    diffs: list[str],
) -> None:
    print()
    print("=" * 98)
    print("POST-CLEANUP DATABASE INTEGRITY & TELEMETRY AUDIT (PRE_RUN_BASELINE vs AFTER_CLEANUP)")
    print("=" * 98)
    print(f"{'Table':<28} | {'Pre Rows':<10} | {'Post Rows':<10} | {'Pre Seq':<12} | {'Post Seq':<12}")
    print("-" * 98)
    for tbl in TRACKED_TABLES:
        pre_cnt = pre_baseline["db_counts"][tbl]
        post_cnt = post_baseline["db_counts"][tbl]
        pre_s = pre_baseline["db_sequences"][tbl]
        post_s = post_baseline["db_sequences"][tbl]
        pre_seq_str = f"{pre_s['last_value']} ({'T' if pre_s['is_called'] else 'F'})"
        post_seq_str = f"{post_s['last_value']} ({'T' if post_s['is_called'] else 'F'})"
        print(f"{tbl:<28} | {pre_cnt:<10} | {post_cnt:<10} | {pre_seq_str:<12} | {post_seq_str:<12}")
    print("-" * 98)
    print(
        f"Accessory Stock Totals : total={post_baseline['db_accessory_totals']['total_qty']}, "
        f"out_pass={post_baseline['db_accessory_totals']['out_pass_qty']}, "
        f"remaining={post_baseline['db_accessory_totals']['remaining_qty']}"
    )
    print(
        f"Baseline Anchors       : dos={post_baseline['anchors']['historical_dos']}"
    )
    print(f"Residual E2E Rows      : {post_baseline['residual_e2e_rows']}")
    status_line = (
        "PASS — PRE_RUN_BASELINE == AFTER_CLEANUP (0 diffs)"
        if not diffs
        else f"FAIL ({len(diffs)} diffs)"
    )
    print(f"Audit Result           : {status_line}")
    print("=" * 98)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Phase 3 DO & CO API QA, Edge-Case Rollback, and Strict Cleanup Verification."
    )
    parser.add_argument(
        "--base-url",
        default="http://127.0.0.1:8000",
        help="Live FastAPI base URL (default: http://127.0.0.1:8000)",
    )
    parser.add_argument(
        "--in-process",
        action="store_true",
        help="Run directly against FastAPI ASGI app in-process (no external uvicorn server needed).",
    )
    parser.add_argument(
        "--cleanup-mode",
        choices=("hard", "none"),
        default="hard",
        help="Cleanup strategy for temporary E2E records (default: hard).",
    )
    args = parser.parse_args(argv)

    artifacts = CreatedOrdersQaArtifacts()
    if args.in_process:
        from fastapi.testclient import TestClient

        from app.main import app

        client_cm: Any = TestClient(app)
        mode_label = "IN-PROCESS ASGI"
    else:
        client_cm = httpx.Client(base_url=args.base_url.rstrip("/"), timeout=20.0)
        mode_label = f"LIVE HTTP ({args.base_url})"

    print("=" * 98)
    print(f"SER INVENTORY PHASE 3 DO & CO QA SUITE [{mode_label} | cleanup={args.cleanup_mode}]")
    print("=" * 98)

    pre_baseline: dict[str, Any] | None = None
    run_error: BaseException | None = None

    with client_cm as client:
        if args.cleanup_mode == "hard":
            pre_baseline = capture_full_db_and_api_baseline(client)
            print(
                f"[BASELINE] Captured PRE_RUN_BASELINE: "
                f"products={pre_baseline['db_counts']['products']}, "
                f"asset_units={pre_baseline['db_counts']['asset_units']}, "
                f"accessory_stock={pre_baseline['db_counts']['accessory_stock']}, "
                f"delivery_orders={pre_baseline['db_counts']['delivery_orders']}, "
                f"delivery_order_items={pre_baseline['db_counts']['delivery_order_items']}, "
                f"collection_orders={pre_baseline['db_counts']['collection_orders']}"
            )

        try:
            _, edge_reports, _ = run_do_co_qa_suite(
                client, verbose=True, artifacts=artifacts
            )
            _print_edge_report_table(edge_reports)
            print(
                f"\nALL DO & CO QA SCENARIOS PASSED ({len(edge_reports)} edge cases verified BEFORE == AFTER)."
            )
        except BaseException as exc:  # noqa: BLE001
            run_error = exc
            raise
        finally:
            if args.cleanup_mode == "hard":
                cleanup_orders_qa_artifacts_hard(artifacts)
                print(
                    f"[CLEANUP] Hard-deleted temporary DO/CO E2E records (tag={artifacts.run_tag}) "
                    "& restored PostgreSQL sequences."
                )
                if pre_baseline is not None:
                    post_baseline = capture_full_db_and_api_baseline(client)
                    baseline_diffs = diff_snapshots(pre_baseline, post_baseline)
                    residual_total = sum(post_baseline["residual_e2e_rows"].values())
                    _print_baseline_audit(pre_baseline, post_baseline, baseline_diffs)
                    if run_error is None:
                        assert residual_total == 0, (
                            f"Residual E2E rows remained after cleanup: {post_baseline['residual_e2e_rows']}"
                        )
                        assert not baseline_diffs, (
                            "PRE_RUN_BASELINE != AFTER_CLEANUP!\n" + "\n".join(baseline_diffs)
                        )
            else:
                print("[CLEANUP] Skipped (--cleanup-mode none).")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
