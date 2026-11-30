"""SQLAlchemy 2.0 ORM model for the `asset_units` serialized equipment table."""

from __future__ import annotations

from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql.elements import conv

from database.base import Base, IntPrimaryKeyMixin, SoftDeleteMixin, TimestampMixin

if TYPE_CHECKING:
    from app.modules.products.models import Product


class AssetUnit(Base, IntPrimaryKeyMixin, SoftDeleteMixin, TimestampMixin):
    """Individual serialized physical equipment unit linked to products.item_code."""

    __tablename__ = "asset_units"
    __table_args__ = (
        UniqueConstraint("serial_number", name="uq_asset_units_serial_number"),
        CheckConstraint(
            "length(btrim(serial_number)) > 0",
            name=conv("ck_asset_units_serial_number_not_blank"),
        ),
        CheckConstraint(
            "status IN ('AVAILABLE', 'DELIVERED', 'RETURNED', 'MAINTENANCE')",
            name=conv("ck_asset_units_status"),
        ),
        Index("ix_asset_units_item_code", "item_code"),
        Index("ix_asset_units_status", "status"),
        Index("ix_asset_units_current_collection_ref", "current_collection_ref"),
        Index("ix_asset_units_is_active", "is_active"),
        {"comment": "Individual serialized physical equipment units linked to products.item_code."},
    )

    item_code: Mapped[str] = mapped_column(
        String(50),
        ForeignKey(
            "products.item_code",
            name="fk_asset_units_item_code_products",
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        nullable=False,
        comment="Parent catalog item_code referencing products.item_code.",
    )
    serial_number: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Unique physical equipment serial number (maps to Excel Eqp Sl.No).",
    )
    unit_label: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
        comment="Optional unit-specific label or description.",
    )
    status: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="AVAILABLE",
        server_default=text("'AVAILABLE'"),
        comment="Lifecycle status: AVAILABLE, DELIVERED, RETURNED, or MAINTENANCE.",
    )
    current_collection_ref: Mapped[str | None] = mapped_column(
        String(30),
        nullable=True,
        comment="Latest Collection Ref# associated with this unit (e.g., CO-001).",
    )

    product: Mapped[Product] = relationship(back_populates="asset_units")
