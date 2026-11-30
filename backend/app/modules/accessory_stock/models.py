"""SQLAlchemy 2.0 ORM model for the `accessory_stock` balance table."""

from __future__ import annotations

from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Index, Numeric, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql.elements import conv

from database.base import Base, IntPrimaryKeyMixin, SoftDeleteMixin, TimestampMixin

if TYPE_CHECKING:
    from app.modules.products.models import Product


class AccessoryStock(Base, IntPrimaryKeyMixin, SoftDeleteMixin, TimestampMixin):
    """Accessory stock balance row scoped by item_code and optional collection_ref.

    Note: `item_code` is intentionally non-unique because an accessory may span
    multiple `collection_ref` entries from the Excel Inventory Tracker.
    """

    __tablename__ = "accessory_stock"
    __table_args__ = (
        CheckConstraint(
            "total_qty >= 0",
            name=conv("ck_accessory_stock_total_qty_non_negative"),
        ),
        CheckConstraint(
            "out_pass_qty >= 0",
            name=conv("ck_accessory_stock_out_pass_qty_non_negative"),
        ),
        CheckConstraint(
            "remaining_qty >= 0",
            name=conv("ck_accessory_stock_remaining_qty_non_negative"),
        ),
        CheckConstraint(
            "out_pass_qty <= total_qty",
            name=conv("ck_accessory_stock_out_pass_lte_total"),
        ),
        CheckConstraint(
            "remaining_qty = total_qty - out_pass_qty",
            name=conv("ck_accessory_stock_balance_equation"),
        ),
        CheckConstraint(
            "status IN ('OPEN', 'CLOSED')",
            name=conv("ck_accessory_stock_status"),
        ),
        Index("ix_accessory_stock_item_code", "item_code"),
        Index("ix_accessory_stock_collection_ref", "collection_ref"),
        Index("ix_accessory_stock_status", "status"),
        Index("ix_accessory_stock_item_code_collection_ref", "item_code", "collection_ref"),
        Index("ix_accessory_stock_is_active", "is_active"),
        {
            "comment": (
                "Accessory stock balances per Inventory Tracker row "
                "(non-unique item_code across Collection Ref# entries)."
            )
        },
    )

    item_code: Mapped[str] = mapped_column(
        String(50),
        ForeignKey(
            "products.item_code",
            name="fk_accessory_stock_item_code_products",
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        nullable=False,
        comment="Non-unique catalog FK referencing products.item_code (an accessory may span multiple collection_ref rows).",
    )
    collection_ref: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
        comment="Source Collection Ref# from Excel Inventory Tracker (e.g., CO-001, CO-007).",
    )
    total_qty: Mapped[Decimal] = mapped_column(
        Numeric(12, 3),
        nullable=False,
        default=Decimal("0.000"),
        server_default=text("0"),
        comment="Total quantity received/tracked for this accessory row.",
    )
    out_pass_qty: Mapped[Decimal] = mapped_column(
        Numeric(12, 3),
        nullable=False,
        default=Decimal("0.000"),
        server_default=text("0"),
        comment="Quantity currently dispatched / out-passed.",
    )
    remaining_qty: Mapped[Decimal] = mapped_column(
        Numeric(12, 3),
        nullable=False,
        default=Decimal("0.000"),
        server_default=text("0"),
        comment="Remaining available quantity (total_qty - out_pass_qty).",
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="OPEN",
        server_default=text("'OPEN'"),
        comment="Balance row status: OPEN or CLOSED.",
    )

    product: Mapped[Product] = relationship(back_populates="accessory_stock_rows")
