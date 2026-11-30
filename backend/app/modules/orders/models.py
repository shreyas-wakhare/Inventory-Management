"""SQLAlchemy 2.0 ORM models for Delivery Orders (DO) and Collection Orders (CO)."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql.elements import conv

from database.base import Base, IntPrimaryKeyMixin, TimestampMixin

if TYPE_CHECKING:
    from app.modules.accessory_stock.models import AccessoryStock
    from app.modules.asset_units.models import AssetUnit
    from app.modules.products.models import Product


class DeliveryOrder(Base, IntPrimaryKeyMixin, TimestampMixin):
    """Outbound Delivery Order (DO) header targeting a project site or external supplier."""

    __tablename__ = "delivery_orders"
    __table_args__ = (
        UniqueConstraint("do_number", name="uq_delivery_orders_do_number"),
        CheckConstraint(
            "length(btrim(do_number)) > 0",
            name=conv("ck_delivery_orders_do_number_not_blank"),
        ),
        CheckConstraint(
            "destination_type IN ('TO_PROJECT', 'TO_SUPPLIER')",
            name=conv("ck_delivery_orders_destination_type"),
        ),
        CheckConstraint(
            "(destination_type <> 'TO_PROJECT') OR (project_code IS NOT NULL AND length(btrim(project_code)) > 0)",
            name=conv("ck_delivery_orders_project_dest_required"),
        ),
        CheckConstraint(
            "(destination_type <> 'TO_SUPPLIER') OR (supplier_name IS NOT NULL AND length(btrim(supplier_name)) > 0)",
            name=conv("ck_delivery_orders_supplier_dest_required"),
        ),
        Index("ix_delivery_orders_destination_type", "destination_type"),
        Index("ix_delivery_orders_project_code", "project_code"),
        Index("ix_delivery_orders_supplier_name", "supplier_name"),
        Index("ix_delivery_orders_delivery_date", "delivery_date"),
        Index(
            "ix_delivery_orders_destination_type_created_at",
            "destination_type",
            "created_at",
        ),
        {
            "comment": (
                "Outbound Delivery Orders (DO) dispatching serialized assets and "
                "accessories to project sites or external suppliers."
            )
        },
    )

    do_number: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Unique Delivery Order reference number (e.g., DO-070).",
    )
    destination_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        comment="Delivery destination classification: TO_PROJECT or TO_SUPPLIER.",
    )
    project_code: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        comment="Target project code (required when destination_type = TO_PROJECT).",
    )
    project_name: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
        comment="Optional display name of the destination project.",
    )
    supplier_name: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
        comment="Target supplier name (required when destination_type = TO_SUPPLIER).",
    )
    delivery_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
        comment="Business date of physical delivery dispatch.",
    )
    remarks: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Optional operational remarks for the delivery order.",
    )
    created_by: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="Optional operator identifier who recorded the delivery order.",
    )

    items: Mapped[list[DeliveryOrderItem]] = relationship(
        back_populates="delivery_order",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class DeliveryOrderItem(Base, IntPrimaryKeyMixin):
    """Line item belonging to an outbound Delivery Order (DO)."""

    __tablename__ = "delivery_order_items"
    __table_args__ = (
        CheckConstraint(
            "line_type IN ('ASSET', 'ACCESSORY')",
            name=conv("ck_delivery_order_items_line_type"),
        ),
        CheckConstraint(
            "qty > 0",
            name=conv("ck_delivery_order_items_qty_positive"),
        ),
        CheckConstraint(
            "returned_qty >= 0 AND returned_qty <= qty",
            name=conv("ck_delivery_order_items_returned_bounds"),
        ),
        CheckConstraint(
            "(line_type <> 'ASSET') OR (asset_unit_id IS NOT NULL AND accessory_stock_id IS NULL AND qty = 1)",
            name=conv("ck_delivery_order_items_asset_target"),
        ),
        CheckConstraint(
            "(line_type <> 'ACCESSORY') OR (accessory_stock_id IS NOT NULL AND asset_unit_id IS NULL)",
            name=conv("ck_delivery_order_items_accessory_target"),
        ),
        Index("ix_delivery_order_items_delivery_order_id", "delivery_order_id"),
        Index("ix_delivery_order_items_item_code", "item_code"),
        Index("ix_delivery_order_items_asset_unit_id", "asset_unit_id"),
        Index("ix_delivery_order_items_accessory_stock_id", "accessory_stock_id"),
        Index("ix_delivery_order_items_is_returned", "is_returned"),
        Index(
            "ix_delivery_order_items_delivery_order_id_item_code",
            "delivery_order_id",
            "item_code",
        ),
        {
            "comment": (
                "Line items detailing dispatched serialized asset units and "
                "accessory stock quantities for a Delivery Order."
            )
        },
    )

    delivery_order_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey(
            "delivery_orders.id",
            name="fk_delivery_order_items_delivery_order_id_delivery_orders",
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        nullable=False,
        comment="Parent delivery_orders header record.",
    )
    item_code: Mapped[str] = mapped_column(
        String(50),
        ForeignKey(
            "products.item_code",
            name="fk_delivery_order_items_item_code_products",
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        nullable=False,
        comment="Catalog product item_code dispatched on this line.",
    )
    line_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        comment="Line item classification: ASSET or ACCESSORY.",
    )
    asset_unit_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey(
            "asset_units.id",
            name="fk_delivery_order_items_asset_unit_id_asset_units",
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        nullable=True,
        comment="Serialized physical asset unit FK (required when line_type = ASSET).",
    )
    accessory_stock_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey(
            "accessory_stock.id",
            name="fk_delivery_order_items_accessory_stock_id_accessory_stock",
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        nullable=True,
        comment="Source accessory_stock balance row FK (required when line_type = ACCESSORY).",
    )
    qty: Mapped[Decimal] = mapped_column(
        Numeric(12, 3),
        nullable=False,
        comment="Delivered quantity (exact 1.000 for ASSET lines; > 0.000 for ACCESSORY lines).",
    )
    returned_qty: Mapped[Decimal] = mapped_column(
        Numeric(12, 3),
        nullable=False,
        default=Decimal("0.000"),
        server_default=text("0.000"),
        comment="Quantity returned via Collection Orders so far (0 <= returned_qty <= qty).",
    )
    is_returned: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
        comment="True once the delivered line has been fully returned.",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("CURRENT_TIMESTAMP"),
        nullable=False,
        comment="UTC creation timestamp.",
    )

    delivery_order: Mapped[DeliveryOrder] = relationship(back_populates="items")
    product: Mapped[Product] = relationship()
    asset_unit: Mapped[AssetUnit | None] = relationship()
    accessory_stock: Mapped[AccessoryStock | None] = relationship()
    collection_items: Mapped[list[CollectionOrderItem]] = relationship(
        back_populates="delivery_order_item",
        passive_deletes=True,
    )


class CollectionOrder(Base, IntPrimaryKeyMixin, TimestampMixin):
    """Inbound Collection Order (CO) header receiving returns from projects or stock from suppliers."""

    __tablename__ = "collection_orders"
    __table_args__ = (
        UniqueConstraint("co_number", name="uq_collection_orders_co_number"),
        CheckConstraint(
            "length(btrim(co_number)) > 0",
            name=conv("ck_collection_orders_co_number_not_blank"),
        ),
        CheckConstraint(
            "source_type IN ('FROM_PROJECT', 'FROM_SUPPLIER')",
            name=conv("ck_collection_orders_source_type"),
        ),
        CheckConstraint(
            "(source_type <> 'FROM_PROJECT') OR (project_code IS NOT NULL AND length(btrim(project_code)) > 0)",
            name=conv("ck_collection_orders_project_source_required"),
        ),
        CheckConstraint(
            "(source_type <> 'FROM_SUPPLIER') OR (supplier_name IS NOT NULL AND length(btrim(supplier_name)) > 0)",
            name=conv("ck_collection_orders_supplier_source_required"),
        ),
        Index("ix_collection_orders_source_type", "source_type"),
        Index("ix_collection_orders_project_code", "project_code"),
        Index("ix_collection_orders_supplier_name", "supplier_name"),
        Index("ix_collection_orders_collection_date", "collection_date"),
        Index(
            "ix_collection_orders_source_type_created_at",
            "source_type",
            "created_at",
        ),
        {
            "comment": (
                "Inbound Collection Orders (CO) recording equipment returns from "
                "project sites or incoming inventory from external suppliers."
            )
        },
    )

    co_number: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        comment="Unique Collection Order reference number (e.g., CO-001).",
    )
    source_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        comment="Collection source classification: FROM_PROJECT or FROM_SUPPLIER.",
    )
    project_code: Mapped[str | None] = mapped_column(
        String(50),
        nullable=True,
        comment="Source project code (required when source_type = FROM_PROJECT).",
    )
    project_name: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
        comment="Optional display name of the source project.",
    )
    supplier_name: Mapped[str | None] = mapped_column(
        String(150),
        nullable=True,
        comment="Source supplier name (required when source_type = FROM_SUPPLIER).",
    )
    collection_date: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
        comment="Business date of physical collection receipt.",
    )
    remarks: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="Optional operational remarks for the collection order.",
    )
    created_by: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        comment="Optional operator identifier who recorded the collection order.",
    )

    items: Mapped[list[CollectionOrderItem]] = relationship(
        back_populates="collection_order",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class CollectionOrderItem(Base, IntPrimaryKeyMixin):
    """Line item belonging to an inbound Collection Order (CO)."""

    __tablename__ = "collection_order_items"
    __table_args__ = (
        CheckConstraint(
            "line_type IN ('ASSET', 'ACCESSORY')",
            name=conv("ck_collection_order_items_line_type"),
        ),
        CheckConstraint(
            "qty > 0",
            name=conv("ck_collection_order_items_qty_positive"),
        ),
        CheckConstraint(
            "(line_type <> 'ASSET') OR (asset_unit_id IS NOT NULL AND accessory_stock_id IS NULL AND qty = 1)",
            name=conv("ck_collection_order_items_asset_target"),
        ),
        CheckConstraint(
            "(line_type <> 'ACCESSORY') OR (accessory_stock_id IS NOT NULL AND asset_unit_id IS NULL)",
            name=conv("ck_collection_order_items_accessory_target"),
        ),
        Index("ix_collection_order_items_collection_order_id", "collection_order_id"),
        Index("ix_collection_order_items_item_code", "item_code"),
        Index("ix_collection_order_items_asset_unit_id", "asset_unit_id"),
        Index("ix_collection_order_items_accessory_stock_id", "accessory_stock_id"),
        Index("ix_collection_order_items_delivery_order_item_id", "delivery_order_item_id"),
        Index(
            "ix_collection_order_items_collection_order_id_item_code",
            "collection_order_id",
            "item_code",
        ),
        {
            "comment": (
                "Line items detailing collected serialized asset units and "
                "accessory stock quantities for a Collection Order."
            )
        },
    )

    collection_order_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey(
            "collection_orders.id",
            name="fk_collection_order_items_collection_order_id_collection_orders",
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        nullable=False,
        comment="Parent collection_orders header record.",
    )
    item_code: Mapped[str] = mapped_column(
        String(50),
        ForeignKey(
            "products.item_code",
            name="fk_collection_order_items_item_code_products",
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        nullable=False,
        comment="Catalog product item_code collected on this line.",
    )
    line_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        comment="Line item classification: ASSET or ACCESSORY.",
    )
    asset_unit_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey(
            "asset_units.id",
            name="fk_collection_order_items_asset_unit_id_asset_units",
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        nullable=True,
        comment="Serialized physical asset unit FK (required when line_type = ASSET).",
    )
    accessory_stock_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey(
            "accessory_stock.id",
            name="fk_collection_order_items_accessory_stock_id_accessory_stock",
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        nullable=True,
        comment="Target accessory_stock balance row FK (required when line_type = ACCESSORY).",
    )
    delivery_order_item_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey(
            "delivery_order_items.id",
            name="fk_collection_order_items_delivery_order_item_id_do_items",
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        nullable=True,
        comment="Optional originating delivery_order_items FK when collecting a project return.",
    )
    qty: Mapped[Decimal] = mapped_column(
        Numeric(12, 3),
        nullable=False,
        comment="Collected quantity (exact 1.000 for ASSET lines; > 0.000 for ACCESSORY lines).",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("CURRENT_TIMESTAMP"),
        nullable=False,
        comment="UTC creation timestamp.",
    )

    collection_order: Mapped[CollectionOrder] = relationship(back_populates="items")
    product: Mapped[Product] = relationship()
    asset_unit: Mapped[AssetUnit | None] = relationship()
    accessory_stock: Mapped[AccessoryStock | None] = relationship()
    delivery_order_item: Mapped[DeliveryOrderItem | None] = relationship(
        back_populates="collection_items"
    )
