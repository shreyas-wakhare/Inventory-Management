"""Idempotent ETL seeding script for SER Inventory Management System.

Extracts scoped inventory master and balance data from the Excel workbook
(`SER Inventory tracker Master - Oct 2026 R4.xlsx`) and loads it into the
PostgreSQL core tables (`products`, `asset_units`, `accessory_stock`).

Usage (run from `backend/`):
    # Normal idempotent upsert (safe to re-run anytime; preserves existing IDs)
    python -m database.seeds.seed_inventory_from_excel

    # Read-only validation & change preview (zero writes, zero sequence drift)
    python -m database.seeds.seed_inventory_from_excel --dry-run

    # Clean dev/local reset + re-seed with sequential IDs starting at 1
    # (ONLY for local/dev before external references depend on prior IDs)
    python -m database.seeds.seed_inventory_from_excel --reset-ids
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
import sys
from typing import Any

import openpyxl
from sqlalchemy import text
from sqlalchemy.engine import Connection

# Allow running both via `python -m database.seeds.seed_inventory_from_excel`
# and directly as `python database/seeds/seed_inventory_from_excel.py`.
BACKEND_ROOT = Path(__file__).resolve().parents[2]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import settings  # noqa: E402
from database.session import engine  # noqa: E402

DEFAULT_EXCEL_PATH = (
    Path(__file__).resolve().parent
    / "data"
    / "SER Inventory tracker Master - Oct 2026 R4.xlsx"
)

EXPECTED_ASSET_PRODUCTS = 14
EXPECTED_ACCESSORY_PRODUCTS = 79
EXPECTED_TOTAL_PRODUCTS = EXPECTED_ASSET_PRODUCTS + EXPECTED_ACCESSORY_PRODUCTS
EXPECTED_ASSET_UNITS = 55
EXPECTED_ACCESSORY_STOCK_ROWS = 81

ALLOWED_PRODUCT_TYPES = frozenset({"Asset", "Accessories"})
ALLOWED_ASSET_STATUSES = frozenset({"AVAILABLE", "DELIVERED", "RETURNED", "MAINTENANCE"})
ALLOWED_STOCK_STATUSES = frozenset({"OPEN", "CLOSED"})

QUANTIZE_3DP = Decimal("0.001")
TRAILING_UNIT_SUFFIX_RE = re.compile(r"-\d+$")


@dataclass(frozen=True)
class ProductRecord:
    item_code: str
    description: str
    product_type: str
    is_serialized: bool
    uom: str
    category: str | None
    sub_category: str | None
    is_active: bool = True


@dataclass(frozen=True)
class AssetUnitRecord:
    item_code: str
    serial_number: str
    unit_label: str | None
    status: str
    current_collection_ref: str | None
    is_active: bool = True


@dataclass(frozen=True)
class AccessoryStockRecord:
    item_code: str
    collection_ref: str | None
    total_qty: Decimal
    out_pass_qty: Decimal
    remaining_qty: Decimal
    status: str
    is_active: bool = True


@dataclass
class ExtractedDataset:
    products: list[ProductRecord]
    asset_units: list[AssetUnitRecord]
    accessory_stock: list[AccessoryStockRecord]
    inferred_statuses: list[str]
    anomalies: list[str]


@dataclass
class TableUpsertStats:
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0


def _clean_str(value: Any) -> str | None:
    """Convert cell value to a trimmed string, returning None for empty/blank values."""
    if value is None:
        return None
    cleaned = str(value).strip()
    return cleaned if cleaned else None


def _to_decimal(value: Any, *, field_name: str, row_num: int) -> Decimal:
    """Convert numeric Excel cell value into an exact Decimal quantized to 3 decimals."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return Decimal("0.000")
    try:
        dec = Decimal(str(value).strip()).quantize(QUANTIZE_3DP)
    except (InvalidOperation, ValueError) as exc:
        raise ValueError(
            f"Row {row_num}: invalid decimal value {value!r} for {field_name}"
        ) from exc
    return dec


def _normalize_asset_catalog_description(descriptions: list[str]) -> str:
    """Derive a clean catalog-level description across all units of an Asset item_code.

    If multiple numbered unit descriptions exist (e.g. `PP64C14 Pioneer Pump-1..4`)
    that share an identical base after stripping trailing `-<digits>`, return the
    shared base description. Otherwise return the unique/first clean description.
    """
    unique_descs = sorted(set(descriptions))
    if len(unique_descs) == 1:
        return unique_descs[0]

    stripped_bases = {TRAILING_UNIT_SUFFIX_RE.sub("", d).strip() for d in unique_descs}
    if len(stripped_bases) == 1:
        return next(iter(stripped_bases))

    return unique_descs[0]


def _is_summary_row(row: tuple[Any, ...]) -> bool:
    """Return True if a row in Inventory Tracker is a Grand Total / summary row."""
    for cell in row[:4]:
        if cell is not None and "grand total" in str(cell).strip().lower():
            return True
    return False


