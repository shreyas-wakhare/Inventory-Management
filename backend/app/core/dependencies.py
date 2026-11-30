"""Shared FastAPI dependencies: DB session and validated pagination parameters."""

from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from database.session import get_db

DbSession = Annotated[Session, Depends(get_db)]


class PaginationParams(BaseModel):
    """Standard pagination parameters capped at 100 rows per page."""

    page: int = 1
    page_size: int = 25

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


def get_pagination_params(
    page: int = Query(default=1, ge=1, description="1-based page number"),
    page_size: int = Query(default=25, ge=1, le=100, description="Items per page (max 100)"),
) -> PaginationParams:
    """Resolve and validate pagination query parameters."""
    return PaginationParams(page=page, page_size=page_size)


PaginationDep = Annotated[PaginationParams, Depends(get_pagination_params)]
