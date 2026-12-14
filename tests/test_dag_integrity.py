"""Airflow DAG validation tests — standard dagbag-integrity checks: every
DAG file imports cleanly, has no cycles, and the 11 DAGs named in the
original spec all exist with at least one task. Requires AIRFLOW_HOME to
be set (scripts/airflow_env.sh) and `airflow db migrate` to have run —
skipped otherwise rather than failing the whole suite in an environment
without Airflow set up."""
from __future__ import annotations

import os

import pytest

pytest.importorskip("airflow")

if "AIRFLOW_HOME" not in os.environ:
    pytest.skip("AIRFLOW_HOME not set — run via scripts/airflow_env.sh", allow_module_level=True)

from airflow.models import DagBag

EXPECTED_DAG_IDS = {
    "news_ingestion",
    "model_ingestion",
    "github_ingestion",
    "hackernews_ingestion",
    "research_ingestion",
    "social_ingestion",
    "silver_normalization",
    "entity_resolution",
    "topic_classification",
    "gold_analytics",
    "data_quality_checks",
}


@pytest.fixture(scope="module")
def dagbag() -> DagBag:
    return DagBag(dag_folder="orchestration/dags", include_examples=False)


def test_no_import_errors(dagbag: DagBag):
    assert dagbag.import_errors == {}


def test_all_eleven_dags_present(dagbag: DagBag):
    assert EXPECTED_DAG_IDS.issubset(set(dagbag.dag_ids))


def test_every_dag_has_at_least_one_task(dagbag: DagBag):
    for dag_id in EXPECTED_DAG_IDS:
        dag = dagbag.get_dag(dag_id)
        assert dag is not None, f"{dag_id} failed to load"
        assert len(dag.tasks) >= 1, f"{dag_id} has no tasks"


def test_gold_analytics_task_order():
    dagbag = DagBag(dag_folder="orchestration/dags", include_examples=False)
    dag = dagbag.get_dag("gold_analytics")
    upstream = dag.get_task("derive_relationships")
    downstream = dag.get_task("build_gold_tables")
    assert downstream.task_id in [t.task_id for t in upstream.downstream_list]


INGESTION_DAG_IDS = {
    "news_ingestion",
    "model_ingestion",
    "github_ingestion",
    "hackernews_ingestion",
    "research_ingestion",
    "social_ingestion",
}


def test_ingestion_tasks_have_the_intended_30s_retry_delay(dagbag: DagBag):
    """Regression test: DEFAULT_ARGS used to set "retry_delay_sec": 30,
    which isn't a real BaseOperator parameter. Airflow's default_args
    merging silently discards unrecognized keys instead of raising, so
    every ingestion task was actually retrying on the framework default
    (5 minutes) with no error ever surfaced. Asserting the real
    `retry_delay` value on actual parsed tasks (not just reading the
    dict) is what would have caught this."""
    from datetime import timedelta

    for dag_id in INGESTION_DAG_IDS:
        dag = dagbag.get_dag(dag_id)
        for task in dag.tasks:
            assert task.retry_delay == timedelta(seconds=30), (
                f"{dag_id}.{task.task_id} retry_delay is {task.retry_delay}, expected 30s"
            )


def test_ingestion_dag_callables_use_the_failure_propagating_wrapper(dagbag: DagBag):
    """Static guard against reintroducing the bug this session fixed:
    an ingestion DAG's python_callable returning Connector.run()'s dict
    directly (instead of going through common.run_connector) makes
    Airflow report a genuinely failed connector as a successful task,
    since PythonOperator only fails on a raised exception."""
    import inspect

    for dag_id in INGESTION_DAG_IDS:
        dag = dagbag.get_dag(dag_id)
        for task in dag.tasks:
            source = inspect.getsource(task.python_callable)
            assert "run_connector(" in source, (
                f"{dag_id}.{task.task_id}'s callable doesn't call run_connector() — "
                "a failed connector would be reported as a successful task"
            )
            assert ".run()" not in source, (
                f"{dag_id}.{task.task_id}'s callable calls .run() directly instead of through run_connector()"
            )