def extract_from_workbook(excel_path: Path) -> ExtractedDataset:
    """Read and validate scoped inventory records from the Excel workbook."""
    if not excel_path.exists():
        raise FileNotFoundError(f"Excel workbook not found: {excel_path}")

    wb = openpyxl.load_workbook(excel_path, data_only=True)
    required_sheets = {
        "Material List",
        "Inventory Tracker",
        "Material Collection",
        "Material Delivery",
    }
    missing_sheets = required_sheets - set(wb.sheetnames)
    if missing_sheets:
        raise ValueError(f"Workbook missing required sheet(s): {sorted(missing_sheets)}")

    anomalies: list[str] = []
    inferred_statuses: list[str] = []

    # ------------------------------------------------------------------
    # 1. Parse Material List (Assets + Master Accessory Metadata)
    # ------------------------------------------------------------------
    ws_ml = wb["Material List"]
    ml_asset_rows: list[dict[str, Any]] = []
    ml_accessories_meta: dict[str, dict[str, str | None]] = {}
    whitespace_fixed_uoms: set[str] = set()

    for row_num, row in enumerate(ws_ml.iter_rows(min_row=2, values_only=True), start=2):
        if not any(row):
            continue

        item_code = _clean_str(row[0])
        serial_number = _clean_str(row[1])
        description = _clean_str(row[2])
        raw_uom = row[3]
        uom = _clean_str(raw_uom)
        product_type = _clean_str(row[5])
        sub_category = _clean_str(row[6])
        category = _clean_str(row[7])

        if raw_uom is not None and str(raw_uom) != str(raw_uom).strip():
            whitespace_fixed_uoms.add(repr(str(raw_uom)))

        if not item_code or not description or not uom or not product_type:
            raise ValueError(
                f"Material List row {row_num}: missing required field(s) "
                f"(item_code={item_code!r}, description={description!r}, "
                f"uom={uom!r}, product_type={product_type!r})"
            )

        if product_type == "Asset":
            if not serial_number:
                raise ValueError(
                    f"Material List row {row_num}: Asset {item_code!r} is missing Eqp Sl.No"
                )
            ml_asset_rows.append(
                {
                    "row_num": row_num,
                    "item_code": item_code,
                    "serial_number": serial_number,
                    "description": description,
                    "uom": uom,
                    "category": category,
                    "sub_category": sub_category,
                }
            )
        elif product_type == "Accessories":
            ml_accessories_meta[item_code] = {
                "description": description,
                "uom": uom,
                "category": category,
                "sub_category": sub_category,
            }
        else:
            anomalies.append(
                f"Material List row {row_num}: ignored unexpected Product Type {product_type!r} "
                f"for item_code={item_code!r}"
            )

    if whitespace_fixed_uoms:
        anomalies.append(
            "Material List Uom trailing whitespace trimmed for raw values: "
            + ", ".join(sorted(whitespace_fixed_uoms))
        )

    # ------------------------------------------------------------------
    # 2. Parse Material Collection & Material Delivery for Asset Context
    # ------------------------------------------------------------------
    collection_ref_by_serial: dict[str, str] = {}
    ws_mc = wb["Material Collection"]
    for row in ws_mc.iter_rows(min_row=2, values_only=True):
        if not any(row):
            continue
        serial = _clean_str(row[4])
        col_ref = _clean_str(row[13]) if len(row) > 13 else None
        if serial and col_ref:
            collection_ref_by_serial[serial] = col_ref

    delivered_serials: dict[str, dict[str, str | None]] = {}
    ws_md = wb["Material Delivery"]
    for row_num, row in enumerate(ws_md.iter_rows(min_row=2, values_only=True), start=2):
        if not any(row):
            continue
        serial = _clean_str(row[6]) if len(row) > 6 else None
        if not serial:
            continue
        delivered_qty = _to_decimal(
            row[12] if len(row) > 12 else None,
            field_name="Total Deliverd Qty",
            row_num=row_num,
        )
        if delivered_qty > Decimal("0.000"):
            delivered_serials[serial] = {
                "delivery_ref": _clean_str(row[15]) if len(row) > 15 else None,
                "collection_ref": _clean_str(row[2]) if len(row) > 2 else None,
                "project": _clean_str(row[18]) if len(row) > 18 else None,
            }

    # ------------------------------------------------------------------
    # 3. Parse Inventory Tracker (Accessories Balances + Asset Tracking)
    # ------------------------------------------------------------------
    ws_it = wb["Inventory Tracker"]
    accessory_stock: list[AccessoryStockRecord] = []
    tracked_accessory_codes: dict[str, str] = {}
    it_asset_by_serial: dict[str, dict[str, Any]] = {}
    seen_accessory_keys: set[tuple[str, str | None]] = set()

    for row_num, row in enumerate(ws_it.iter_rows(min_row=5, values_only=True), start=5):
        if not any(row) or _is_summary_row(row):
            continue

        asset_type = _clean_str(row[0])
        collection_ref = _clean_str(row[2])
        item_code = _clean_str(row[3])
        serial_number = _clean_str(row[4])
        description = _clean_str(row[5])
        raw_total = row[6]
        raw_out_pass = row[8]
        raw_remaining = row[9]
        raw_status = _clean_str(row[10]) if len(row) > 10 else None

        if not asset_type or not item_code:
            anomalies.append(
                f"Inventory Tracker row {row_num}: skipped incomplete row "
                f"(Type={asset_type!r}, Item Code={item_code!r})"
            )
            continue

        if asset_type.lower() == "accessories":
            total_qty = _to_decimal(raw_total, field_name="Total", row_num=row_num)
            out_pass_qty = _to_decimal(raw_out_pass, field_name="Out Pass Qty", row_num=row_num)
            remaining_qty = _to_decimal(
                raw_remaining, field_name="Remaining Qty", row_num=row_num
            )
            status = (raw_status or "OPEN").upper()

            if status not in ALLOWED_STOCK_STATUSES:
                raise ValueError(
                    f"Inventory Tracker row {row_num}: unsupported Status {raw_status!r} "
                    f"for item_code={item_code!r}"
                )
            if total_qty < 0 or out_pass_qty < 0 or remaining_qty < 0:
                raise ValueError(
                    f"Inventory Tracker row {row_num}: negative quantity detected for {item_code!r}"
                )
            if out_pass_qty > total_qty or remaining_qty != (total_qty - out_pass_qty):
                raise ValueError(
                    f"Inventory Tracker row {row_num}: balance mismatch for {item_code!r} "
                    f"(total={total_qty}, out_pass={out_pass_qty}, remaining={remaining_qty})"
                )

            key = (item_code, collection_ref)
            if key in seen_accessory_keys:
                raise ValueError(
                    f"Inventory Tracker row {row_num}: duplicate (item_code, collection_ref) "
                    f"pair {key!r} would break idempotent upsert"
                )
            seen_accessory_keys.add(key)

            tracked_accessory_codes[item_code] = description or ""
            accessory_stock.append(
                AccessoryStockRecord(
                    item_code=item_code,
                    collection_ref=collection_ref,
                    total_qty=total_qty,
                    out_pass_qty=out_pass_qty,
                    remaining_qty=remaining_qty,
                    status=status,
                )
            )
        elif asset_type.lower() == "asset":
            if serial_number:
                it_asset_by_serial[serial_number] = {
                    "row_num": row_num,
                    "collection_ref": collection_ref,
                    "total_qty": raw_total,
                    "out_pass_qty": raw_out_pass,
                    "remaining_qty": raw_remaining,
                    "status": raw_status,
                }
                if collection_ref:
                    collection_ref_by_serial[serial_number] = collection_ref
                if raw_out_pass is None or raw_remaining is None or raw_status is None:
                    anomalies.append(
                        f"Inventory Tracker row {row_num} ({item_code} / {serial_number}): "
                        f"blank trailing formula cells (Out Pass Qty={raw_out_pass!r}, "
                        f"Remaining Qty={raw_remaining!r}, Status={raw_status!r})"
                    )
        else:
            anomalies.append(
                f"Inventory Tracker row {row_num}: ignored unexpected Type Of Asset {asset_type!r}"
            )

    # ------------------------------------------------------------------
    # 4. Assemble Master Catalog (`products` = 14 Assets + 79 Accessories)
    # ------------------------------------------------------------------
    products: list[ProductRecord] = []

    asset_groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in ml_asset_rows:
        asset_groups[row["item_code"]].append(row)

    for item_code in sorted(asset_groups.keys()):
        group = asset_groups[item_code]
        raw_descs = [r["description"] for r in group]
        catalog_desc = _normalize_asset_catalog_description(raw_descs)
        if len(set(raw_descs)) > 1:
            anomalies.append(
                f"Normalized multi-unit Asset description for {item_code!r}: "
                f"{sorted(set(raw_descs))} -> {catalog_desc!r} (unit labels preserved in asset_units)"
            )
        first = group[0]
        products.append(
            ProductRecord(
                item_code=item_code,
                description=catalog_desc,
                product_type="Asset",
                is_serialized=True,
                uom=first["uom"],
                category=first["category"],
                sub_category=first["sub_category"],
            )
        )

    untracked_ml_accessories = sorted(
        set(ml_accessories_meta.keys()) - set(tracked_accessory_codes.keys())
    )
    if untracked_ml_accessories:
        anomalies.append(
            f"Excluded {len(untracked_ml_accessories)} untracked Material List accessories "
            "not present in Inventory Tracker (per scope)"
        )

    for item_code in sorted(tracked_accessory_codes.keys()):
        ml_meta = ml_accessories_meta.get(item_code)
        if ml_meta is None:
            raise ValueError(
                f"Tracked accessory {item_code!r} from Inventory Tracker not found in Material List"
            )
        ml_desc = ml_meta["description"] or tracked_accessory_codes[item_code]
        it_desc = tracked_accessory_codes[item_code]
        if it_desc and ml_desc and it_desc != ml_desc:
            anomalies.append(
                f"Description diff for {item_code!r}: Material List={ml_desc!r} vs "
                f"Inventory Tracker={it_desc!r} (used Material List master description)"
            )
        products.append(
            ProductRecord(
                item_code=item_code,
                description=ml_desc,
                product_type="Accessories",
                is_serialized=False,
                uom=ml_meta["uom"] or "Pcs",
                category=ml_meta["category"],
                sub_category=ml_meta["sub_category"],
            )
        )

    # ------------------------------------------------------------------
    # 5. Assemble Serialized Units (`asset_units` = 55 units)
    # ------------------------------------------------------------------
    asset_units: list[AssetUnitRecord] = []
    seen_serials: set[str] = set()

    for row in ml_asset_rows:
        serial = row["serial_number"]
        if serial in seen_serials:
            raise ValueError(f"Duplicate Asset serial_number in Material List: {serial!r}")
        seen_serials.add(serial)

        status = "AVAILABLE"
        col_ref = collection_ref_by_serial.get(serial)

        if serial in delivered_serials:
            delivery_info = delivered_serials[serial]
            status = "DELIVERED"
            if not col_ref and delivery_info["collection_ref"]:
                col_ref = delivery_info["collection_ref"]
            inferred_statuses.append(
                f"{serial} ({row['item_code']}): status='DELIVERED', "
                f"current_collection_ref={col_ref!r} "
                f"(matched Material Delivery ref={delivery_info['delivery_ref']!r}, "
                f"project={delivery_info['project']!r})"
            )
        elif serial in it_asset_by_serial:
            it_info = it_asset_by_serial[serial]
            out_pass = _to_decimal(
                it_info["out_pass_qty"],
                field_name="Out Pass Qty",
                row_num=it_info["row_num"],
            )
            if out_pass > Decimal("0.000"):
                status = "DELIVERED"
                inferred_statuses.append(
                    f"{serial} ({row['item_code']}): status='DELIVERED', "
                    f"current_collection_ref={col_ref!r} (Inventory Tracker Out Pass Qty={out_pass})"
                )
            else:
                inferred_statuses.append(
                    f"{serial} ({row['item_code']}): status='AVAILABLE', "
                    f"current_collection_ref={col_ref!r} (Inventory Tracker Open / Out Pass Qty=0)"
                )

        asset_units.append(
            AssetUnitRecord(
                item_code=row["item_code"],
                serial_number=serial,
                unit_label=row["description"],
                status=status,
                current_collection_ref=col_ref,
            )
        )

    return ExtractedDataset(
        products=products,
        asset_units=asset_units,
        accessory_stock=accessory_stock,
        inferred_statuses=inferred_statuses,
        anomalies=anomalies,
    )


