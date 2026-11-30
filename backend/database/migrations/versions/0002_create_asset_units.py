"""Create asset_units table for serialized physical equipment units.

Revision ID: 0002_create_asset_units
Revises: 0001_create_products
Create Date: 2026-11-26 09:01:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_create_asset_units"
down_revision: Union[str, Sequence[str], None] = "0001_create_products"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "asset_units",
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
            comment="Parent catalog item_code referencing products.item_code.",
        ),
        sa.Column(
            "serial_number",
            sa.String(length=50),
            nullable=False,
            comment="Unique physical equipment serial number (maps to Excel Eqp Sl.No).",
        ),
        sa.Column(
            "unit_label",
            sa.String(length=150),
            nullable=True,
            comment="Optional unit-specific label or description.",
        ),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'AVAILABLE'"),
            comment="Lifecycle status: AVAILABLE, DELIVERED, RETURNED, or MAINTENANCE.",
        ),
        sa.Column(
            "current_collection_ref",
            sa.String(length=30),
            nullable=True,
            comment="Latest Collection Ref# associated with this unit (e.g., CO-001).",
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
        sa.PrimaryKeyConstraint("id", name="pk_asset_units"),
        sa.ForeignKeyConstraint(
            ["item_code"],
            ["products.item_code"],
            name="fk_asset_units_item_code_products",
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        sa.UniqueConstraint("serial_number", name="uq_asset_units_serial_number"),
        sa.CheckConstraint(
            "length(btrim(serial_number)) > 0",
            name=op.f("ck_asset_units_serial_number_not_blank"),
        ),
        sa.CheckConstraint(
            "status IN ('AVAILABLE', 'DELIVERED', 'RETURNED', 'MAINTENANCE')",
            name=op.f("ck_asset_units_status"),
        ),
        comment="Individual serialized physical equipment units linked to products.item_code.",
    )

    op.create_index("ix_asset_units_item_code", "asset_units", ["item_code"], unique=False)
    op.create_index("ix_asset_units_status", "asset_units", ["status"], unique=False)
    op.create_index(
        "ix_asset_units_current_collection_ref",
        "asset_units",
        ["current_collection_ref"],
        unique=False,
    )
    op.create_index("ix_asset_units_is_active", "asset_units", ["is_active"], unique=False)

    op.execute("DROP TRIGGER IF EXISTS trg_asset_units_set_updated_at ON asset_units;")
    op.execute(
        """
        CREATE TRIGGER trg_asset_units_set_updated_at
        BEFORE UPDATE ON asset_units
        FOR EACH ROW
        EXECUTE FUNCTION public.set_updated_at();
        """
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS trg_asset_units_set_updated_at ON asset_units;")
    op.drop_index("ix_asset_units_is_active", table_name="asset_units")
    op.drop_index("ix_asset_units_current_collection_ref", table_name="asset_units")
    op.drop_index("ix_asset_units_status", table_name="asset_units")
    op.drop_index("ix_asset_units_item_code", table_name="asset_units")
    op.drop_table("asset_units")
