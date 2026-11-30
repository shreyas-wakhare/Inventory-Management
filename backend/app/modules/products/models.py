"""SQLAlchemy 2.0 ORM model for the `products` master catalog table."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql.elements import conv

from database.base import Base, IntPrimaryKeyMixin, SoftDeleteMixin, TimestampMixin

if TYPE_CHECKING:
    from app.modules.accessory_stock.models import AccessoryStock
    from app.modules.asset_units.models import AssetUnit


class Product(Base, IntPrimaryKeyMixin, SoftDeleteMixin, TimestampMixin):
    """Master product catalog covering serialized Assets and tracked Accessories."""

    __tablename__ = "products"
    __table_args__ = (
        UniqueConstraint("item_code", name="uq_products_item_code"),
        CheckConstraint(
            "length(btrim(item_code)) > 0",
            name=conv("ck_products_item_code_not_blank"),
        ),
        CheckConstraint(
            "length(btrim(description)) > 0",
            name=conv("ck_products_description_not_blank"),
        ),
        CheckConstraint(
            "length(btrim(uom)) > 0",
            name=conv("ck_products_uom_not_blank"),
        ),
        CheckConstraint(
            "product_type IN ('Asset', 'Accessories')",
            name=conv("ck_products_product_type"),
        ),
        Index("ix_products_product_type", "product_type"),
        Index("ix_products_category", "category"),
        Index("ix_products_is_active", "is_active"),
        {"comment": "Master product catalog covering serialized Assets and tracked Accessories."},
    )

    item_code: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Unique business/domain SKU identifier from Excel Material List & Inventory Tracker.",
    )
    description: Mapped[str] = mapped_column(
        String(150),
        nullable=False,
        comment="Catalog item description.",
    )
    product_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        comment="Domain classification: Asset or Accessories.",
    )
    is_serialized: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
        comment="True for individually serialized equipment tracked in asset_units.",
    )
    uom: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        comment="Unit of measure (e.g., EA, PCS, M, ROLL).",
    )
    category: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        comment="Primary equipment/material category.",
    )
    sub_category: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        comment="Secondary equipment/material sub-category.",
    )

    asset_units: Mapped[list[AssetUnit]] = relationship(
        back_populates="product",
        passive_deletes=True,
    )
    accessory_stock_rows: Mapped[list[AccessoryStock]] = relationship(
        back_populates="product",
        passive_deletes=True,
    )