def validate_dataset(dataset: ExtractedDataset, *, strict_counts: bool = True) -> None:
    """Validate domain constraints and expected record counts prior to committing."""
    asset_products = [p for p in dataset.products if p.product_type == "Asset"]
    acc_products = [p for p in dataset.products if p.product_type == "Accessories"]

    if strict_counts:
        if len(asset_products) != EXPECTED_ASSET_PRODUCTS:
            raise ValueError(
                f"Expected {EXPECTED_ASSET_PRODUCTS} Asset products, got {len(asset_products)}"
            )
        if len(acc_products) != EXPECTED_ACCESSORY_PRODUCTS:
            raise ValueError(
                f"Expected {EXPECTED_ACCESSORY_PRODUCTS} Accessories products, "
                f"got {len(acc_products)}"
            )
        if len(dataset.products) != EXPECTED_TOTAL_PRODUCTS:
            raise ValueError(
                f"Expected {EXPECTED_TOTAL_PRODUCTS} total products, got {len(dataset.products)}"
            )
        if len(dataset.asset_units) != EXPECTED_ASSET_UNITS:
            raise ValueError(
                f"Expected {EXPECTED_ASSET_UNITS} asset_units, got {len(dataset.asset_units)}"
            )
        if len(dataset.accessory_stock) != EXPECTED_ACCESSORY_STOCK_ROWS:
            raise ValueError(
                f"Expected {EXPECTED_ACCESSORY_STOCK_ROWS} accessory_stock rows, "
                f"got {len(dataset.accessory_stock)}"
            )

    product_codes = {p.item_code for p in dataset.products}
    if len(product_codes) != len(dataset.products):
        raise ValueError("Duplicate item_code detected in extracted products")

    for p in dataset.products:
        if p.product_type not in ALLOWED_PRODUCT_TYPES:
            raise ValueError(f"Invalid product_type {p.product_type!r} for {p.item_code!r}")
        if not p.item_code or not p.description or not p.uom:
            raise ValueError(f"Blank required product field for {p.item_code!r}")

    for u in dataset.asset_units:
        if u.item_code not in product_codes:
            raise ValueError(
                f"Asset unit {u.serial_number!r} references missing product {u.item_code!r}"
            )
        if u.status not in ALLOWED_ASSET_STATUSES:
            raise ValueError(f"Invalid status {u.status!r} for unit {u.serial_number!r}")

    for s in dataset.accessory_stock:
        if s.item_code not in product_codes:
            raise ValueError(
                f"Accessory stock row {s.item_code!r} references missing product"
            )
        if s.status not in ALLOWED_STOCK_STATUSES:
            raise ValueError(f"Invalid stock status {s.status!r} for {s.item_code!r}")
        if s.total_qty < 0 or s.out_pass_qty < 0 or s.remaining_qty < 0:
            raise ValueError(f"Negative quantity for accessory stock {s.item_code!r}")
        if s.out_pass_qty > s.total_qty or s.remaining_qty != (s.total_qty - s.out_pass_qty):
            raise ValueError(
                f"Balance equation violated for {s.item_code!r} ({s.collection_ref!r})"
            )


