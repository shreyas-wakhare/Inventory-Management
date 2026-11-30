"""Pytest integration wrapper executing the full Phase 3 DO & CO QA telemetry suite.

Runs all DO (`TO_PROJECT` / `TO_SUPPLIER`), CO (`FROM_PROJECT` / `FROM_SUPPLIER`),
and all 16 BEFORE == AFTER edge-case rollback assertions inside the savepoint-isolated
PostgreSQL test harness (`conftest.py`).
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from scripts.test_do_and_co_api import run_do_co_qa_suite


def test_full_do_and_co_e2e_and_before_after_telemetry_qa(
    client: TestClient,
) -> None:
    scenario_logs, edge_reports, _ = run_do_co_qa_suite(client, verbose=False)
    assert len(scenario_logs) == 4
    assert len(edge_reports) == 16
    assert all(rep.telemetry_equal and not rep.diffs for rep in edge_reports)
