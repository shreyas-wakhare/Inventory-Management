"""Base generic repository class encapsulating SQLAlchemy 2.0 data access."""

from __future__ import annotations

from typing import Any, Generic, TypeVar

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session

ModelT = TypeVar("ModelT")


class BaseRepository(Generic[ModelT]):
    """Abstract base repository for domain data-access layers."""

    model: type[ModelT] | None = None

    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, model_cls: type[ModelT], record_id: int) -> ModelT | None:
        """Fetch a single entity by its surrogate integer primary key."""
        return self.db.get(model_cls, record_id)

    def count_query(self, stmt: Select[Any]) -> int:
        """Count total rows for a SELECT statement via subquery."""
        count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
        return int(self.db.scalar(count_stmt) or 0)
