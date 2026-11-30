"""SQLAlchemy 2.0 declarative base and reusable model mixins."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, Integer, MetaData, func, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Consistent constraint naming convention for clean, deterministic Alembic migrations.
NAMING_CONVENTION: dict[str, str] = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Base ORM class inherited by all domain models."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class IntPrimaryKeyMixin:
    """Provides a PostgreSQL SERIAL auto-incrementing integer primary key."""

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=True,
        nullable=False,
        comment="Internal surrogate primary key.",
    )


class SoftDeleteMixin:
    """Provides a soft-delete is_active flag preserving audit trails."""

    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
        comment="Soft-delete flag preserving historical auditability.",
    )


class TimestampMixin:
    """Provides audit created_at and updated_at timestamps managed in UTC."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("CURRENT_TIMESTAMP"),
        nullable=False,
        comment="UTC creation timestamp.",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=text("CURRENT_TIMESTAMP"),
        onupdate=func.now(),
        nullable=False,
        comment="UTC last-modification timestamp (maintained by trigger).",
    )