def _upsert_products(
    conn: Connection, products: list[ProductRecord], *, dry_run: bool = False
) -> TableUpsertStats:
    """Idempotently upsert products keyed by item_code without burning sequence IDs on no-op re-runs."""
    stats = TableUpsertStats()
    existing_rows = {
        row[0]: row[1:]
        for row in conn.execute(
            text(
                """
                SELECT
                    item_code, description, product_type, is_serialized,
                    uom, category, sub_category, is_active
                FROM products
                """
            )
        ).fetchall()
    }

    insert_stmt = text(
        """
        INSERT INTO products (
            item_code, description, product_type, is_serialized,
            uom, category, sub_category, is_active
        )
        VALUES (
            :item_code, :description, :product_type, :is_serialized,
            :uom, :category, :sub_category, :is_active
        )
        ON CONFLICT (item_code) DO UPDATE SET
            description = EXCLUDED.description,
            product_type = EXCLUDED.product_type,
            is_serialized = EXCLUDED.is_serialized,
            uom = EXCLUDED.uom,
            category = EXCLUDED.category,
            sub_category = EXCLUDED.sub_category,
            is_active = EXCLUDED.is_active
        """
    )
    update_stmt = text(
        """
        UPDATE products
        SET description = :description,
            product_type = :product_type,
            is_serialized = :is_serialized,
            uom = :uom,
            category = :category,
            sub_category = :sub_category,
            is_active = :is_active
        WHERE item_code = :item_code
        """
    )

    for p in products:
        desired = (
            p.description,
            p.product_type,
            p.is_serialized,
            p.uom,
            p.category,
            p.sub_category,
            p.is_active,
        )
        params = {
            "item_code": p.item_code,
            "description": p.description,
            "product_type": p.product_type,
            "is_serialized": p.is_serialized,
            "uom": p.uom,
            "category": p.category,
            "sub_category": p.sub_category,
            "is_active": p.is_active,
        }
        current = existing_rows.get(p.item_code)
        if current is None:
            if not dry_run:
                conn.execute(insert_stmt, params)
            stats.inserted += 1
        elif current == desired:
            stats.unchanged += 1
        else:
            if not dry_run:
                conn.execute(update_stmt, params)
            stats.updated += 1
    return stats


