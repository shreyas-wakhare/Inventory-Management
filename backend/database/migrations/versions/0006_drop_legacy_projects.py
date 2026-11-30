"""Drop legacy projects, project_allocations, and project_allocation_items tables.

Revision ID: 0006_drop_legacy_projects
Revises: 0005_create_do_and_co
Create Date: 2026-11-30 09:32:00.000000
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0006_drop_legacy_projects"
down_revision: Union[str, Sequence[str], None] = "0005_create_do_and_co"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # 1. Drop child table: project_allocation_items
    op.drop_index(
        "ix_project_allocation_items_is_returned",
        table_name="project_allocation_items",
    )
    op.drop_index(
        "ix_project_allocation_items_allocation_id_item_code",
        table_name="project_allocation_items",
    )
    op.drop_index(
        "ix_project_allocation_items_accessory_stock_id",
        table_name="project_allocation_items",
    )
    op.drop_index(
        "ix_project_allocation_items_asset_unit_id",
        table_name="project_allocation_items",
    )
    op.drop_index(
        "ix_project_allocation_items_item_code",
        table_name="project_allocation_items",
    )
    op.drop_index(
        "ix_project_allocation_items_allocation_id",
        table_name="project_allocation_items",
    )
    op.drop_table("project_allocation_items")

    # 2. Drop batch header table: project_allocations
    op.drop_index(
        "ix_project_allocations_project_id_created_at",
        table_name="project_allocations",
    )
    op.drop_index(
        "ix_project_allocations_project_id",
        table_name="project_allocations",
    )
    op.drop_table("project_allocations")

    # 3. Drop master table: projects (trigger + indexes + table)
    op.execute("DROP TRIGGER IF EXISTS trg_projects_set_updated_at ON projects;")
    op.drop_index("ix_projects_is_active", table_name="projects")
    op.drop_index("ix_projects_status", table_name="projects")
    op.drop_table("projects")


def downgrade() -> None:
    # 1. Recreate projects table
    op.create_table(
        "projects",
        sa.Column(
            "id",
            sa.Integer(),
            autoincrement=True,
            nullable=False,
            comment="Internal surrogate primary key.",
        ),
        sa.Column(
            "project_code",
            sa.String(length=50),
            nullable=False,
            comment="Unique business project code (e.g., Ps020D, Ps019R, Ps686D).",
        ),
        sa.Column(
            "name",
            sa.String(length=150),
            nullable=False,
            comment="Project display name or client title.",
        ),
        sa.Column(
            "site_location",
            sa.String(length=150),
            nullable=True,
            comment="Physical project site or emirate location.",
        ),
        sa.Column(
            "status",
            sa.String(length=20),
            nullable=False,
            server_default=sa.text("'ACTIVE'"),
            comment="Project lifecycle status: ACTIVE, ON_HOLD, COMPLETED, or ARCHIVED.",
        ),
        sa.Column(
            "notes",
            sa.Text(),
            nullable=True,
            comment="Optional operational remarks or project notes.",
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
        sa.PrimaryKeyConstraint("id", name="pk_projects"),
        sa.UniqueConstraint("project_code", name="uq_projects_project_code"),
        sa.CheckConstraint(
            "length(btrim(project_code)) > 0",
            name=op.f("ck_projects_project_code_not_blank"),
        ),
        sa.CheckConstraint(
            "length(btrim(name)) > 0",
            name=op.f("ck_projects_name_not_blank"),
        ),
        sa.CheckConstraint(
            "status IN ('ACTIVE', 'ON_HOLD', 'COMPLETED', 'ARCHIVED')",
            name=op.f("ck_projects_status"),
        ),
        comment="Master project registry for inventory allotment and site tracking.",
    )
    op.create_index("ix_projects_status", "projects", ["status"], unique=False)
    op.create_index("ix_projects_is_active", "projects", ["is_active"], unique=False)
    op.execute("DROP TRIGGER IF EXISTS trg_projects_set_updated_at ON projects;")
    op.execute(
        """
        CREATE TRIGGER trg_projects_set_updated_at
        BEFORE UPDATE ON projects
        FOR EACH ROW
        EXECUTE FUNCTION public.set_updated_at();
        """
    )

    # 2. Recreate project_allocations table
    op.create_table(
        "project_allocations",
        sa.Column(
            "id",
            sa.Integer(),
            autoincrement=True,
            nullable=False,
            comment="Internal surrogate primary key.",
        ),
        sa.Column(
            "allocation_ref",
            sa.String(length=50),
            nullable=False,
            comment="Unique allotment batch reference (e.g., ALLOT-0001).",
        ),
        sa.Column(
            "project_id",
            sa.Integer(),
            nullable=False,
            comment="Target project receiving this allotment batch.",
        ),
        sa.Column(
            "remarks",
            sa.Text(),
            nullable=True,
            comment="Optional batch-level allocation remarks.",
        ),
        sa.Column(
            "created_by",
            sa.String(length=100),
            nullable=True,
            comment="Optional operator identifier who created the allotment.",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
            comment="UTC creation timestamp.",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_project_allocations"),
        sa.UniqueConstraint("allocation_ref", name="uq_project_allocations_allocation_ref"),
        sa.ForeignKeyConstraint(
            ["project_id"],
            ["projects.id"],
            name="fk_project_allocations_project_id_projects",
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "length(btrim(allocation_ref)) > 0",
            name=op.f("ck_project_allocations_ref_not_blank"),
        ),
        comment="Allotment header/batch grouping one or more asset/accessory lines assigned to a project.",
    )
    op.create_index(
        "ix_project_allocations_project_id",
        "project_allocations",
        ["project_id"],
        unique=False,
    )
    op.create_index(
        "ix_project_allocations_project_id_created_at",
        "project_allocations",
        ["project_id", "created_at"],
        unique=False,
    )

    # 3. Recreate project_allocation_items table
    op.create_table(
        "project_allocation_items",
        sa.Column(
            "id",
            sa.Integer(),
            autoincrement=True,
            nullable=False,
            comment="Internal surrogate primary key.",
        ),
        sa.Column(
            "allocation_id",
            sa.Integer(),
            nullable=False,
            comment="Parent allotment batch header.",
        ),
        sa.Column(
            "item_code",
            sa.String(length=50),
            nullable=False,
            comment="Catalog product item_code allocated on this line.",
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
            comment="Allocated quantity (exact 1.000 for ASSET lines; > 0.000 for ACCESSORY lines).",
        ),
        sa.Column(
            "returned_qty",
            sa.Numeric(precision=12, scale=3),
            nullable=False,
            server_default=sa.text("0.000"),
            comment="Quantity returned so far (0 <= returned_qty <= qty).",
        ),
        sa.Column(
            "is_returned",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
            comment="True once the allocated line has been fully returned.",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.text("CURRENT_TIMESTAMP"),
            comment="UTC creation timestamp.",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_project_allocation_items"),
        sa.ForeignKeyConstraint(
            ["allocation_id"],
            ["project_allocations.id"],
            name="fk_project_allocation_items_allocation_id_project_allocations",
            onupdate="CASCADE",
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["item_code"],
            ["products.item_code"],
            name="fk_project_allocation_items_item_code_products",
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["asset_unit_id"],
            ["asset_units.id"],
            name="fk_project_allocation_items_asset_unit_id_asset_units",
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["accessory_stock_id"],
            ["accessory_stock.id"],
            name="fk_project_allocation_items_accessory_stock_id_accessory_stock",
            onupdate="CASCADE",
            ondelete="RESTRICT",
        ),
        sa.CheckConstraint(
            "line_type IN ('ASSET', 'ACCESSORY')",
            name=op.f("ck_project_allocation_items_line_type"),
        ),
        sa.CheckConstraint(
            "qty > 0",
            name=op.f("ck_project_allocation_items_qty_positive"),
        ),
        sa.CheckConstraint(
            "returned_qty >= 0 AND returned_qty <= qty",
            name=op.f("ck_project_allocation_items_returned_bounds"),
        ),
        sa.CheckConstraint(
            "(line_type <> 'ASSET') OR (asset_unit_id IS NOT NULL AND accessory_stock_id IS NULL AND qty = 1)",
            name=op.f("ck_project_allocation_items_asset_target"),
        ),
        sa.CheckConstraint(
            "(line_type <> 'ACCESSORY') OR (accessory_stock_id IS NOT NULL AND asset_unit_id IS NULL)",
            name=op.f("ck_project_allocation_items_accessory_target"),
        ),
        comment="Line items detailing allocated serialized asset units and accessory stock quantities.",
    )
    op.create_index(
        "ix_project_allocation_items_allocation_id",
        "project_allocation_items",
        ["allocation_id"],
        unique=False,
    )
    op.create_index(
        "ix_project_allocation_items_item_code",
        "project_allocation_items",
        ["item_code"],
        unique=False,
    )
    op.create_index(
        "ix_project_allocation_items_asset_unit_id",
        "project_allocation_items",
        ["asset_unit_id"],
        unique=False,
    )
    op.create_index(
        "ix_project_allocation_items_accessory_stock_id",
        "project_allocation_items",
        ["accessory_stock_id"],
        unique=False,
    )
    op.create_index(
        "ix_project_allocation_items_allocation_id_item_code",
        "project_allocation_items",
        ["allocation_id", "item_code"],
        unique=False,
    )
    op.create_index(
        "ix_project_allocation_items_is_returned",
        "project_allocation_items",
        ["is_returned"],
        unique=False,
    )
