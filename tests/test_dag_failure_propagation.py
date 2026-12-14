"""Regression tests for a real bug: every ingestion DAG's _run() callable
returned Connector.run()'s status dict directly. Connector.run() never
raises on failure by design (that's what gives per-source isolation --
see ingestion/common/base.py), but a PythonOperator only marks a task
failed when its callable raises, not when it returns a dict that merely
says {"status": "failed"}. So a genuinely failed connector (bad auth,
exhausted retries, etc.) was being reported as a successful Airflow
task run -- and because outlets only update a Dataset on a successful
task, that also means the bug could let an upstream failure be silently
treated as "ingestion happened" from a scheduling point of view, even
though it structurally couldn't trigger downstream processing on its
own (Datasets only update on success either way).

orchestration/dags/common.run_connector() is the fix: every ingestion
DAG's _run() now goes through it instead of returning connector.run()'s
dict directly.

Imported the same way the real DAG files import it (`from common import
...`, relying on the dags folder being on sys.path, as Airflow's own DAG
processor does) rather than as a package submodule, so this exercises
the exact same import path production DAG parsing uses.
"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

DAGS_DIR = Path(__file__).resolve().parents[1] / "orchestration" / "dags"
if str(DAGS_DIR) not in sys.path:
    sys.path.insert(0, str(DAGS_DIR))

from common import run_connector  # noqa: E402


class _StubConnector:
    source_id = "stub"

    def __init__(self, result: dict):
        self._result = result

    def run(self) -> dict:
        return self._result


class _RaisingConnector:
    source_id = "stub"

    def run(self) -> dict:
        raise RuntimeError("connector itself blew up")


def test_run_connector_returns_result_on_success():
    result = {"source_id": "stub", "status": "success", "records_fetched": 3}
    assert run_connector(_StubConnector(result)) == result


def test_run_connector_raises_when_connector_reports_failure():
    result = {"source_id": "stub", "status": "failed", "stage": "fetch", "error": "429 rate limited"}
    with pytest.raises(RuntimeError, match="429 rate limited"):
        run_connector(_StubConnector(result))


def test_run_connector_failure_message_includes_source_and_stage():
    result = {"source_id": "gdelt", "status": "failed", "stage": "bronze_write", "error": "disk full"}
    with pytest.raises(RuntimeError, match="gdelt.*bronze_write.*disk full"):
        run_connector(_StubConnector(result))


def test_run_connector_propagates_a_genuine_exception_from_the_connector_itself():
    with pytest.raises(RuntimeError, match="connector itself blew up"):
        run_connector(_RaisingConnector())