def _upsert_asset_units(
    conn: Connection, units: list[AssetUnitRecord], *, dry_run: bool = False
) -> TableUpsertStats:
    """Idempotently upsert asset_units keyed by serial_number without burning sequence IDs on no-op re-runs."""
    stats = TableUpsertStats()
    existing_rows = {
        row[0]: row[1:]
        for row in conn.execute(
            text(
                """
                SELECT
                    serial_number, item_code, unit_label, status,
                    current_collection_ref, is_active
                FROM asset_units
                """
            )
        ).fetchall()
    }

    insert_stmt = text(
        """
        INSERT INTO asset_units (
            item_code, serial_number, unit_label, status,
            current_collection_ref, is_active
        )
        VALUES (
            :item_code, :serial_number, :unit_label, :status,
            :current_collection_ref, :is_active
        )
        ON CONFLICT (serial_number) DO UPDATE SET
            item_code = EXCLUDED.item_code,
            unit_label = EXCLUDED.unit_label,
            status = EXCLUDED.status,
            current_collection_ref = EXCLUDED.current_collection_ref,
            is_active = EXCLUDED.is_active
        """
    )
    update_stmt = text(
        """
        UPDATE asset_units
        SET item_code = :item_code,
            unit_label = :unit_label,
            status = :status,
            current_collection_ref = :current_collection_ref,
            is_active = :is_active
        WHERE serial_number = :serial_number
        """
    )

    for u in units:
        desired = (
            u.item_code,
            u.unit_label,
            u.status,
            u.current_collection_ref,
            u.is_active,
        )
        params = {
            "item_code": u.item_code,
            "serial_number": u.serial_number,
            "unit_label": u.unit_label,
            "status": u.status,
            "current_collection_ref": u.current_collection_ref,
            "is_active": u.is_active,
        }
        current = existing_rows.get(u.serial_number)
        if current is None:
            if not dry_run:
                conn.execute(insert_stmt, params)
            stats.inserted += 1
        elif current == desired:
            stats.unchanged += 1
        else:
            if not dry_run:
                conn.execute(update_stmt, params)
            stats.updated += 1
    return stats


