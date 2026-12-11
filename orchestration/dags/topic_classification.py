"""topic_classification — scheduled on Silver signals updating, in
parallel with entity_resolution (both depend only on signals.parquet,
not on each other) — Airflow's Dataset scheduling naturally expresses
that these two stages can run concurrently."""
from __future__ import annotations

from datetime import datetime

from airflow import DAG
from airflow.operators.python import PythonOperator

from common import DEFAULT_ARGS, SILVER_SIGNALS_DATASET, SILVER_TOPICS_DATASET


def _run() -> None:
    from processing.silver.pipeline import run_topic_classification

    run_topic_classification()


with DAG(
    dag_id="topic_classification",
    description="Classify signals against the controlled topic taxonomy",
    schedule=[SILVER_SIGNALS_DATASET],
    start_date=datetime(2026, 1, 1),
    catchup=False,
    default_args=DEFAULT_ARGS,
    tags=["processing", "signalscope"],
) as dag:
    PythonOperator(
        task_id="classify_topics",
        python_callable=_run,
        outlets=[SILVER_TOPICS_DATASET],
    )
