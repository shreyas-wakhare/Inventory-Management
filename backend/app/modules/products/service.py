"""Business logic layer for the `products` master catalog module."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import (
    ConflictError,
    DuplicateBusinessKeyError,
    NotFoundError,
    ValidationDomainError,
)
from app.modules.accessory_stock.models import AccessoryStock
from app.modules.asset_units.models import AssetUnit
from app.modules.products.models import Product
from app.modules.products.repository import ProductLiveQuantities, ProductRepository
from app.modules.products.schemas import (
    InitialAccessoryStockInput,
    ProductCreate,
    ProductDetailResponse,
    ProductResponse,
    ProductSummaryResponse,
    ProductTransitionSummary,
    ProductUpdate,
)
from app.shared.enums import AssetUnitStatus, ProductType


class ProductService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = ProductRepository(db)

    def list_products(
        self,
        *,
        product_type: ProductType | None = None,
        is_serialized: bool | None = None,
        category: str | None = None,
        sub_category: str | None = None,
        is_active: bool | None = None,
        search: str | None = None,
        offset: int = 0,
        limit: int = 25,
    ) -> tuple[list[ProductResponse], int]:
        rows, total = self.repo.list_products_with_quantities(
            product_type=product_type.value if product_type is not None else None,
            is_serialized=is_serialized,
            category=category.strip() if category else None,
            sub_category=sub_category.strip() if sub_category else None,
            is_active=is_active,
            search=search,
            offset=offset,
            limit=limit,
        )
        return [self._to_response(product, quantities) for product, quantities in rows], total

    def get_summary(self) -> ProductSummaryResponse:
        return ProductSummaryResponse.model_validate(self.repo.get_summary())

    def get_by_id(self, product_id: int) -> ProductDetailResponse:
        found = self.repo.get_by_id_with_quantities(product_id)
        if found is None:
            raise NotFoundError(f"Product with id={product_id} was not found.")
        product, quantities = found
        return self._to_detail(product, quantities=quantities)

    def get_by_item_code(self, item_code: str) -> ProductDetailResponse:
        cleaned_code = item_code.strip()
        found = self.repo.get_by_item_code_with_quantities(cleaned_code)
        if found is None:
            raise NotFoundError(f"Product with item_code='{cleaned_code}' was not found.")
        product, quantities = found
        return self._to_detail(product, quantities=quantities)

    def create_product(self, payload: ProductCreate) -> ProductDetailResponse:
        existing = self.repo.get_by_item_code(payload.item_code)
        if existing is not None:
            raise DuplicateBusinessKeyError(
                f"Product with item_code='{payload.item_code}' already exists.",
                details={"item_code": payload.item_code},
            )

        is_serialized = (
            payload.is_serialized
            if payload.is_serialized is not None
            else payload.product_type == ProductType.ASSET
        )

        # Pre-check serial_number collisions before writing anything to the DB
        if payload.initial_units:
            requested_serials = [u.serial_number for u in payload.initial_units]
            existing_serials = list(
                self.db.scalars(
                    select(AssetUnit.serial_number).where(
                        AssetUnit.serial_number.in_(requested_serials)
                    )
                ).all()
            )
            if existing_serials:
                raise DuplicateBusinessKeyError(
                    "One or more serial numbers already exist in asset_units.",
                    details={"duplicate_serial_numbers": sorted(existing_serials)},
                )

        try:
            product = Product(
                item_code=payload.item_code,
                description=payload.description,
                product_type=payload.product_type.value,
                is_serialized=is_serialized,
                uom=payload.uom,
                category=payload.category,
                sub_category=payload.sub_category,
                is_active=payload.is_active,
            )
            self.db.add(product)
            # Flush so `products.item_code` satisfies FKs for child rows in the same transaction.
            self.db.flush()

            # 1. Non-serialized Accessories: atomically initialize accessory_stock row
            if (
                payload.product_type == ProductType.ACCESSORIES
                and not is_serialized
                and (payload.initialize_stock or payload.initial_stock is not None)
            ):
                stock_spec = payload.initial_stock or InitialAccessoryStockInput()
                assert stock_spec.remaining_qty is not None

                existing_stock_stmt = select(AccessoryStock.id).where(
                    AccessoryStock.item_code == product.item_code,
                    (
                        AccessoryStock.collection_ref == stock_spec.collection_ref
                        if stock_spec.collection_ref is not None
                        else AccessoryStock.collection_ref.is_(None)
                    ),
                )
                if self.db.scalar(existing_stock_stmt) is None:
                    self.db.add(
                        AccessoryStock(
                            item_code=product.item_code,
                            collection_ref=stock_spec.collection_ref,
                            total_qty=Decimal(stock_spec.total_qty),
                            out_pass_qty=Decimal(stock_spec.out_pass_qty),
                            remaining_qty=Decimal(stock_spec.remaining_qty),
                            status=stock_spec.status.value,
                            is_active=product.is_active,
                        )
                    )

            # 2. Serialized Assets: atomically create any supplied initial asset_units
            if payload.product_type == ProductType.ASSET and is_serialized and payload.initial_units:
                for unit_spec in payload.initial_units:
                    self.db.add(
                        AssetUnit(
                            item_code=product.item_code,
                            serial_number=unit_spec.serial_number,
                            unit_label=unit_spec.unit_label,
                            status=unit_spec.status.value,
                            current_collection_ref=unit_spec.current_collection_ref,
                            is_active=product.is_active,
                        )
                    )

            self.db.commit()
            self.db.refresh(product)
        except Exception:
            self.db.rollback()
            raise

        return self._to_detail(product)

    def update_product(self, product_id: int, payload: ProductUpdate) -> ProductDetailResponse:
        product = self.repo.get_by_id(Product, product_id)
        if product is None:
            raise NotFoundError(f"Product with id={product_id} was not found.")

        updates = payload.model_dump(exclude_unset=True)
        confirm_type_change = bool(updates.pop("confirm_type_change", False))

        previous_type = ProductType(product.product_type)
        target_type = (
            ProductType(updates["product_type"])
            if "product_type" in updates and updates["product_type"] is not None
            else previous_type
        )
        type_changed = target_type != previous_type

        # Keep product_type and is_serialized strictly consistent on transitions
        if type_changed:
            expected_serialized = target_type == ProductType.ASSET
            if "is_serialized" in updates and updates["is_serialized"] is not None:
                if bool(updates["is_serialized"]) != expected_serialized:
                    raise ValidationDomainError(
                        f"product_type='{target_type.value}' requires "
                        f"is_serialized={str(expected_serialized).lower()}.",
                        details={
                            "product_type": target_type.value,
                            "expected_is_serialized": expected_serialized,
                        },
                    )
            updates["is_serialized"] = expected_serialized
            updates["product_type"] = target_type.value
        elif "product_type" in updates and updates["product_type"] is not None:
            updates["product_type"] = target_type.value

        transition_summary: ProductTransitionSummary | None = None

        try:
            if type_changed and target_type == ProductType.ACCESSORIES:
                transition_summary = self._transition_asset_to_accessories(
                    product,
                    confirm_type_change=confirm_type_change,
                    next_is_active=bool(updates.get("is_active", product.is_active)),
                )
            elif type_changed and target_type == ProductType.ASSET:
                transition_summary = self._transition_accessories_to_asset(
                    product,
                    confirm_type_change=confirm_type_change,
                )

            for field_name, value in updates.items():
                setattr(product, field_name, value)

            self.db.commit()
            self.db.refresh(product)
        except Exception:
            self.db.rollback()
            raise

        return self._to_detail(product, transition_summary=transition_summary)

    def _transition_asset_to_accessories(
        self,
        product: Product,
        *,
        confirm_type_change: bool,
        next_is_active: bool,
    ) -> ProductTransitionSummary:
        all_units = list(
            self.db.scalars(
                select(AssetUnit)
                .where(AssetUnit.item_code == product.item_code)
                .order_by(AssetUnit.id.asc())
            ).all()
        )
        active_units = [u for u in all_units if u.is_active]
        delivered_units = [
            u for u in active_units if u.status == AssetUnitStatus.DELIVERED.value
        ]
        if delivered_units:
            raise ConflictError(
                f"Cannot convert '{product.item_code}' from Asset to Accessories while "
                f"{len(delivered_units)} serialized unit(s) are DELIVERED. "
                "Return delivered unit(s) first.",
                details={
                    "reason": "ACTIVE_DELIVERED_UNITS_EXIST",
                    "delivered_serial_numbers": [u.serial_number for u in delivered_units],
                },
            )

        if active_units and not confirm_type_change:
            raise ConflictError(
                f"Product '{product.item_code}' has {len(active_units)} active serialized "
                "asset unit(s). Confirm type change to soft-deactivate those asset units "
                "and initialize Accessory Stock.",
                details={
                    "reason": "TYPE_CHANGE_CONFIRMATION_REQUIRED",
                    "transition": "Asset->Accessories",
                    "active_asset_unit_count": len(active_units),
                    "serial_numbers": [u.serial_number for u in active_units],
                },
            )

        deactivated_units = 0
        for unit in active_units:
            unit.is_active = False
            deactivated_units += 1

        existing_stock_rows = list(
            self.db.scalars(
                select(AccessoryStock)
                .where(AccessoryStock.item_code == product.item_code)
                .order_by(AccessoryStock.id.asc())
            ).all()
        )
        active_stock_rows = [r for r in existing_stock_rows if r.is_active]

        initialized_stock = False
        reactivated_stock = 0
        if not active_stock_rows:
            if existing_stock_rows:
                # Restore previously soft-archived stock rows instead of duplicating
                for row in existing_stock_rows:
                    row.is_active = next_is_active
                    reactivated_stock += 1
            else:
                self.db.add(
                    AccessoryStock(
                        item_code=product.item_code,
                        collection_ref=None,
                        total_qty=Decimal("0.000"),
                        out_pass_qty=Decimal("0.000"),
                        remaining_qty=Decimal("0.000"),
                        status="OPEN",
                        is_active=next_is_active,
                    )
                )
                initialized_stock = True

        return ProductTransitionSummary(
            previous_product_type=ProductType.ASSET,
            new_product_type=ProductType.ACCESSORIES,
            initialized_accessory_stock=initialized_stock,
            reactivated_accessory_stock_count=reactivated_stock,
            deactivated_asset_units_count=deactivated_units,
            deactivated_accessory_stock_count=0,
            preserved_asset_units_count=len(all_units),
            preserved_accessory_stock_count=len(existing_stock_rows) + (1 if initialized_stock else 0),
        )

    def _transition_accessories_to_asset(
        self,
        product: Product,
        *,
        confirm_type_change: bool,
    ) -> ProductTransitionSummary:
        all_stock_rows = list(
            self.db.scalars(
                select(AccessoryStock)
                .where(AccessoryStock.item_code == product.item_code)
                .order_by(AccessoryStock.id.asc())
            ).all()
        )
        active_stock_rows = [r for r in all_stock_rows if r.is_active]

        out_passed_rows = [
            r for r in active_stock_rows if Decimal(r.out_pass_qty) > Decimal("0.000")
        ]
        if out_passed_rows:
            total_out_pass = sum(
                (Decimal(r.out_pass_qty) for r in out_passed_rows),
                Decimal("0.000"),
            )
            raise ConflictError(
                f"Cannot convert '{product.item_code}' from Accessories to Asset while "
                f"out_pass_qty={total_out_pass:.3f} is dispatched on active Accessory Stock row(s).",
                details={
                    "reason": "ACTIVE_OUT_PASS_STOCK_EXISTS",
                    "out_pass_row_ids": [r.id for r in out_passed_rows],
                    "out_pass_qty": f"{total_out_pass:.3f}",
                },
            )

        non_zero_rows = [
            r
            for r in active_stock_rows
            if Decimal(r.total_qty) > Decimal("0.000")
            or Decimal(r.remaining_qty) > Decimal("0.000")
        ]
        if non_zero_rows and not confirm_type_change:
            total_qty = sum((Decimal(r.total_qty) for r in non_zero_rows), Decimal("0.000"))
            remaining_qty = sum(
                (Decimal(r.remaining_qty) for r in non_zero_rows),
                Decimal("0.000"),
            )
            raise ConflictError(
                f"Product '{product.item_code}' has {len(non_zero_rows)} active Accessory Stock "
                f"row(s) with non-zero balance (remaining_qty={remaining_qty:.3f}). "
                "Confirm type change to soft-archive those stock rows before converting to Asset.",
                details={
                    "reason": "TYPE_CHANGE_CONFIRMATION_REQUIRED",
                    "transition": "Accessories->Asset",
                    "active_stock_row_count": len(active_stock_rows),
                    "total_qty": f"{total_qty:.3f}",
                    "remaining_qty": f"{remaining_qty:.3f}",
                },
            )

        deactivated_stock = 0
        for row in active_stock_rows:
            row.is_active = False
            deactivated_stock += 1

        all_units_count = len(
            list(
                self.db.scalars(
                    select(AssetUnit.id).where(AssetUnit.item_code == product.item_code)
                ).all()
            )
        )

        return ProductTransitionSummary(
            previous_product_type=ProductType.ACCESSORIES,
            new_product_type=ProductType.ASSET,
            initialized_accessory_stock=False,
            reactivated_accessory_stock_count=0,
            deactivated_asset_units_count=0,
            deactivated_accessory_stock_count=deactivated_stock,
            preserved_asset_units_count=all_units_count,
            preserved_accessory_stock_count=len(all_stock_rows),
        )

    def soft_delete_product(self, product_id: int) -> ProductResponse:
        product = self.repo.get_by_id(Product, product_id)
        if product is None:
            raise NotFoundError(f"Product with id={product_id} was not found.")

        product.is_active = False
        self.db.commit()
        self.db.refresh(product)
        quantities = self.repo.get_live_quantities(product.item_code)
        return self._to_response(product, quantities)

    @staticmethod
    def _to_response(
        product: Product,
        quantities: ProductLiveQuantities,
    ) -> ProductResponse:
        return ProductResponse(
            id=product.id,
            item_code=product.item_code,
            description=product.description,
            product_type=ProductType(product.product_type),
            is_serialized=product.is_serialized,
            uom=product.uom,
            category=product.category,
            sub_category=product.sub_category,
            is_active=product.is_active,
            created_at=product.created_at,
            updated_at=product.updated_at,
            active_units_count=quantities.active_units_count,
            available_units_count=quantities.available_units_count,
            delivered_units_count=quantities.delivered_units_count,
            stock_total_qty=quantities.stock_total_qty,
            stock_out_pass_qty=quantities.stock_out_pass_qty,
            stock_remaining_qty=quantities.stock_remaining_qty,
            stock_rows_count=quantities.stock_rows_count,
        )

    def _to_detail(
        self,
        product: Product,
        *,
        quantities: ProductLiveQuantities | None = None,
        transition_summary: ProductTransitionSummary | None = None,
    ) -> ProductDetailResponse:
        resolved = quantities or self.repo.get_live_quantities(product.item_code)
        base = self._to_response(product, resolved)
        return ProductDetailResponse(
            **base.model_dump(),
            asset_unit_count=resolved.active_units_count,
            accessory_stock_row_count=resolved.stock_rows_count,
            transition_summary=transition_summary,
        )
