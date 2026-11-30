"""Create products master catalog table and shared updated_at trigger function.

Revision ID: 0001_create_products
Revises:
Create Date: 2026-11-26 09:00:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0001_create_products"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        """
        CREATE OR REPLACE FUNCTION public.set_updated_at()
        RETURNS TRIGGER AS $$
        BEGIN
            NEW.updated_at = CURRENT_TIMESTAMP;
            RETURN NEW;
        END;
        $$ LANGUAGE plpgsql;
        """
    )

    op.create_table(
        "products",
        sa.Column(
            "id",
            sa.Integer(),
            autoincrement=True,
            nullable=False,
            comment="Internal surrogate primary key.",
        ),
        sa.Column(
            "item_code",
            sa.String(length=50),
            nullable=False,
            comment="Unique business/domain SKU identifier from Excel Material List & Inventory Tracker.",
        ),
        sa.Column(
            "description",
            sa.String(length=150),
            nullable=False,
            comment="Catalog item description.",
        ),
        sa.Column(
            "product_type",
            sa.String(length=20),
            nullable=False,
            comment="Domain classification: Asset or Accessories.",
        ),
        sa.Column(
            "is_serialized",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
            comment="True for individually serialized equipment tracked in asset_units.",
        ),
        sa.Column(
            "uom",
            sa.String(length=20),
            nullable=False,
            comment="Unit of measure (e.g., EA, PCS, M, ROLL).",
        ),
        sa.Column(
            "category",
            sa.String(length=50),
            nullable=True,
            comment="Primary equipment/material category.",
        ),
        sa.Column(
            "sub_category",
            sa.String(length=50),
            nullable=True,
            comment="Secondary equipment/material sub-category.",
        ),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
            comment="Soft-delete flag preserving historical auditability.",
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
        sa.PrimaryKeyConstraint("id", name="pk_products"),
        sa.UniqueConstraint("item_code", name="uq_products_item_code"),
        sa.CheckConstraint(
            "length(btrim(item_code)) > 0",
            name=op.f("ck_products_item_code_not_blank"),
        ),
        sa.CheckConstraint(
            "length(btrim(description)) > 0",
            name=op.f("ck_products_description_not_blank"),
        ),
        sa.CheckConstraint(
            "length(btrim(uom)) > 0",
            name=op.f("ck_products_uom_not_blank"),
        ),
        sa.CheckConstraint(
            "product_type IN ('Asset', 'Accessories')",
            name=op.f("ck_products_product_type"),
        ),
        comment="Master product catalog covering serialized Assets and tracked Accessories.",
    )

    op.create_index("ix_products_product_type", "products", ["product_type"], unique=False)
    op.create_index("ix_products_category", "products", ["category"], unique=False)
    op.create_index("ix_products_is_active", "products", ["is_active"], unique=False)

    op.execute("DROP TRIGGER IF EXISTS trg_products_set_updated_at ON products;")
    op.execute(
        """
        CREATE TRIGGER trg_products_set_updated_at
        BEFORE UPDATE ON products
        FOR EACH ROW
        EXECUTE FUNCTION public.set_updated_at();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_products_set_updated_at ON products;")
    op.drop_index("ix_products_is_active", table_name="products")
    op.drop_index("ix_products_category", table_name="products")
    op.drop_index("ix_products_product_type", table_name="products")
    op.drop_table("products")
    op.execute("DROP FUNCTION IF EXISTS public.set_updated_at();")