def _upsert_accessory_stock(
    conn: Connection, rows: list[AccessoryStockRecord], *, dry_run: bool = False
) -> TableUpsertStats:
    """Idempotently upsert accessory_stock rows keyed by (item_code, collection_ref).

    `accessory_stock` intentionally has no UNIQUE constraint on `item_code` so
    an accessory can span multiple Collection Ref# rows. Matching on
    `(item_code, collection_ref)` with `IS NOT DISTINCT FROM` keeps re-runs
    idempotent without adding extra schema constraints.
    """
    stats = TableUpsertStats()
    find_stmt = text(
        """
        SELECT id, total_qty, out_pass_qty, remaining_qty, status, is_active
        FROM accessory_stock
        WHERE item_code = :item_code
          AND collection_ref IS NOT DISTINCT FROM :collection_ref
        ORDER BY id ASC
        """
    )
    insert_stmt = text(
        """
        INSERT INTO accessory_stock (
            item_code, collection_ref, total_qty, out_pass_qty,
            remaining_qty, status, is_active
        )
        VALUES (
            :item_code, :collection_ref, :total_qty, :out_pass_qty,
            :remaining_qty, :status, :is_active
        )
        """
    )
    update_stmt = text(
        """
        UPDATE accessory_stock
        SET total_qty = :total_qty,
            out_pass_qty = :out_pass_qty,
            remaining_qty = :remaining_qty,
            status = :status,
            is_active = :is_active
        WHERE id = :id
        """
    )

    for s in rows:
        matches = conn.execute(
            find_stmt,
            {"item_code": s.item_code, "collection_ref": s.collection_ref},
        ).fetchall()

        if len(matches) > 1:
            raise ValueError(
                f"Ambiguous existing accessory_stock rows ({len(matches)}) for "
                f"({s.item_code!r}, {s.collection_ref!r})"
            )

        if not matches:
            if not dry_run:
                conn.execute(
                    insert_stmt,
                    {
                        "item_code": s.item_code,
                        "collection_ref": s.collection_ref,
                        "total_qty": s.total_qty,
                        "out_pass_qty": s.out_pass_qty,
                        "remaining_qty": s.remaining_qty,
                        "status": s.status,
                        "is_active": s.is_active,
                    },
                )
            stats.inserted += 1
        else:
            existing = matches[0]
            if (
                Decimal(existing[1]).quantize(QUANTIZE_3DP) == s.total_qty
                and Decimal(existing[2]).quantize(QUANTIZE_3DP) == s.out_pass_qty
                and Decimal(existing[3]).quantize(QUANTIZE_3DP) == s.remaining_qty
                and existing[4] == s.status
                and existing[5] == s.is_active
            ):
                stats.unchanged += 1
            else:
                if not dry_run:
                    conn.execute(
                        update_stmt,
                        {
                            "id": existing[0],
                            "total_qty": s.total_qty,
                            "out_pass_qty": s.out_pass_qty,
                            "remaining_qty": s.remaining_qty,
                            "status": s.status,
                            "is_active": s.is_active,
                        },
                    )
                stats.updated += 1

    return stats


def _reset_tables_and_identities(conn: Connection) -> None:
    """Truncate core inventory tables in FK-safe order and restart ID sequences at 1."""
    conn.execute(
        text(
            "TRUNCATE TABLE accessory_stock, asset_units, products RESTART IDENTITY;"
        )
    )


def _sync_sequences_to_max_id(conn: Connection) -> None:
    """Ensure each table's serial sequence points cleanly to MAX(id) for nextval()."""
    for table_name in ("products", "asset_units", "accessory_stock"):
        conn.execute(
            text(
                f"""
                SELECT setval(
                    pg_get_serial_sequence('{table_name}', 'id'),
                    COALESCE((SELECT MAX(id) FROM {table_name}), 1),
                    (SELECT COUNT(*) > 0 FROM {table_name})
                )
                """
            )
        )


