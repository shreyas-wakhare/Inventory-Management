"""Idempotent historical Delivery Order (DO) ledger seeder (`DO-070`..`DO-074`).

Reads the 11 historical delivery rows across 5 delivery batches (`DO-070`..`DO-074`)
from the Excel workbook's `Material Delivery` sheet and populates `delivery_orders`
and `delivery_order_items` (`destination_type = 'TO_PROJECT'`) for `Ps020D`,
`Ps019R`, and `Ps686D`.

CRITICAL ZERO-MUTATION GUARDRAIL:
  These historical deliveries are ALREADY reflected in `products`, `asset_units`,
  and `accessory_stock`. This script NEVER mutates `products`, `asset_units`,
  or `accessory_stock` rows, balances, statuses, or sequences.

Usage (run from `backend/`):
    python -m database.seeds.seed_historical_delivery_orders --dry-run
    python -m database.seeds.seed_historical_delivery_orders
"""

from __future__ import annotations

import argparse
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
import sys
from typing import Any

import openpyxl
from sqlalchemy import text
from sqlalchemy.engine import Connection

BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from database.session import engine  # noqa: E402

DEFAULT_EXCEL_PATH = (
    Path(__file__).resolve().parent
    / "data"
    / "SER Inventory tracker Master - Oct 2026 R4.xlsx"
)
QUANTIZE_3DP = Decimal("0.001")
EXPECTED_BATCH_COUNT = 5
EXPECTED_LINE_COUNT = 11


@dataclass(frozen=True)
class HistoricalDeliveryLine:
    excel_row: int
    delivery_ref: str
    batch_label: str
    do_date: datetime
    project_code: str
    project_name: str
    line_type: str  # "ASSET" | "ACCESSORY"
    item_code: str
    serial_number: str | None
    collection_ref: str | None
    qty: Decimal
    ser_qty: Decimal


@dataclass
class HistoricalDeliveryBatch:
    delivery_ref: str
    batch_label: str
    do_date: datetime
    project_code: str
    project_name: str
    lines: list[HistoricalDeliveryLine] = field(default_factory=list)


def _clean_str(value: Any) -> str | None:
    if value is None:
        return None
    s = str(value).strip()
    return s if s else None


def _to_decimal(value: Any, *, field_name: str, row_num: int) -> Decimal:
    if value is None or (isinstance(value, str) and not value.strip()):
        return Decimal("0.000")
    try:
        return Decimal(str(value).strip()).quantize(QUANTIZE_3DP)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(
            f"Row {row_num}: invalid decimal {value!r} for {field_name}"
        ) from exc


def _to_utc_datetime(value: Any, *, row_num: int) -> datetime:
    if isinstance(value, datetime):
        return (
            value.replace(tzinfo=UTC)
            if value.tzinfo is None
            else value.astimezone(UTC)
        )
    raise ValueError(f"Row {row_num}: expected datetime for DO# Date, got {value!r}")


