"""Business logic layer for the `accessory_stock` balances module."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy.orm import Session

from app.core.exceptions import NotFoundError, ValidationDomainError
from app.modules.accessory_stock.models import AccessoryStock
from app.modules.accessory_stock.repository import AccessoryStockRepository
from app.modules.accessory_stock.schemas import (
    QUANTIZE_3DP,
    AccessoryStockCreate,
    AccessoryStockResponse,
    AccessoryStockSummaryResponse,
    AccessoryStockUpdate,
    ItemAccessoryStockResponse,
)
from app.modules.products.repository import ProductRepository
from app.shared.enums import AccessoryStockStatus


class AccessoryStockService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.repo = AccessoryStockRepository(db)
        self.product_repo = ProductRepository(db)

    def list_stock(
        self,
        *,
        item_code: str | None = None,
        collection_ref: str | None = None,
        status: AccessoryStockStatus | None = None,
        is_active: bool | None = None,
        search: str | None = None,
        offset: int = 0,
        limit: int = 25,
    ) -> tuple[list[AccessoryStockResponse], int]:
        rows, total = self.repo.list_stock(
            item_code=item_code.strip() if item_code else None,
            collection_ref=collection_ref.strip() if collection_ref else None,
            status=status.value if status is not None else None,
            is_active=is_active,
            search=search,
            offset=offset,
            limit=limit,
        )
        return [self._to_response(row) for row in rows], total

    def get_summary(self) -> AccessoryStockSummaryResponse:
        return AccessoryStockSummaryResponse.model_validate(self.repo.get_summary())

    def get_by_id(self, stock_id: int) -> AccessoryStockResponse:
        row = self.repo.get_by_id_with_product(stock_id)
        if row is None:
            raise NotFoundError(f"Accessory stock row with id={stock_id} was not found.")
        return self._to_response(row)

    def get_by_item_code(
        self,
        item_code: str,
        *,
        is_active: bool | None = None,
    ) -> ItemAccessoryStockResponse:
        cleaned = item_code.strip()
        product = self.product_repo.get_by_item_code(cleaned)
        if product is None:
            raise NotFoundError(f"Product with item_code='{cleaned}' was not found.")

        rows = self.repo.list_by_item_code(cleaned, is_active=is_active)
        total_qty = sum((Decimal(r.total_qty) for r in rows), Decimal("0.000")).quantize(
            QUANTIZE_3DP
        )
        out_pass_qty = sum((Decimal(r.out_pass_qty) for r in rows), Decimal("0.000")).quantize(
            QUANTIZE_3DP
        )
        remaining_qty = sum((Decimal(r.remaining_qty) for r in rows), Decimal("0.000")).quantize(
            QUANTIZE_3DP
        )
        return ItemAccessoryStockResponse(
            item_code=product.item_code,
            product_description=product.description,
            product_uom=product.uom,
            product_category=product.category,
            row_count=len(rows),
            total_qty=total_qty,
            out_pass_qty=out_pass_qty,
            remaining_qty=remaining_qty,
            rows=[self._to_response(r) for r in rows],
        )

    def create_stock(self, payload: AccessoryStockCreate) -> AccessoryStockResponse:
        product = self.product_repo.get_by_item_code(payload.item_code)
        if product is None:
            raise NotFoundError(
                f"Parent product with item_code='{payload.item_code}' was not found."
            )
        if product.is_serialized:
            raise ValidationDomainError(
                f"Product '{payload.item_code}' is serialized and belongs in asset_units, "
                "not accessory_stock.",
                details={"item_code": payload.item_code, "product_type": product.product_type},
            )

        assert payload.remaining_qty is not None
        row = AccessoryStock(
            item_code=payload.item_code,
            collection_ref=payload.collection_ref,
            total_qty=payload.total_qty,
            out_pass_qty=payload.out_pass_qty,
            remaining_qty=payload.remaining_qty,
            status=payload.status.value,
            is_active=payload.is_active,
        )
        self.db.add(row)
        self.db.commit()
        loaded = self.repo.get_by_id_with_product(row.id)
        assert loaded is not None
        return self._to_response(loaded)

    def update_stock(
        self, stock_id: int, payload: AccessoryStockUpdate
    ) -> AccessoryStockResponse:
        row = self.repo.get_by_id_with_product(stock_id)
        if row is None:
            raise NotFoundError(f"Accessory stock row with id={stock_id} was not found.")

        updates = payload.model_dump(exclude_unset=True)
        new_total = Decimal(updates.get("total_qty", row.total_qty)).quantize(QUANTIZE_3DP)
        new_out_pass = Decimal(updates.get("out_pass_qty", row.out_pass_qty)).quantize(
            QUANTIZE_3DP
        )

        if new_out_pass > new_total:
            raise ValidationDomainError(
                "out_pass_qty cannot exceed total_qty.",
                details={
                    "total_qty": str(new_total),
                    "out_pass_qty": str(new_out_pass),
                },
            )

        expected_remaining = (new_total - new_out_pass).quantize(QUANTIZE_3DP)
        if "remaining_qty" in updates and updates["remaining_qty"] is not None:
            supplied_remaining = Decimal(updates["remaining_qty"]).quantize(QUANTIZE_3DP)
            if supplied_remaining != expected_remaining:
                raise ValidationDomainError(
                    "remaining_qty must equal total_qty - out_pass_qty.",
                    details={
                        "total_qty": str(new_total),
                        "out_pass_qty": str(new_out_pass),
                        "expected_remaining_qty": str(expected_remaining),
                        "supplied_remaining_qty": str(supplied_remaining),
                    },
                )
            new_remaining = supplied_remaining
        else:
            new_remaining = expected_remaining

        row.total_qty = new_total
        row.out_pass_qty = new_out_pass
        row.remaining_qty = new_remaining

        if "collection_ref" in updates:
            row.collection_ref = updates["collection_ref"]
        if "status" in updates and updates["status"] is not None:
            row.status = updates["status"].value
        if "is_active" in updates and updates["is_active"] is not None:
            row.is_active = updates["is_active"]

        self.db.commit()
        self.db.refresh(row)
        loaded = self.repo.get_by_id_with_product(row.id)
        assert loaded is not None
        return self._to_response(loaded)

    def soft_delete_stock(self, stock_id: int) -> AccessoryStockResponse:
        row = self.repo.get_by_id_with_product(stock_id)
        if row is None:
            raise NotFoundError(f"Accessory stock row with id={stock_id} was not found.")

        row.is_active = False
        self.db.commit()
        self.db.refresh(row)
        loaded = self.repo.get_by_id_with_product(row.id)
        assert loaded is not None
        return self._to_response(loaded)

    @staticmethod
    def _to_response(row: AccessoryStock) -> AccessoryStockResponse:
        return AccessoryStockResponse(
            id=row.id,
            item_code=row.item_code,
            collection_ref=row.collection_ref,
            total_qty=Decimal(row.total_qty).quantize(QUANTIZE_3DP),
            out_pass_qty=Decimal(row.out_pass_qty).quantize(QUANTIZE_3DP),
            remaining_qty=Decimal(row.remaining_qty).quantize(QUANTIZE_3DP),
            status=AccessoryStockStatus(row.status),
            is_active=row.is_active,
            created_at=row.created_at,
            updated_at=row.updated_at,
            product_description=row.product.description if row.product else None,
            product_uom=row.product.uom if row.product else None,
            product_category=row.product.category if row.product else None,
        )