def _fetch_id_and_sequence_stats(conn: Connection) -> dict[str, dict[str, Any]]:
    """Return row count, MIN(id), MAX(id), and current sequence value per table."""
    result: dict[str, dict[str, Any]] = {}
    for table_name in ("products", "asset_units", "accessory_stock"):
        bounds = conn.execute(
            text(f"SELECT COUNT(*), MIN(id), MAX(id) FROM {table_name}")
        ).fetchone()
        seq_name = conn.execute(
            text("SELECT pg_get_serial_sequence(:tbl, 'id')"),
            {"tbl": table_name},
        ).scalar_one()
        seq_row = conn.execute(
            text(f"SELECT last_value, is_called FROM {seq_name}")
        ).fetchone()
        result[table_name] = {
            "count": bounds[0],
            "min_id": bounds[1],
            "max_id": bounds[2],
            "sequence": seq_name,
            "seq_last_value": seq_row[0],
            "seq_is_called": seq_row[1],
        }
    return result


def _fetch_post_seed_summary(conn: Connection) -> dict[str, Any]:
    """Query live DB row counts, ID ranges, sequences, and aggregate balances."""
    products_by_type = dict(
        conn.execute(
            text(
                "SELECT product_type, COUNT(*) FROM products "
                "GROUP BY product_type ORDER BY product_type"
            )
        ).fetchall()
    )
    units_by_status = dict(
        conn.execute(
            text(
                "SELECT status, COUNT(*) FROM asset_units "
                "GROUP BY status ORDER BY status"
            )
        ).fetchall()
    )
    units_with_col_ref = conn.execute(
        text(
            "SELECT COUNT(*) FROM asset_units "
            "WHERE current_collection_ref IS NOT NULL"
        )
    ).scalar_one()
    stock_agg = conn.execute(
        text(
            """
            SELECT
                COUNT(*) AS row_count,
                COUNT(DISTINCT item_code) AS unique_item_codes,
                COALESCE(SUM(total_qty), 0) AS sum_total_qty,
                COALESCE(SUM(out_pass_qty), 0) AS sum_out_pass_qty,
                COALESCE(SUM(remaining_qty), 0) AS sum_remaining_qty
            FROM accessory_stock
            """
        )
    ).fetchone()
    stock_by_status = dict(
        conn.execute(
            text(
                "SELECT status, COUNT(*) FROM accessory_stock "
                "GROUP BY status ORDER BY status"
            )
        ).fetchall()
    )
    id_stats = _fetch_id_and_sequence_stats(conn)
    return {
        "products_by_type": products_by_type,
        "products_total": sum(products_by_type.values()),
        "units_by_status": units_by_status,
        "units_total": sum(units_by_status.values()),
        "units_with_col_ref": units_with_col_ref,
        "stock_row_count": stock_agg[0],
        "stock_unique_item_codes": stock_agg[1],
        "stock_sum_total_qty": Decimal(stock_agg[2]).quantize(QUANTIZE_3DP),
        "stock_sum_out_pass_qty": Decimal(stock_agg[3]).quantize(QUANTIZE_3DP),
        "stock_sum_remaining_qty": Decimal(stock_agg[4]).quantize(QUANTIZE_3DP),
        "stock_by_status": stock_by_status,
        "id_stats": id_stats,
    }


