"""Create accessory_stock table for collection-scoped accessory stock balances.

Revision ID: 0003_create_accessory_stock
Revises: 0002_create_asset_units
Create Date: 2026-11-26 09:02:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_create_accessory_stock"
down_revision: Union[str, Sequence[str], None] = "0002_create_asset_units"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "accessory_stock",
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
            comment="Non-unique catalog FK referencing products.item_code (an accessory may span multiple collection_ref rows).",
        ),
        sa.Column(
            "collection_ref",
            sa.String(length=30),
            nullable=True,
            comment="Source Collection Ref# from Excel Inventory Tracker (e.g., CO-001, CO-007).",
        ),
        sa.Column(
            "total_qty",
            sa.Numeric(precision=12, scale=3),
            nullable=False,
            server_default=sa.text("0"),
            comment="Total quantity received/tracked for this accessory row.",
        ),
        sa.Column(
            "out_pass_qty",
            sa.Numeric(precision=12, scale=3),
            nullable=False,
            server_default=sa.text("0"),
            comment="Quantity currently dispatched / out-passed.",
        ),
        sa.Column(
            "remaining_qty",
            sa.Numeric(precision=12, scale=3),
            nullable=False,
            server_default=sa.text("0"),
            comment="Remaining available quantity (total_qty - out_pass_qty).",
        ),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'OPEN'"),
            comment="Balance row status: OPEN or CLOSED.",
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
        sa.PrimaryKeyConstraint("id", name="pk_accessory_stock"),
        sa.ForeignKeyConstraint(
            ["item_code"],
            ["products.item_code"],
            name="fk_accessory_stock_item_code_products",
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "total_qty >= 0",
            name=op.f("ck_accessory_stock_total_qty_non_negative"),
        ),
        sa.CheckConstraint(
            "out_pass_qty >= 0",
            name=op.f("ck_accessory_stock_out_pass_qty_non_negative"),
        ),
        sa.CheckConstraint(
            "remaining_qty >= 0",
            name=op.f("ck_accessory_stock_remaining_qty_non_negative"),
        ),
        sa.CheckConstraint(
            "out_pass_qty <= total_qty",
            name=op.f("ck_accessory_stock_out_pass_lte_total"),
        ),
        sa.CheckConstraint(
            "remaining_qty = total_qty - out_pass_qty",
            name=op.f("ck_accessory_stock_balance_equation"),
        ),
        sa.CheckConstraint(
            "status IN ('OPEN', 'CLOSED')",
            name=op.f("ck_accessory_stock_status"),
        ),
        comment="Accessory stock balances per Inventory Tracker row (non-unique item_code across Collection Ref# entries).",
    )

    op.create_index("ix_accessory_stock_item_code", "accessory_stock", ["item_code"], unique=False)
    op.create_index(
        "ix_accessory_stock_collection_ref",
        "accessory_stock",
        ["collection_ref"],
        unique=False,
    )
    op.create_index("ix_accessory_stock_status", "accessory_stock", ["status"], unique=False)
    op.create_index(
        "ix_accessory_stock_item_code_collection_ref",
        "accessory_stock",
        ["item_code", "collection_ref"],
        unique=False,
    )
    op.create_index("ix_accessory_stock_is_active", "accessory_stock", ["is_active"], unique=False)

    op.execute("DROP TRIGGER IF EXISTS trg_accessory_stock_set_updated_at ON accessory_stock;")
    op.execute(
        """
        CREATE TRIGGER trg_accessory_stock_set_updated_at
        BEFORE UPDATE ON accessory_stock
        FOR EACH ROW
        EXECUTE FUNCTION public.set_updated_at();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_accessory_stock_set_updated_at ON accessory_stock;")
    op.drop_index("ix_accessory_stock_is_active", table_name="accessory_stock")
    op.drop_index("ix_accessory_stock_item_code_collection_ref", table_name="accessory_stock")
    op.drop_index("ix_accessory_stock_status", table_name="accessory_stock")
    op.drop_index("ix_accessory_stock_collection_ref", table_name="accessory_stock")
    op.drop_index("ix_accessory_stock_item_code", table_name="accessory_stock")
    op.drop_table("accessory_stock")