def extract_historical_batches(excel_path: Path) -> list[HistoricalDeliveryBatch]:
    """Read and group historical delivery rows from the `Material Delivery` worksheet."""
    if not excel_path.exists():
        raise FileNotFoundError(f"Excel workbook not found: {excel_path}")

    wb = openpyxl.load_workbook(excel_path, data_only=True)
    if "Material Delivery" not in wb.sheetnames:
        raise ValueError("Workbook is missing the 'Material Delivery' worksheet.")

    ws = wb["Material Delivery"]
    batches_by_ref: OrderedDict[str, HistoricalDeliveryBatch] = OrderedDict()

    for row_num, row in enumerate(ws.iter_rows(min_row=2, values_only=True), start=2):
        if not any(row):
            continue

        collection_ref = _clean_str(row[2])
        item_code = _clean_str(row[5])
        serial_number = _clean_str(row[6])
        qty = _to_decimal(row[12], field_name="Total Deliverd Qty", row_num=row_num)
        ser_qty = _to_decimal(row[13], field_name="Total SER Qty", row_num=row_num)
        delivery_ref = _clean_str(row[15])
        do_date = _to_utc_datetime(row[16], row_num=row_num)
        raw_type = _clean_str(row[17])
        project_code = _clean_str(row[18])
        project_name = _clean_str(row[19]) or ""
        batch_label = _clean_str(row[20]) or delivery_ref or ""

        if not delivery_ref or not item_code or not project_code or not raw_type:
            raise ValueError(
                f"Material Delivery row {row_num}: missing required field(s) "
                f"(delivery_ref={delivery_ref!r}, item_code={item_code!r}, "
                f"project_code={project_code!r}, type={raw_type!r})"
            )

        if raw_type.lower() == "asset":
            line_type = "ASSET"
            if not serial_number:
                raise ValueError(
                    f"Row {row_num}: ASSET line {item_code!r} missing Eqp Sl.No"
                )
            if qty != Decimal("1.000"):
                raise ValueError(
                    f"Row {row_num}: ASSET line {serial_number!r} must have qty=1.000"
                )
        elif raw_type.lower() == "accessories":
            line_type = "ACCESSORY"
            if qty <= Decimal("0.000"):
                raise ValueError(
                    f"Row {row_num}: ACCESSORY line {item_code!r} must have qty > 0"
                )
        else:
            raise ValueError(f"Row {row_num}: unsupported Type Of Asset {raw_type!r}")

        line = HistoricalDeliveryLine(
            excel_row=row_num,
            delivery_ref=delivery_ref,
            batch_label=batch_label,
            do_date=do_date,
            project_code=project_code,
            project_name=project_name,
            line_type=line_type,
            item_code=item_code,
            serial_number=serial_number,
            collection_ref=collection_ref,
            qty=qty,
            ser_qty=ser_qty,
        )

        if delivery_ref not in batches_by_ref:
            batches_by_ref[delivery_ref] = HistoricalDeliveryBatch(
                delivery_ref=delivery_ref,
                batch_label=batch_label,
                do_date=do_date,
                project_code=project_code,
                project_name=project_name,
            )
        else:
            existing_batch = batches_by_ref[delivery_ref]
            if existing_batch.project_code != project_code:
                raise ValueError(
                    f"Row {row_num}: inconsistent Project Num {project_code!r} for "
                    f"{delivery_ref!r} (expected {existing_batch.project_code!r})"
                )

        batches_by_ref[delivery_ref].lines.append(line)

    batches = list(batches_by_ref.values())
    total_lines = sum(len(b.lines) for b in batches)
    if len(batches) != EXPECTED_BATCH_COUNT or total_lines != EXPECTED_LINE_COUNT:
        raise ValueError(
            f"Expected {EXPECTED_BATCH_COUNT} delivery batches and {EXPECTED_LINE_COUNT} lines, "
            f"got {len(batches)} batches and {total_lines} lines."
        )
    return batches


def _snapshot_protected_state(conn: Connection) -> dict[str, Any]:
    """Capture counts, balances, statuses, and sequences of all existing inventory tables."""
    prod_cnt = int(conn.execute(text("SELECT COUNT(*) FROM products")).scalar_one())
    unit_cnt = int(conn.execute(text("SELECT COUNT(*) FROM asset_units")).scalar_one())

    unit_statuses = {
        row[0]: int(row[1])
        for row in conn.execute(
            text("SELECT status, COUNT(*) FROM asset_units GROUP BY status ORDER BY status")
        ).fetchall()
    }

    stock_agg = conn.execute(
        text(
            """
            SELECT
                COUNT(*),
                COALESCE(SUM(total_qty), 0),
                COALESCE(SUM(out_pass_qty), 0),
                COALESCE(SUM(remaining_qty), 0)
            FROM accessory_stock
            """
        )
    ).fetchone()
    assert stock_agg is not None

    seqs: dict[str, tuple[int, bool]] = {}
    for tbl in ("products", "asset_units", "accessory_stock"):
        seq_row = conn.execute(
            text(f"SELECT last_value, is_called FROM {tbl}_id_seq")
        ).fetchone()
        assert seq_row is not None
        seqs[tbl] = (int(seq_row[0]), bool(seq_row[1]))

    return {
        "products_count": prod_cnt,
        "asset_units_count": unit_cnt,
        "asset_unit_statuses": unit_statuses,
        "accessory_stock_count": int(stock_agg[0]),
        "stock_total_qty": Decimal(stock_agg[1]).quantize(QUANTIZE_3DP),
        "stock_out_pass_qty": Decimal(stock_agg[2]).quantize(QUANTIZE_3DP),
        "stock_remaining_qty": Decimal(stock_agg[3]).quantize(QUANTIZE_3DP),
        "sequences": seqs,
    }