def run_seed(
    excel_path: Path,
    *,
    dry_run: bool = False,
    reset_ids: bool = False,
    strict_counts: bool = True,
) -> None:
    """Execute extraction, validation, transactional load, and verification report."""
    if reset_ids and settings.APP_ENV.strip().lower() in {"production", "prod"}:
        raise RuntimeError(
            "Refusing to run --reset-ids when APP_ENV is production. "
            "Truncating tables and resetting primary-key IDs is restricted to "
            "non-production/local environments before external references exist."
        )

    dataset = extract_from_workbook(excel_path)
    validate_dataset(dataset, strict_counts=strict_counts)

    with engine.connect() as conn:
        trans = conn.begin()
        try:
            if dry_run:
                if reset_ids:
                    product_stats = TableUpsertStats(inserted=len(dataset.products))
                    unit_stats = TableUpsertStats(inserted=len(dataset.asset_units))
                    stock_stats = TableUpsertStats(inserted=len(dataset.accessory_stock))
                else:
                    product_stats = _upsert_products(conn, dataset.products, dry_run=True)
                    unit_stats = _upsert_asset_units(conn, dataset.asset_units, dry_run=True)
                    stock_stats = _upsert_accessory_stock(
                        conn, dataset.accessory_stock, dry_run=True
                    )
                summary = _fetch_post_seed_summary(conn)
                trans.rollback()
            else:
                if reset_ids:
                    _reset_tables_and_identities(conn)

                product_stats = _upsert_products(conn, dataset.products, dry_run=False)
                unit_stats = _upsert_asset_units(conn, dataset.asset_units, dry_run=False)
                stock_stats = _upsert_accessory_stock(
                    conn, dataset.accessory_stock, dry_run=False
                )

                if reset_ids:
                    _sync_sequences_to_max_id(conn)

                summary = _fetch_post_seed_summary(conn)

                if reset_ids:
                    expected_ranges = {
                        "products": (1, len(dataset.products)),
                        "asset_units": (1, len(dataset.asset_units)),
                        "accessory_stock": (1, len(dataset.accessory_stock)),
                    }
                    for tbl, (exp_min, exp_max) in expected_ranges.items():
                        st = summary["id_stats"][tbl]
                        if (
                            st["count"] != exp_max
                            or st["min_id"] != exp_min
                            or st["max_id"] != exp_max
                            or st["seq_last_value"] != exp_max
                        ):
                            raise RuntimeError(
                                f"Post-reset ID range verification failed for {tbl}: {st}"
                            )

                trans.commit()
        except Exception:
            trans.rollback()
            raise

    if dry_run:
        mode = (
            "DRY-RUN + RESET-IDS PREVIEW (NO DB WRITES)"
            if reset_ids
            else "DRY-RUN (READ-ONLY PREVIEW, NO DB WRITES)"
        )
    elif reset_ids:
        mode = "COMMITTED (FRESH RESET + RESTART IDENTITY)"
    else:
        mode = "COMMITTED (IDEMPOTENT UPSERT)"

    print("=" * 72)
    print(f"SER INVENTORY SEED REPORT [{mode}]")
    print("=" * 72)
    print(f"Workbook: {excel_path}")
    print(f"APP_ENV : {settings.APP_ENV}")
    print()
    print("Upsert Operations:")
    print(
        f"  products        : inserted={product_stats.inserted:>3}, "
        f"updated={product_stats.updated:>3}, unchanged={product_stats.unchanged:>3}"
    )
    print(
        f"  asset_units     : inserted={unit_stats.inserted:>3}, "
        f"updated={unit_stats.updated:>3}, unchanged={unit_stats.unchanged:>3}"
    )
    print(
        f"  accessory_stock : inserted={stock_stats.inserted:>3}, "
        f"updated={stock_stats.updated:>3}, unchanged={stock_stats.unchanged:>3}"
    )
    print()
    label = "Current DB State (before any writes)" if dry_run else "Post-Load DB Verification"
    print(f"{label}:")
    print(
        f"  products        : total={summary['products_total']} "
        f"{summary['products_by_type']}"
    )
    print(
        f"  asset_units     : total={summary['units_total']} "
        f"{summary['units_by_status']} "
        f"(with current_collection_ref={summary['units_with_col_ref']})"
    )
    print(
        f"  accessory_stock : rows={summary['stock_row_count']}, "
        f"unique_item_codes={summary['stock_unique_item_codes']}, "
        f"status={summary['stock_by_status']}"
    )
    print(
        f"                    total_qty={summary['stock_sum_total_qty']}, "
        f"out_pass_qty={summary['stock_sum_out_pass_qty']}, "
        f"remaining_qty={summary['stock_sum_remaining_qty']}"
    )
    print()
    print("Primary Key ID Ranges & Sequences:")
    for tbl in ("products", "asset_units", "accessory_stock"):
        st = summary["id_stats"][tbl]
        print(
            f"  {tbl:<16}: count={st['count']:>3}, min_id={str(st['min_id']):>4}, "
            f"max_id={str(st['max_id']):>4}, seq={st['sequence']} "
            f"(last_value={st['seq_last_value']}, is_called={st['seq_is_called']})"
        )

    if dataset.inferred_statuses:
        print()
        print(f"Inferred / Tracked Asset Unit Statuses ({len(dataset.inferred_statuses)}):")
        for line in dataset.inferred_statuses:
            print(f"  - {line}")

    if dataset.anomalies:
        print()
        print(f"Excel Data Hygiene & Anomalies ({len(dataset.anomalies)}):")
        for note in dataset.anomalies:
            print(f"  - {note}")
    print("=" * 72)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Idempotently extract and seed products, asset_units, and "
            "accessory_stock from the SER Inventory Excel workbook."
        )
    )
    parser.add_argument(
        "--excel-path",
        type=Path,
        default=DEFAULT_EXCEL_PATH,
        help=f"Path to Excel workbook (default: {DEFAULT_EXCEL_PATH})",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Validate workbook and preview planned operations without writing or bumping sequences.",
    )
    parser.add_argument(
        "--reset-ids",
        "--fresh-seed",
        dest="reset_ids",
        action="store_true",
        help=(
            "DEV/LOCAL ONLY: TRUNCATE accessory_stock, asset_units, products with "
            "RESTART IDENTITY before seeding so IDs start cleanly at 1. Blocked in production."
        ),
    )
    parser.add_argument(
        "--no-strict-counts",
        action="store_true",
        help="Skip exact expected row-count assertions (93/55/81) for non-baseline workbooks.",
    )
    args = parser.parse_args(argv)
    run_seed(
        args.excel_path,
        dry_run=args.dry_run,
        reset_ids=args.reset_ids,
        strict_counts=not args.no_strict_counts,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
