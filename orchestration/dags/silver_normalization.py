"""silver_normalization — scheduled on ANY of the six Bronze datasets
updating (Airflow's Dataset scheduling: this DAG runs once per
ingestion-DAG completion that produces new Bronze data, not on a fixed
clock), so Silver normalization reruns as soon as new raw data lands
from any single source, without waiting for all six."""
from __future__ import annotations

from datetime import datetime

from airflow import DAG
from airflow.operators.python import PythonOperator

from common import BRONZE_DATASETS, DEFAULT_ARGS, SILVER_SIGNALS_DATASET


def _run() -> None:
    from processing.silver.pipeline import run_normalization

    run_normalization()


with DAG(
    dag_id="silver_normalization",
    description="Normalize Bronze records into the canonical Signal schema (Silver)",
    schedule=list(BRONZE_DATASETS.values()),
    start_date=datetime(2026, 1, 1),
    catchup=False,
    default_args=DEFAULT_ARGS,
    tags=["processing", "signalscope"],
) as dag:
    PythonOperator(
        task_id="normalize_signals",
        python_callable=_run,
        outlets=[SILVER_SIGNALS_DATASET],
    )