def seed_historical_delivery_orders(
    excel_path: Path = DEFAULT_EXCEL_PATH,
    *,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Validate and idempotently seed historical DO-070..DO-074 rows in one transaction."""
    batches = extract_historical_batches(excel_path)
    notes: list[str] = []

    inserted_dos = 0
    unchanged_dos = 0
    inserted_items = 0

    with engine.connect() as conn:
        trans = conn.begin()
        try:
            protected_before = _snapshot_protected_state(conn)

            existing_do_numbers = set(
                conn.execute(text("SELECT do_number FROM delivery_orders"))
                .scalars()
                .all()
            )

            insert_do_stmt = text(
                """
                INSERT INTO delivery_orders (
                    do_number, destination_type, project_code, project_name,
                    supplier_name, delivery_date, remarks, created_by,
                    created_at, updated_at
                )
                VALUES (
                    :do_number, 'TO_PROJECT', :project_code, :project_name,
                    NULL, :delivery_date, :remarks, :created_by,
                    :created_at, :updated_at
                )
                RETURNING id
                """
            )
            insert_item_stmt = text(
                """
                INSERT INTO delivery_order_items (
                    delivery_order_id, item_code, line_type, asset_unit_id,
                    accessory_stock_id, qty, returned_qty, is_returned, created_at
                )
                VALUES (
                    :delivery_order_id, :item_code, :line_type, :asset_unit_id,
                    :accessory_stock_id, :qty, 0.000, false, :created_at
                )
                """
            )

            for batch in batches:
                resolved_lines: list[dict[str, Any]] = []
                for line in batch.lines:
                    if line.line_type == "ASSET":
                        unit_row = conn.execute(
                            text(
                                """
                                SELECT id, status
                                FROM asset_units
                                WHERE item_code = :code AND serial_number = :sn
                                """
                            ),
                            {"code": line.item_code, "sn": line.serial_number},
                        ).fetchone()
                        if unit_row is None:
                            raise ValueError(
                                f"Row {line.excel_row}: asset_units row not found for "
                                f"({line.item_code!r}, {line.serial_number!r})"
                            )
                        unit_id, unit_status = int(unit_row[0]), unit_row[1]
                        if unit_status != "DELIVERED":
                            raise ValueError(
                                f"Row {line.excel_row}: expected asset {line.serial_number!r} "
                                f"status='DELIVERED', got {unit_status!r}"
                            )
                        resolved_lines.append(
                            {
                                "item_code": line.item_code,
                                "line_type": "ASSET",
                                "asset_unit_id": unit_id,
                                "accessory_stock_id": None,
                                "qty": line.qty,
                                "created_at": line.do_date,
                            }
                        )
                    else:
                        stock_rows = conn.execute(
                            text(
                                """
                                SELECT id, out_pass_qty
                                FROM accessory_stock
                                WHERE item_code = :code
                                  AND collection_ref IS NOT DISTINCT FROM :cref
                                ORDER BY id ASC
                                """
                            ),
                            {"code": line.item_code, "cref": line.collection_ref},
                        ).fetchall()
                        if len(stock_rows) != 1:
                            raise ValueError(
                                f"Row {line.excel_row}: expected exactly 1 accessory_stock row "
                                f"for ({line.item_code!r}, {line.collection_ref!r}), "
                                f"found {len(stock_rows)}"
                            )
                        stock_id = int(stock_rows[0][0])
                        db_out_pass = Decimal(stock_rows[0][1]).quantize(QUANTIZE_3DP)

                        if line.ser_qty > Decimal("0.000"):
                            if db_out_pass < line.ser_qty:
                                raise ValueError(
                                    f"Row {line.excel_row}: accessory_stock #{stock_id} "
                                    f"out_pass_qty ({db_out_pass}) < SER qty ({line.ser_qty})"
                                )
                        else:
                            notes.append(
                                f"Row {line.excel_row} ({batch.delivery_ref}, {line.item_code}, "
                                f"{line.collection_ref}): DWT-sourced delivery "
                                f"(Total Deliverd Qty={line.qty}, Total SER Qty={line.ser_qty}, "
                                f"accessory_stock #{stock_id} out_pass_qty={db_out_pass}) — "
                                "recorded in DO ledger without mutating accessory_stock"
                            )

                        resolved_lines.append(
                            {
                                "item_code": line.item_code,
                                "line_type": "ACCESSORY",
                                "asset_unit_id": None,
                                "accessory_stock_id": stock_id,
                                "qty": line.qty,
                                "created_at": line.do_date,
                            }
                        )

                if batch.delivery_ref in existing_do_numbers:
                    unchanged_dos += 1
                    continue

                if dry_run:
                    inserted_dos += 1
                    inserted_items += len(resolved_lines)
                    continue

                do_id = int(
                    conn.execute(
                        insert_do_stmt,
                        {
                            "do_number": batch.delivery_ref,
                            "project_code": batch.project_code,
                            "project_name": batch.project_name or None,
                            "delivery_date": batch.do_date.date(),
                            "remarks": (
                                f"Historical backfill ({batch.batch_label}) "
                                "from Material Delivery workbook"
                            ),
                            "created_by": "historical_backfill",
                            "created_at": batch.do_date,
                            "updated_at": batch.do_date,
                        },
                    ).scalar_one()
                )
                for line_payload in resolved_lines:
                    conn.execute(
                        insert_item_stmt,
                        {
                            "delivery_order_id": do_id,
                            **line_payload,
                        },
                    )
                existing_do_numbers.add(batch.delivery_ref)
                inserted_dos += 1
                inserted_items += len(resolved_lines)

            protected_after = _snapshot_protected_state(conn)
            if protected_before != protected_after:
                raise RuntimeError(
                    "INVENTORY MUTATION GUARDRAIL VIOLATED! "
                    f"Before={protected_before} != After={protected_after}"
                )

            do_total = int(
                conn.execute(text("SELECT COUNT(*) FROM delivery_orders")).scalar_one()
            )
            do_items_total = int(
                conn.execute(
                    text("SELECT COUNT(*) FROM delivery_order_items")
                ).scalar_one()
            )

            if dry_run:
                trans.rollback()
            else:
                trans.commit()
        except Exception:
            trans.rollback()
            raise

    mode = "DRY-RUN (NO DB WRITES)" if dry_run else "COMMITTED"
    print("=" * 78)
    print(f"HISTORICAL DELIVERY ORDERS SEED REPORT [{mode}]")
    print("=" * 78)
    print(f"Workbook  : {excel_path}")
    print(
        f"Batches   : inserted={inserted_dos}, unchanged={unchanged_dos} "
        f"(line items inserted={inserted_items})"
    )
    print(
        f"DO Ledger : delivery_orders={do_total}, delivery_order_items={do_items_total}"
    )
    print(
        "Guardrail : ZERO inventory mutation verified — "
        f"products={protected_after['products_count']}, "
        f"asset_units={protected_after['asset_units_count']}, "
        f"accessory_stock={protected_after['accessory_stock_count']} "
        f"(total={protected_after['stock_total_qty']}, "
        f"out_pass={protected_after['stock_out_pass_qty']}, "
        f"remaining={protected_after['stock_remaining_qty']})"
    )
    if notes:
        print("\nReconciliation Notes:")
        for note in notes:
            print(f"  - {note}")
    print("=" * 78)

    return {
        "dry_run": dry_run,
        "inserted_dos": inserted_dos,
        "unchanged_dos": unchanged_dos,
        "inserted_items": inserted_items,
        "delivery_orders_total": do_total,
        "delivery_order_items_total": do_items_total,
        "protected_state": protected_after,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Idempotently seed historical Delivery Orders (DO-070..DO-074) from "
            "the Material Delivery worksheet without modifying inventory balances."
        )
    )
    parser.add_argument(
        "--excel",
        type=Path,
        default=DEFAULT_EXCEL_PATH,
        help=f"Path to Excel workbook (default: {DEFAULT_EXCEL_PATH})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate workbook and DB matches without writing rows or incrementing sequences.",
    )
    args = parser.parse_args(argv)
    seed_historical_delivery_orders(args.excel, dry_run=args.dry_run)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
