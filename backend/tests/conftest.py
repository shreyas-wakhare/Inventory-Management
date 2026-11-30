"""Savepoint-isolated PostgreSQL pytest harness for SER Inventory Management System.

Executes tests against the real local PostgreSQL database (`ser_inventory`)
inside an outer transaction rolled back on teardown, and re-aligns serial
sequences to MAX(id) afterward so seeded IDs (1..93, 1..55, 1..81) and
sequences remain completely untouched.
"""

from __future__ import annotations

from collections.abc import Generator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session

import database.models  # noqa: F401
from app.main import app
from database.session import engine, get_db


def _restore_sequences() -> None:
    """Keep PostgreSQL serial sequences aligned to MAX(id) after rolled-back test writes."""
    with engine.begin() as conn:
        for table_name in (
            "products",
            "asset_units",
            "accessory_stock",
            "delivery_orders",
            "delivery_order_items",
            "collection_orders",
            "collection_order_items",
        ):
            conn.execute(
                text(
                    f"""
                    SELECT setval(
                        pg_get_serial_sequence('{table_name}', 'id'),
                        COALESCE((SELECT MAX(id) FROM {table_name}), 1),
                        (SELECT COUNT(*) > 0 FROM {table_name})
                    )
                    """
                )
            )


@pytest.fixture()
def db_session() -> Generator[Session, None, None]:
    """Yield a PostgreSQL session wrapped in an outer rolled-back transaction."""
    connection = engine.connect()
    outer_tx = connection.begin()
    session = Session(
        bind=connection,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
        join_transaction_mode="create_savepoint",
    )
    try:
        yield session
    finally:
        session.close()
        outer_tx.rollback()
        connection.close()
        _restore_sequences()


@pytest.fixture()
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """FastAPI TestClient bound to the isolated savepoint PostgreSQL session."""

    def _override_get_db() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


def assert_error(
    response: Any,
    *,
    status_code: int,
    error_code: str,
) -> dict[str, Any]:
    """Assert standard error envelope structure, status code, and error_code."""
    assert response.status_code == status_code, (
        f"Expected HTTP {status_code}, got {response.status_code}: {response.text}"
    )
    body = response.json()
    assert "error" in body, f"Missing 'error' envelope in {body}"
    err = body["error"]
    assert err["error_code"] == error_code, (
        f"Expected error_code='{error_code}', got '{err.get('error_code')}': {err}"
    )
    assert err.get("trace_id"), "Missing trace_id in error envelope"
    assert "x-trace-id" in response.headers
    return err
