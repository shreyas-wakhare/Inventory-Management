"""Create delivery_orders, delivery_order_items, collection_orders, and collection_order_items tables.

Revision ID: 0005_create_do_and_co
Revises: 0004_create_projects
Create Date: 2026-11-30 08:50:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0005_create_do_and_co"
down_revision: Union[str, Sequence[str], None] = "0004_create_projects"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Outbound Delivery Orders (DO) Header Table
    op.create_table(
        "delivery_orders",
        sa.Column(
            "id",
            sa.Integer(),
            autoincrement=True,
            nullable=False,
            comment="Internal surrogate primary key.",
        ),
        sa.Column(
            "do_number",
            sa.String(length=50),
            nullable=False,
            comment="Unique Delivery Order reference number (e.g., DO-070).",
        ),
        sa.Column(
            "destination_type",
            sa.String(length=20),
            nullable=False,
            comment="Delivery destination classification: TO_PROJECT or TO_SUPPLIER.",
        ),
        sa.Column(
            "project_code",
            sa.String(length=50),
            nullable=True,
            comment="Target project code (required when destination_type = TO_PROJECT).",
        ),
        sa.Column(
            "project_name",
            sa.String(length=150),
            nullable=True,
            comment="Optional display name of the destination project.",
        ),
        sa.Column(
            "supplier_name",
            sa.String(length=150),
            nullable=True,
            comment="Target supplier name (required when destination_type = TO_SUPPLIER).",
        ),
        sa.Column(
            "delivery_date",
            sa.Date(),
            nullable=True,
            comment="Business date of physical delivery dispatch.",
        ),
        sa.Column(
            "remarks",
            sa.Text(),
            nullable=True,
            comment="Optional operational remarks for the delivery order.",
        ),
        sa.Column(
            "created_by",
            sa.String(length=100),
            nullable=True,
            comment="Optional operator identifier who recorded the delivery order.",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
            comment="UTC creation timestamp.",
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
            comment="UTC last-modification timestamp (maintained by trigger).",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_delivery_orders"),
        sa.UniqueConstraint("do_number", name="uq_delivery_orders_do_number"),
        sa.CheckConstraint(
            "length(btrim(do_number)) > 0",
            name=op.f("ck_delivery_orders_do_number_not_blank"),
        ),
        sa.CheckConstraint(
            "destination_type IN ('TO_PROJECT', 'TO_SUPPLIER')",
            name=op.f("ck_delivery_orders_destination_type"),
        ),
        sa.CheckConstraint(
            "(destination_type <> 'TO_PROJECT') OR (project_code IS NOT NULL AND length(btrim(project_code)) > 0)",
            name=op.f("ck_delivery_orders_project_dest_required"),
        ),
        sa.CheckConstraint(
            "(destination_type <> 'TO_SUPPLIER') OR (supplier_name IS NOT NULL AND length(btrim(supplier_name)) > 0)",
            name=op.f("ck_delivery_orders_supplier_dest_required"),
        ),
        comment=(
            "Outbound Delivery Orders (DO) dispatching serialized assets and "
            "accessories to project sites or external suppliers."
        ),
    )

    op.create_index(
        "ix_delivery_orders_destination_type",
        "delivery_orders",
        ["destination_type"],
        unique=False,
    )
    op.create_index(
        "ix_delivery_orders_project_code",
        "delivery_orders",
        ["project_code"],
        unique=False,
    )
    op.create_index(
        "ix_delivery_orders_supplier_name",
        "delivery_orders",
        ["supplier_name"],
        unique=False,
    )
    op.create_index(
        "ix_delivery_orders_delivery_date",
        "delivery_orders",
        ["delivery_date"],
        unique=False,
    )
    op.create_index(
        "ix_delivery_orders_destination_type_created_at",
        "delivery_orders",
        ["destination_type", "created_at"],
        unique=False,
    )

    op.execute("DROP TRIGGER IF EXISTS trg_delivery_orders_set_updated_at ON delivery_orders;")
    op.execute(
        """
        CREATE TRIGGER trg_delivery_orders_set_updated_at
        BEFORE UPDATE ON delivery_orders
        FOR EACH ROW
        EXECUTE FUNCTION public.set_updated_at();
        """
    )

    # 2. Outbound Delivery Order Items Table
    op.create_table(
        "delivery_order_items",
        sa.Column(
            "id",
            sa.Integer(),
            autoincrement=True,
            nullable=False,
            comment="Internal surrogate primary key.",
        ),
        sa.Column(
            "delivery_order_id",
            sa.Integer(),
            nullable=False,
            comment="Parent delivery_orders header record.",
        ),
        sa.Column(
            "item_code",
            sa.String(length=50),
            nullable=False,
            comment="Catalog product item_code dispatched on this line.",
        ),
        sa.Column(
            "line_type",
            sa.String(length=20),
            nullable=False,
            comment="Line item classification: ASSET or ACCESSORY.",
        ),
        sa.Column(
            "asset_unit_id",
            sa.Integer(),
            nullable=True,
            comment="Serialized physical asset unit FK (required when line_type = ASSET).",
        ),
        sa.Column(
            "accessory_stock_id",
            sa.Integer(),
            nullable=True,
            comment="Source accessory_stock balance row FK (required when line_type = ACCESSORY).",
        ),
        sa.Column(
            "qty",
            sa.Numeric(precision=12, scale=3),
            nullable=False,
            comment="Delivered quantity (exact 1.000 for ASSET lines; > 0.000 for ACCESSORY lines).",
        ),
        sa.Column(
            "returned_qty",
            sa.Numeric(precision=12, scale=3),
            nullable=False,
            server_default=sa.text("0.000"),
            comment="Quantity returned via Collection Orders so far (0 <= returned_qty <= qty).",
        ),
        sa.Column(
            "is_returned",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
            comment="True once the delivered line has been fully returned.",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
            comment="UTC creation timestamp.",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_delivery_order_items"),
        sa.ForeignKeyConstraint(
            ["delivery_order_id"],
            ["delivery_orders.id"],
            name="fk_delivery_order_items_delivery_order_id_delivery_orders",
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["item_code"],
            ["products.item_code"],
            name="fk_delivery_order_items_item_code_products",
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["asset_unit_id"],
            ["asset_units.id"],
            name="fk_delivery_order_items_asset_unit_id_asset_units",
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["accessory_stock_id"],
            ["accessory_stock.id"],
            name="fk_delivery_order_items_accessory_stock_id_accessory_stock",
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "line_type IN ('ASSET', 'ACCESSORY')",
            name=op.f("ck_delivery_order_items_line_type"),
        ),
        sa.CheckConstraint(
            "qty > 0",
            name=op.f("ck_delivery_order_items_qty_positive"),
        ),
        sa.CheckConstraint(
            "returned_qty >= 0 AND returned_qty <= qty",
            name=op.f("ck_delivery_order_items_returned_bounds"),
        ),
        sa.CheckConstraint(
            "(line_type <> 'ASSET') OR (asset_unit_id IS NOT NULL AND accessory_stock_id IS NULL AND qty = 1)",
            name=op.f("ck_delivery_order_items_asset_target"),
        ),
        sa.CheckConstraint(
            "(line_type <> 'ACCESSORY') OR (accessory_stock_id IS NOT NULL AND asset_unit_id IS NULL)",
            name=op.f("ck_delivery_order_items_accessory_target"),
        ),
        comment=(
            "Line items detailing dispatched serialized asset units and "
            "accessory stock quantities for a Delivery Order."
        ),
    )

    op.create_index(
        "ix_delivery_order_items_delivery_order_id",
        "delivery_order_items",
        ["delivery_order_id"],
        unique=False,
    )
    op.create_index(
        "ix_delivery_order_items_item_code",
        "delivery_order_items",
        ["item_code"],
        unique=False,
    )
    op.create_index(
        "ix_delivery_order_items_asset_unit_id",
        "delivery_order_items",
        ["asset_unit_id"],
        unique=False,
    )
    op.create_index(
        "ix_delivery_order_items_accessory_stock_id",
        "delivery_order_items",
        ["accessory_stock_id"],
        unique=False,
    )
    op.create_index(
        "ix_delivery_order_items_is_returned",
        "delivery_order_items",
        ["is_returned"],
        unique=False,
    )
    op.create_index(
        "ix_delivery_order_items_delivery_order_id_item_code",
        "delivery_order_items",
        ["delivery_order_id", "item_code"],
        unique=False,
    )

    # 3. Inbound Collection Orders (CO) Header Table
    op.create_table(
        "collection_orders",
        sa.Column(
            "id",
            sa.Integer(),
            autoincrement=True,
            nullable=False,
            comment="Internal surrogate primary key.",
        ),
        sa.Column(
            "co_number",
            sa.String(length=50),
            nullable=False,
            comment="Unique Collection Order reference number (e.g., CO-001).",
        ),
        sa.Column(
            "source_type",
            sa.String(length=20),
            nullable=False,
            comment="Collection source classification: FROM_PROJECT or FROM_SUPPLIER.",
        ),
        sa.Column(
            "project_code",
            sa.String(length=50),
            nullable=True,
            comment="Source project code (required when source_type = FROM_PROJECT).",
        ),
        sa.Column(
            "project_name",
            sa.String(length=150),
            nullable=True,
            comment="Optional display name of the source project.",
        ),
        sa.Column(
            "supplier_name",
            sa.String(length=150),
            nullable=True,
            comment="Source supplier name (required when source_type = FROM_SUPPLIER).",
        ),
        sa.Column(
            "collection_date",
            sa.Date(),
            nullable=True,
            comment="Business date of physical collection receipt.",
        ),
        sa.Column(
            "remarks",
            sa.Text(),
            nullable=True,
            comment="Optional operational remarks for the collection order.",
        ),
        sa.Column(
            "created_by",
            sa.String(length=100),
            nullable=True,
            comment="Optional operator identifier who recorded the collection order.",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
            comment="UTC creation timestamp.",
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
            comment="UTC last-modification timestamp (maintained by trigger).",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_collection_orders"),
        sa.UniqueConstraint("co_number", name="uq_collection_orders_co_number"),
        sa.CheckConstraint(
            "length(btrim(co_number)) > 0",
            name=op.f("ck_collection_orders_co_number_not_blank"),
        ),
        sa.CheckConstraint(
            "source_type IN ('FROM_PROJECT', 'FROM_SUPPLIER')",
            name=op.f("ck_collection_orders_source_type"),
        ),
        sa.CheckConstraint(
            "(source_type <> 'FROM_PROJECT') OR (project_code IS NOT NULL AND length(btrim(project_code)) > 0)",
            name=op.f("ck_collection_orders_project_source_required"),
        ),
        sa.CheckConstraint(
            "(source_type <> 'FROM_SUPPLIER') OR (supplier_name IS NOT NULL AND length(btrim(supplier_name)) > 0)",
            name=op.f("ck_collection_orders_supplier_source_required"),
        ),
        comment=(
            "Inbound Collection Orders (CO) recording equipment returns from "
            "project sites or incoming inventory from external suppliers."
        ),
    )

    op.create_index(
        "ix_collection_orders_source_type",
        "collection_orders",
        ["source_type"],
        unique=False,
    )
    op.create_index(
        "ix_collection_orders_project_code",
        "collection_orders",
        ["project_code"],
        unique=False,
    )
    op.create_index(
        "ix_collection_orders_supplier_name",
        "collection_orders",
        ["supplier_name"],
        unique=False,
    )
    op.create_index(
        "ix_collection_orders_collection_date",
        "collection_orders",
        ["collection_date"],
        unique=False,
    )
    op.create_index(
        "ix_collection_orders_source_type_created_at",
        "collection_orders",
        ["source_type", "created_at"],
        unique=False,
    )

    op.execute(
        "DROP TRIGGER IF EXISTS trg_collection_orders_set_updated_at ON collection_orders;"
    )
    op.execute(
        """
        CREATE TRIGGER trg_collection_orders_set_updated_at
        BEFORE UPDATE ON collection_orders
        FOR EACH ROW
        EXECUTE FUNCTION public.set_updated_at();
        """
    )

    # 4. Inbound Collection Order Items Table
    op.create_table(
        "collection_order_items",
        sa.Column(
            "id",
            sa.Integer(),
            autoincrement=True,
            nullable=False,
            comment="Internal surrogate primary key.",
        ),
        sa.Column(
            "collection_order_id",
            sa.Integer(),
            nullable=False,
            comment="Parent collection_orders header record.",
        ),
        sa.Column(
            "item_code",
            sa.String(length=50),
            nullable=False,
            comment="Catalog product item_code collected on this line.",
        ),
        sa.Column(
            "line_type",
            sa.String(length=20),
            nullable=False,
            comment="Line item classification: ASSET or ACCESSORY.",
        ),
        sa.Column(
            "asset_unit_id",
            sa.Integer(),
            nullable=True,
            comment="Serialized physical asset unit FK (required when line_type = ASSET).",
        ),
        sa.Column(
            "accessory_stock_id",
            sa.Integer(),
            nullable=True,
            comment="Target accessory_stock balance row FK (required when line_type = ACCESSORY).",
        ),
        sa.Column(
            "delivery_order_item_id",
            sa.Integer(),
            nullable=True,
            comment="Optional originating delivery_order_items FK when collecting a project return.",
        ),
        sa.Column(
            "qty",
            sa.Numeric(precision=12, scale=3),
            nullable=False,
            comment="Collected quantity (exact 1.000 for ASSET lines; > 0.000 for ACCESSORY lines).",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
            comment="UTC creation timestamp.",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_collection_order_items"),
        sa.ForeignKeyConstraint(
            ["collection_order_id"],
            ["collection_orders.id"],
            name="fk_collection_order_items_collection_order_id_collection_orders",
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["item_code"],
            ["products.item_code"],
            name="fk_collection_order_items_item_code_products",
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["asset_unit_id"],
            ["asset_units.id"],
            name="fk_collection_order_items_asset_unit_id_asset_units",
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["accessory_stock_id"],
            ["accessory_stock.id"],
            name="fk_collection_order_items_accessory_stock_id_accessory_stock",
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["delivery_order_item_id"],
            ["delivery_order_items.id"],
            name="fk_collection_order_items_delivery_order_item_id_do_items",
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "line_type IN ('ASSET', 'ACCESSORY')",
            name=op.f("ck_collection_order_items_line_type"),
        ),
        sa.CheckConstraint(
            "qty > 0",
            name=op.f("ck_collection_order_items_qty_positive"),
        ),
        sa.CheckConstraint(
            "(line_type <> 'ASSET') OR (asset_unit_id IS NOT NULL AND accessory_stock_id IS NULL AND qty = 1)",
            name=op.f("ck_collection_order_items_asset_target"),
        ),
        sa.CheckConstraint(
            "(line_type <> 'ACCESSORY') OR (accessory_stock_id IS NOT NULL AND asset_unit_id IS NULL)",
            name=op.f("ck_collection_order_items_accessory_target"),
        ),
        comment=(
            "Line items detailing collected serialized asset units and "
            "accessory stock quantities for a Collection Order."
        ),
    )

    op.create_index(
        "ix_collection_order_items_collection_order_id",
        "collection_order_items",
        ["collection_order_id"],
        unique=False,
    )
    op.create_index(
        "ix_collection_order_items_item_code",
        "collection_order_items",
        ["item_code"],
        unique=False,
    )
    op.create_index(
        "ix_collection_order_items_asset_unit_id",
        "collection_order_items",
        ["asset_unit_id"],
        unique=False,
    )
    op.create_index(
        "ix_collection_order_items_accessory_stock_id",
        "collection_order_items",
        ["accessory_stock_id"],
        unique=False,
    )
    op.create_index(
        "ix_collection_order_items_delivery_order_item_id",
        "collection_order_items",
        ["delivery_order_item_id"],
        unique=False,
    )
    op.create_index(
        "ix_collection_order_items_collection_order_id_item_code",
        "collection_order_items",
        ["collection_order_id", "item_code"],
        unique=False,
    )


def downgrade() -> None:
    # 4. Drop Collection Order Items
    op.drop_index(
        "ix_collection_order_items_collection_order_id_item_code",
        table_name="collection_order_items",
    )
    op.drop_index(
        "ix_collection_order_items_delivery_order_item_id",
        table_name="collection_order_items",
    )
    op.drop_index(
        "ix_collection_order_items_accessory_stock_id",
        table_name="collection_order_items",
    )
    op.drop_index(
        "ix_collection_order_items_asset_unit_id",
        table_name="collection_order_items",
    )
    op.drop_index(
        "ix_collection_order_items_item_code",
        table_name="collection_order_items",
    )
    op.drop_index(
        "ix_collection_order_items_collection_order_id",
        table_name="collection_order_items",
    )
    op.drop_table("collection_order_items")

    # 3. Drop Collection Orders
    op.execute(
        "DROP TRIGGER IF EXISTS trg_collection_orders_set_updated_at ON collection_orders;"
    )
    op.drop_index(
        "ix_collection_orders_source_type_created_at",
        table_name="collection_orders",
    )
    op.drop_index("ix_collection_orders_collection_date", table_name="collection_orders")
    op.drop_index("ix_collection_orders_supplier_name", table_name="collection_orders")
    op.drop_index("ix_collection_orders_project_code", table_name="collection_orders")
    op.drop_index("ix_collection_orders_source_type", table_name="collection_orders")
    op.drop_table("collection_orders")

    # 2. Drop Delivery Order Items
    op.drop_index(
        "ix_delivery_order_items_delivery_order_id_item_code",
        table_name="delivery_order_items",
    )
    op.drop_index(
        "ix_delivery_order_items_is_returned",
        table_name="delivery_order_items",
    )
    op.drop_index(
        "ix_delivery_order_items_accessory_stock_id",
        table_name="delivery_order_items",
    )
    op.drop_index(
        "ix_delivery_order_items_asset_unit_id",
        table_name="delivery_order_items",
    )
    op.drop_index(
        "ix_delivery_order_items_item_code",
        table_name="delivery_order_items",
    )
    op.drop_index(
        "ix_delivery_order_items_delivery_order_id",
        table_name="delivery_order_items",
    )
    op.drop_table("delivery_order_items")

    # 1. Drop Delivery Orders
    op.execute(
        "DROP TRIGGER IF EXISTS trg_delivery_orders_set_updated_at ON delivery_orders;"
    )
    op.drop_index(
        "ix_delivery_orders_destination_type_created_at",
        table_name="delivery_orders",
    )
    op.drop_index("ix_delivery_orders_delivery_date", table_name="delivery_orders")
    op.drop_index("ix_delivery_orders_supplier_name", table_name="delivery_orders")
    op.drop_index("ix_delivery_orders_project_code", table_name="delivery_orders")
    op.drop_index("ix_delivery_orders_destination_type", table_name="delivery_orders")
    op.drop_table("delivery_orders")
