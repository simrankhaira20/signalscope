"""data_quality_checks — scheduled on the Gold dataset updating. Last
stage of the pipeline: measures real schema/completeness/entity-
resolution/freshness stats (processing/quality/checks.py) and appends
them to data/quality/history.jsonl for the Data Operations page."""
from __future__ import annotations

from datetime import datetime

from airflow import DAG
from airflow.operators.python import PythonOperator

from common import DEFAULT_ARGS, GOLD_DATASET


def _run() -> dict:
    from processing.quality.checks import run_data_quality_checks

    return run_data_quality_checks()


with DAG(
    dag_id="data_quality_checks",
    description="Run schema, completeness, and freshness checks over Silver/Gold",
    schedule=[GOLD_DATASET],
    start_date=datetime(2026, 1, 1),
    catchup=False,
    default_args=DEFAULT_ARGS,
    tags=["quality", "signalscope"],
) as dag:
    PythonOperator(task_id="run_quality_checks", python_callable=_run)
